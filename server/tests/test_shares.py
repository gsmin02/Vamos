import socket
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.adapters.place_search import PlaceSuggestion, SearchRegion
from vamos.repositories.models import Role, SharedItem, TripMember
from vamos.resolver import link_fetcher

INSTAGRAM = "https://www.instagram.com/p/XXXXXXXX/"


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


def _share(
    client: TestClient,
    trip_id: str,
    headers: dict[str, str],
    *,
    client_request_id: str | None = None,
    **fields: Any,
) -> httpx2.Response:
    body = {"client_request_id": client_request_id or str(uuid4()), **fields}
    return client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=headers)


def _share_count(db_session: Session) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(SharedItem)) or 0


class _ForbiddenPlaceSearch:
    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        raise AssertionError("공유 저장 중 장소 검색을 불렀다")


@pytest.fixture
def no_external_calls(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """공유 저장이 장소 검색, 링크 조회, DNS 조회를 부르면 테스트가 실패한다(NFR-002)."""

    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("공유 저장 중 외부 호출을 했다")

    monkeypatch.setattr(link_fetcher.FakeLinkMetadataFetcher, "fetch", forbidden)
    monkeypatch.setattr(link_fetcher.SafeLinkFetcher, "fetch", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def test_create_share(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    no_external_calls: None,
) -> None:
    app.state.place_search_provider = _ForbiddenPlaceSearch()
    request_id = str(uuid4())
    response = _share(
        client,
        trip_id,
        auth_headers,
        client_request_id=request_id,
        url=INSTAGRAM + "?igsh=abc",
        text="여기 가 보자",
    )

    assert response.status_code == 201
    body = response.json()
    share = db_session.get(SharedItem, UUID(body["share_id"]))
    assert share is not None
    assert share.client_request_id == UUID(request_id)
    assert share.normalized_url == INSTAGRAM
    assert body == {
        "share_id": str(share.id),
        "trip_id": trip_id,
        "status": "RECEIVED",
        "source_type": "INSTAGRAM",
        "source_url": INSTAGRAM + "?igsh=abc",
        "shared_text": "여기 가 보자",
        "meta_title": None,
        "clues": [],
        "fail_reason": None,
        "candidate_id": None,
        "shared_by": {"user_id": str(share.shared_by), "nickname": "서윤"},
        "created_at": body["created_at"],
        "updated_at": body["created_at"],
        "duplicate": False,
    }
    assert datetime.fromisoformat(body["created_at"]) == share.created_at


@pytest.mark.parametrize(
    ("text", "source_type", "source_url"),
    [
        (
            "[네이버 지도]\n○○커피 해운대점\nhttps://naver.me/AbCdEf12",
            "NAVER_MAP",
            "https://naver.me/AbCdEf12",
        ),
        ("○○커피 해운대점", "OTHER", None),
    ],
)
def test_share_without_url_uses_first_link_in_text(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    no_external_calls: None,
    text: str,
    source_type: str,
    source_url: str | None,
) -> None:
    response = _share(client, trip_id, auth_headers, text=text)

    assert response.status_code == 201
    body = response.json()
    assert (body["source_type"], body["source_url"], body["shared_text"]) == (
        source_type,
        source_url,
        text,
    )


def test_member_shares_under_own_nickname(
    client: TestClient, trip_id: str, db_session: Session
) -> None:
    member_headers, member_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=member_id, nickname="일행", role=Role.MEMBER)
    )
    db_session.commit()

    response = _share(client, trip_id, member_headers, text="○○커피")

    assert response.status_code == 201
    assert response.json()["shared_by"] == {"user_id": str(member_id), "nickname": "일행"}


def test_share_requires_membership(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    outsider_headers, _ = _register_device(client)

    outsider = _share(client, trip_id, outsider_headers, url=INSTAGRAM)
    missing = _share(client, str(uuid4()), auth_headers, url=INSTAGRAM)
    anonymous = _share(client, trip_id, {}, url=INSTAGRAM)

    assert (outsider.status_code, outsider.json()["error"]["code"]) == (403, "NOT_A_MEMBER")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "NOT_FOUND")
    assert (anonymous.status_code, anonymous.json()["error"]["code"]) == (401, "UNAUTHORIZED")
    assert _share_count(db_session) == 0


def _error(response: httpx2.Response) -> tuple[int, str, str | None]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


@pytest.mark.parametrize(
    "url",
    [
        "여기 가 보자",
        "www.instagram.com/p/XXXXXXXX/",
        "ftp://example.com/place",
        "https://user:secret@example.com/place",
        "https://",
        "https://example.com/" + "a" * 2029,  # 2049자
    ],
)
def test_share_rejects_url_that_is_not_link(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session, url: str
) -> None:
    response = _share(client, trip_id, auth_headers, url=url, text="○○커피")

    assert _error(response) == (400, "INVALID_URL", "url")
    assert response.json()["error"]["message"] == "링크를 찾지 못했어요. 장소명을 입력해 주세요."
    assert _share_count(db_session) == 0


def test_share_accepts_url_up_to_2048_characters(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    url = "https://example.com/" + "a" * 2028
    assert len(url) == 2048

    response = _share(client, trip_id, auth_headers, url=f"  {url}\n")

    assert response.status_code == 201
    assert response.json()["source_url"] == url


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"url": None, "text": None},
        {"url": "", "text": ""},
        {"url": "  ", "text": " \n\t"},
    ],
)
def test_share_rejects_empty_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    fields: dict[str, Any],
) -> None:
    response = _share(client, trip_id, auth_headers, **fields)

    assert _error(response) == (422, "INVALID_INPUT", "text")
    assert _share_count(db_session) == 0


@pytest.mark.parametrize("character", ["가", "😀"])
def test_share_text_length_counts_code_points(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    character: str,
) -> None:
    accepted = _share(client, trip_id, auth_headers, text=f"  {character * 2000}  ")
    rejected = _share(client, trip_id, auth_headers, text=character * 2001)

    assert accepted.status_code == 201
    assert accepted.json()["shared_text"] == character * 2000
    assert _error(rejected) == (422, "INVALID_INPUT", "text")
    assert _share_count(db_session) == 1


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"client_request_id": None}, "client_request_id"),
        ({"client_request_id": "0f8e"}, "client_request_id"),
        ({"client_request_id": 123}, "client_request_id"),
        ({"client_request_id": ""}, "client_request_id"),
        ({"url": 123}, "url"),
        ({"text": ["○○커피"]}, "text"),
        ({"text": "○○\x00커피"}, "text"),
    ],
)
def test_share_rejects_invalid_fields(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    fields: dict[str, Any],
    field: str,
) -> None:
    body = {"client_request_id": str(uuid4()), "text": "○○커피"} | fields
    response = client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=auth_headers)

    assert _error(response) == (422, "INVALID_INPUT", field)
    assert _share_count(db_session) == 0


def test_share_requires_client_request_id(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    response = client.post(
        f"/v1/trips/{trip_id}/shares", json={"text": "○○커피"}, headers=auth_headers
    )
    padded = _share(client, trip_id, auth_headers, client_request_id=f" {uuid4()} ", text="○○커피")

    assert _error(response) == (422, "INVALID_INPUT", "client_request_id")
    assert padded.status_code == 201


def test_resent_share_returns_first_item(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    request_id = str(uuid4())
    first = _share(client, trip_id, auth_headers, client_request_id=request_id, text="○○커피")
    resent = _share(client, trip_id, auth_headers, client_request_id=request_id, text="○○커피")
    # MVP는 같은 요청 ID의 다른 본문을 거부하지 않고 처음 항목을 돌려준다(D22).
    changed = _share(
        client, trip_id, auth_headers, client_request_id=request_id, url=INSTAGRAM, text=None
    )

    assert first.status_code == 201
    assert resent.status_code == 200
    assert resent.json() == first.json()
    assert changed.status_code == 200
    assert changed.json() == first.json()
    assert _share_count(db_session) == 1


def test_same_place_name_with_new_request_id_is_new_item(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    first = _share(client, trip_id, auth_headers, text="○○커피 해운대점")
    second = _share(client, trip_id, auth_headers, text="○○커피 해운대점")

    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json()["share_id"] != second.json()["share_id"]
    assert second.json()["duplicate"] is False
    assert _share_count(db_session) == 2


def test_same_request_id_in_another_trip_is_new_item(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    trip_payload: dict[str, str],
) -> None:
    other = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    other_trip_id = other.json()["trip"]["trip_id"]
    request_id = str(uuid4())

    first = _share(client, trip_id, auth_headers, client_request_id=request_id, text="○○커피")
    second = _share(
        client, other_trip_id, auth_headers, client_request_id=request_id, text="○○커피"
    )

    assert (first.status_code, second.status_code) == (201, 201)
    assert second.json()["trip_id"] == other_trip_id
