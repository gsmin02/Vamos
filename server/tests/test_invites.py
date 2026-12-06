"""S-04 초대와 참여."""

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.repositories import trip_repo
from vamos.repositories.models import Role, Trip, TripMember
from vamos.services import invite_service
from vamos.services.invite_service import hash_invite_token


@pytest.fixture
def created(
    client: TestClient, auth_headers: dict[str, str], trip_payload: dict[str, str]
) -> dict[str, Any]:
    """방장이 만든 여행방과 첫 초대(`POST /v1/trips` 응답)."""
    response = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


@pytest.fixture
def other_headers(client: TestClient) -> dict[str, str]:
    """방장이 아닌 두 번째 기기."""
    response = client.post("/v1/devices")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['device_token']}"}


@pytest.fixture
def member_headers(
    client: TestClient, created: dict[str, Any], db_session: Session
) -> dict[str, str]:
    """방장이 만든 여행방에 일행(MEMBER)으로 들어 있는 기기."""
    response = client.post("/v1/devices")
    assert response.status_code == 201
    db_session.add(
        TripMember(
            trip_id=UUID(created["trip"]["trip_id"]),
            user_id=UUID(response.json()["user_id"]),
            nickname="민준",
            role=Role.MEMBER,
        )
    )
    db_session.commit()
    return {"Authorization": f"Bearer {response.json()['device_token']}"}


def _reissue_path(created: dict[str, Any]) -> str:
    return f"/v1/trips/{created['trip']['trip_id']}/invite"


@pytest.mark.parametrize(
    ("public_base_url", "expected_prefix"),
    [
        ("https://vamos.example.com", "https://vamos.example.com/i/"),
        ("https://vamos.example.com/", "https://vamos.example.com/i/"),
        ("https://abc.trycloudflare.com/vamos/", "https://abc.trycloudflare.com/vamos/i/"),
    ],
)
def test_reissue_invite(
    client: TestClient,
    auth_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    public_base_url: str,
    expected_prefix: str,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", public_base_url)
    old_token = created["invite"]["token"]

    response = client.post(_reissue_path(created), headers=auth_headers)

    assert response.status_code == 200
    invite = response.json()
    assert set(invite) == {"token", "url", "expires_at"}
    assert invite["token"] != old_token
    assert invite["url"] == f"{expected_prefix}{invite['token']}"
    expires_at = datetime.fromisoformat(invite["expires_at"])
    assert (
        timedelta(days=30) - timedelta(minutes=1)
        < expires_at - datetime.now(expires_at.tzinfo)
        <= timedelta(days=30)
    )

    trip = db_session.get(Trip, UUID(created["trip"]["trip_id"]))
    assert trip is not None
    assert trip.invite_token_hash == hash_invite_token(invite["token"])
    assert trip.invite_token_hash != hash_invite_token(old_token)
    assert trip.invite_expires_at == expires_at


def test_reissue_invite_errors(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    created: dict[str, Any],
) -> None:
    assert client.post(_reissue_path(created)).status_code == 401

    response = client.post(_reissue_path(created), headers=other_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "NOT_A_MEMBER"

    response = client.post(f"/v1/trips/{uuid4()}/invite", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_reissue_invite_host_only(
    client: TestClient,
    member_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
) -> None:
    trip = db_session.get(Trip, UUID(created["trip"]["trip_id"]))
    assert trip is not None
    token_hash = trip.invite_token_hash

    response = client.post(_reissue_path(created), headers=member_headers)

    assert response.status_code == 403
    assert response.json()["error"] == {
        "code": "HOST_ONLY",
        "message": "방장만 할 수 있어요.",
        "field": None,
    }
    db_session.refresh(trip)
    assert trip.invite_token_hash == token_hash


def _join_path(token: str) -> str:
    return f"/v1/invites/{token}/join"


def test_join_trip(
    client: TestClient,
    auth_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
) -> None:
    device = client.post("/v1/devices").json()
    headers = {"Authorization": f"Bearer {device['device_token']}"}

    response = client.post(
        _join_path(created["invite"]["token"]), json={"nickname": "  민준 "}, headers=headers
    )

    assert response.status_code == 201
    trip = response.json()
    host = created["trip"]["members"][0]
    assert trip["trip_id"] == created["trip"]["trip_id"]
    assert trip["my_role"] == "MEMBER"
    assert [(m["user_id"], m["nickname"], m["role"]) for m in trip["members"]] == [
        (host["user_id"], host["nickname"], "HOST"),
        (device["user_id"], "민준", "MEMBER"),
    ]
    member = db_session.get(TripMember, (UUID(trip["trip_id"]), UUID(device["user_id"])))
    assert member is not None
    assert (member.nickname, member.role) == ("민준", Role.MEMBER)
    assert client.get(f"/v1/trips/{trip['trip_id']}", headers=headers).json() == trip
    listed = client.get("/v1/trips", headers=auth_headers).json()["trips"]
    assert [t["member_count"] for t in listed] == [2]


def test_join_again_keeps_membership(
    client: TestClient, auth_headers: dict[str, str], created: dict[str, Any]
) -> None:
    device = client.post("/v1/devices").json()
    headers = {"Authorization": f"Bearer {device['device_token']}"}
    path = _join_path(created["invite"]["token"])
    first = client.post(path, json={"nickname": "민준"}, headers=headers)
    assert first.status_code == 201

    again = client.post(path, json={"nickname": "다른이름"}, headers=headers)
    assert again.status_code == 200
    assert again.json() == first.json()

    # 방장도 자기 초대 링크를 열면 HOST 그대로 200이다. 닉네임 중복 검사보다 앞선다.
    host = client.post(path, json={"nickname": "민준"}, headers=auth_headers)
    assert host.status_code == 200
    assert host.json()["my_role"] == "HOST"
    assert len(host.json()["members"]) == 2


def test_join_requires_device(client: TestClient, created: dict[str, Any]) -> None:
    response = client.post(_join_path(created["invite"]["token"]), json={"nickname": "민준"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def _assert_invite_expired(response: Any) -> None:
    assert response.status_code == 410
    assert response.json()["error"] == {
        "code": "INVITE_EXPIRED",
        "message": "만료된 초대예요.",
        "field": None,
    }


def test_join_with_reissued_token(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    created: dict[str, Any],
) -> None:
    """TC-20: 재발급하면 이전 링크로는 참여할 수 없고 새 링크로는 참여한다."""
    old_token = created["invite"]["token"]
    new_token = client.post(_reissue_path(created), headers=auth_headers).json()["token"]

    _assert_invite_expired(
        client.post(_join_path(old_token), json={"nickname": "민준"}, headers=other_headers)
    )
    response = client.post(_join_path(new_token), json={"nickname": "민준"}, headers=other_headers)
    assert response.status_code == 201


@pytest.mark.parametrize("token", ["no-such-token", "A" * 43, "%E2%9C%93"])
def test_join_with_unknown_token(
    client: TestClient, other_headers: dict[str, str], created: dict[str, Any], token: str
) -> None:
    _assert_invite_expired(
        client.post(_join_path(token), json={"nickname": "민준"}, headers=other_headers)
    )


@pytest.mark.parametrize(
    ("elapsed", "expected_status"),
    [
        (timedelta(days=30) - timedelta(microseconds=1), 201),
        (timedelta(days=30), 410),
        (timedelta(days=31), 410),
    ],
)
def test_join_after_expiry(
    client: TestClient,
    other_headers: dict[str, str],
    created: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    elapsed: timedelta,
    expected_status: int,
) -> None:
    """초대는 만든 뒤 30일 동안 유효하다. 30일이 되는 시각부터 410이다."""
    created_at = datetime.fromisoformat(created["trip"]["created_at"])
    monkeypatch.setattr(invite_service, "utc_now", lambda: created_at + elapsed)

    response = client.post(
        _join_path(created["invite"]["token"]), json={"nickname": "민준"}, headers=other_headers
    )

    assert response.status_code == expected_status
    if expected_status == 410:
        _assert_invite_expired(response)


def test_member_join_with_expired_token(
    client: TestClient,
    member_headers: dict[str, str],
    created: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """이미 멤버여도 만료된 링크는 410이다. 여행방은 멤버 API로 연다."""
    created_at = datetime.fromisoformat(created["trip"]["created_at"])
    monkeypatch.setattr(invite_service, "utc_now", lambda: created_at + timedelta(days=30))

    _assert_invite_expired(
        client.post(
            _join_path(created["invite"]["token"]),
            json={"nickname": "민준"},
            headers=member_headers,
        )
    )


@pytest.mark.parametrize(
    ("nickname", "expected_status"),
    [
        ("가", 422),
        ("  가  ", 422),
        ("가나", 201),
        ("가" * 12, 201),
        (" " + "가" * 12 + " ", 201),
        ("가" * 13, 422),
        ("", 422),
        (None, 422),
        (12, 422),
    ],
)
def test_join_nickname_length(
    client: TestClient,
    other_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
    nickname: object,
    expected_status: int,
) -> None:
    """TC-10: 닉네임은 앞뒤 공백을 지운 뒤 2~12자다."""
    response = client.post(
        _join_path(created["invite"]["token"]), json={"nickname": nickname}, headers=other_headers
    )

    assert response.status_code == expected_status
    members = db_session.scalars(select(TripMember)).all()
    if expected_status == 422:
        assert response.json()["error"] == {
            "code": "INVALID_INPUT",
            "message": "입력값을 확인해 주세요.",
            "field": "nickname",
        }
        assert len(members) == 1
    else:
        assert isinstance(nickname, str)
        assert nickname.strip() in {member.nickname for member in members}


def test_join_nickname_taken(
    client: TestClient,
    other_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
) -> None:
    host_nickname = created["trip"]["members"][0]["nickname"]

    response = client.post(
        _join_path(created["invite"]["token"]),
        json={"nickname": f" {host_nickname} "},
        headers=other_headers,
    )

    assert response.status_code == 409
    assert response.json()["error"] == {
        "code": "NICKNAME_TAKEN",
        "message": "이미 쓰는 닉네임이에요.",
        "field": "nickname",
    }
    assert len(db_session.scalars(select(TripMember)).all()) == 1


def test_same_nickname_in_other_trip(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    created: dict[str, Any],
    trip_payload: dict[str, str],
) -> None:
    """닉네임은 여행방 안에서만 유일하다."""
    second = client.post("/v1/trips", json=trip_payload, headers=auth_headers).json()
    for invite in (created["invite"], second["invite"]):
        response = client.post(
            _join_path(invite["token"]), json={"nickname": "민준"}, headers=other_headers
        )
        assert response.status_code == 201


def test_join_race_nickname_taken(
    client: TestClient,
    other_headers: dict[str, str],
    created: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """중복 검사 뒤 같은 닉네임이 먼저 저장되면 DB 제약 위반을 409로 바꾼다."""
    monkeypatch.setattr(trip_repo, "nickname_taken", lambda *_args: False)
    host_nickname = created["trip"]["members"][0]["nickname"]

    response = client.post(
        _join_path(created["invite"]["token"]),
        json={"nickname": host_nickname},
        headers=other_headers,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NICKNAME_TAKEN"


def test_join_race_same_device(
    client: TestClient,
    member_headers: dict[str, str],
    created: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """같은 기기의 참여가 먼저 저장되면 그 멤버로 200을 준다."""
    get_member = trip_repo.get_member
    calls = 0

    def stale_get_member(db: Session, trip_id: UUID, user_id: UUID) -> TripMember | None:
        nonlocal calls
        calls += 1
        return None if calls == 1 else get_member(db, trip_id, user_id)

    monkeypatch.setattr(trip_repo, "get_member", stale_get_member)

    response = client.post(
        _join_path(created["invite"]["token"]),
        json={"nickname": "다른이름"},
        headers=member_headers,
    )

    assert response.status_code == 200
    assert response.json()["my_role"] == "MEMBER"
    assert "다른이름" not in {member["nickname"] for member in response.json()["members"]}


def _assert_page_headers(response: Any) -> None:
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_invite_page(client: TestClient, created: dict[str, Any]) -> None:
    token = created["invite"]["token"]

    response = client.get(f"/i/{token}")

    assert response.status_code == 200
    _assert_page_headers(response)
    assert f'<a id="open-app" href="vamos://join/{token}">앱에서 열기</a>' in response.text
    assert "앱이 없나요?" in response.text
    assert "앱을 설치한 뒤" in response.text


def test_invite_page_expired(
    client: TestClient,
    auth_headers: dict[str, str],
    created: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_token = created["invite"]["token"]
    new_token = client.post(_reissue_path(created), headers=auth_headers).json()["token"]

    for token in (old_token, "no-such-token"):
        response = client.get(f"/i/{token}")
        assert response.status_code == 410
        _assert_page_headers(response)
        assert "만료된 초대예요" in response.text
        assert token not in response.text
        assert "vamos://" not in response.text

    assert client.get(f"/i/{new_token}").status_code == 200
    created_at = datetime.fromisoformat(created["trip"]["created_at"])
    monkeypatch.setattr(invite_service, "utc_now", lambda: created_at + timedelta(days=31))
    assert client.get(f"/i/{new_token}").status_code == 410


def test_invite_page_escapes_token(
    client: TestClient, created: dict[str, Any], db_session: Session
) -> None:
    """토큰이 HTML이나 스크립트로 해석되지 않는다."""
    token = "\"><img src=x onerror=alert(1)>'&"
    trip = db_session.get(Trip, UUID(created["trip"]["trip_id"]))
    assert trip is not None
    trip.invite_token_hash = hash_invite_token(token)
    db_session.commit()
    path = f"/i/{quote(token, safe='')}"

    response = client.get(path)

    assert response.status_code == 200
    assert f'href="vamos://join/{quote(token, safe="")}"' in response.text
    assert "<img" not in response.text
    assert "onerror=alert(1)>" not in response.text

    expired = client.get(f"/i/{quote('<svg onload=alert(1)>', safe='')}")
    assert expired.status_code == 410
    assert "alert(1)" not in expired.text
