"""S-04 초대와 참여."""

import json
import logging
import logging.config
import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from datetime import datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from uvicorn.config import LOGGING_CONFIG
from uvicorn.logging import AccessFormatter
from uvicorn.protocols.utils import get_path_with_query_string

from vamos.core.access_log import ACCESS_LOGGER, InviteTokenFilter, mask_invite_tokens
from vamos.main import create_app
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


@pytest.mark.parametrize(
    ("path", "logged"),
    [
        ("/i/q3ZkP0-_abc", "/i/***"),
        ("/i/q3ZkP0-_abc/", "/i/***/"),
        ("/i/q3ZkP0-_abc?from=kakao", "/i/***?from=kakao"),
        ("/v1/invites/q3ZkP0-_abc/join", "/v1/invites/***/join"),
        ("/v1/invites/q3ZkP0-_abc", "/v1/invites/***"),
        ("/i%2Fq3ZkP0-_abc", "/i/***"),
        ("/v1/invites%2Fq3ZkP0-_abc%2Fjoin", "/v1/invites/***/join"),
        ("/i/%71%33ZkP0-_abc", "/i/***"),
        # 디코딩한 경로의 제어 문자는 다시 인코딩해 로그 줄을 위조하지 못한다.
        ("/i/q3Zk%0Aforged log", "/i/***%0Aforged%20log"),
        ("/v1/trips/9a41/invite", "/v1/trips/9a41/invite"),
        ("/health", "/health"),
        ("/v1/shares?url=%2Fi%2Fq3ZkP0", "/v1/shares?url=/i/***"),
    ],
)
def test_mask_invite_tokens(path: str, logged: str) -> None:
    assert mask_invite_tokens(path) == logged


@pytest.fixture
def access_log() -> Iterator[list[str]]:
    """`uvicorn.access`에 Uvicorn 접근 로그 형식으로 남은 줄."""
    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(self.format(record))

    handler = Capture()
    handler.setFormatter(
        AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False)
    )
    logger = logging.getLogger(ACCESS_LOGGER)
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield lines
    logger.setLevel(level)
    logger.removeHandler(handler)


def _log_access(response: Any) -> None:
    """Uvicorn(h11_impl·httptools_impl)이 응답마다 남기는 접근 로그와 같은 호출."""
    raw_path, _, query_string = response.request.url.raw_path.partition(b"?")
    scope = cast(Any, {"raw_path": raw_path, "query_string": query_string})
    logging.getLogger(ACCESS_LOGGER).info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:50000",
        response.request.method,
        get_path_with_query_string(scope),
        "1.1",
        response.status_code,
    )


def test_invite_requests_keep_token_out_of_logs(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    created: dict[str, Any],
    access_log: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """16.1: 참여 성공(201·200)·만료(410)와 안내 페이지(200·410) 요청의 로그에 토큰 원문이 없다."""
    caplog.set_level(logging.DEBUG)
    old_token = created["invite"]["token"]
    new_token = client.post(_reissue_path(created), headers=auth_headers).json()["token"]
    join = {"nickname": "민준"}

    responses = [
        client.post(_join_path(new_token), json=join, headers=other_headers),
        client.post(_join_path(new_token), json=join, headers=other_headers),
        client.post(_join_path(old_token), json=join, headers=other_headers),
        client.get(f"/i/{new_token}"),
        client.get(f"/i/{old_token}?from=kakao"),
    ]
    assert [response.status_code for response in responses] == [201, 200, 410, 200, 410]
    for response in responses:
        _log_access(response)

    assert access_log == [
        '127.0.0.1:50000 - "POST /v1/invites/***/join HTTP/1.1" 201 Created',
        '127.0.0.1:50000 - "POST /v1/invites/***/join HTTP/1.1" 200 OK',
        '127.0.0.1:50000 - "POST /v1/invites/***/join HTTP/1.1" 410 Gone',
        '127.0.0.1:50000 - "GET /i/*** HTTP/1.1" 200 OK',
        '127.0.0.1:50000 - "GET /i/***?from=kakao HTTP/1.1" 410 Gone',
    ]
    # 테스트 클라이언트(httpx)가 남긴 요청 로그는 서버 로그가 아니다.
    server_logs = [
        record.getMessage()
        for record in caplog.records
        if not record.name.startswith(("httpx", "httpcore"))
    ]
    assert any("INVITE_EXPIRED" in message for message in server_logs)
    for token in (old_token, new_token):
        assert all(token not in message for message in server_logs)


def test_access_log_filter_installed_once(app: FastAPI) -> None:
    """앱을 만들 때 필터를 달고, 앱을 다시 만들거나 Uvicorn이 로깅을 설정해도 하나만 남는다."""
    loggers = [logging.getLogger(name) for name in LOGGING_CONFIG["loggers"]]
    saved = [(logger.handlers[:], logger.level, logger.propagate) for logger in loggers]
    try:
        create_app()
        logging.config.dictConfig(LOGGING_CONFIG)
        access_filters = logging.getLogger(ACCESS_LOGGER).filters
        assert [type(f) for f in access_filters].count(InviteTokenFilter) == 1
    finally:
        for logger, (handlers, level, propagate) in zip(loggers, saved, strict=True):
            logger.handlers[:], logger.level, logger.propagate = handlers, level, propagate


def test_uvicorn_access_log_masks_invite_tokens(db_url: str, db_engine: Engine) -> None:
    """README의 기본 실행 명령(접근 로그 켜짐)으로 띄운 서버의 로그에 초대 토큰 원문이 없다(D21)."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        fd = listener.fileno()
        with subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "vamos.main:app", "--fd", str(fd)],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "DATABASE_URL": db_url},
            pass_fds=(fd,),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as server:
            http = HTTPConnection("127.0.0.1", listener.getsockname()[1], timeout=10)

            def call(method: str, path: str, body: object = None, token: str = "") -> Any:
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                data = None if body is None else json.dumps(body)
                http.request(method, path, body=data, headers=headers)
                response = http.getresponse()
                text = response.read().decode()
                is_json = response.getheader("Content-Type") == "application/json"
                return response.status, json.loads(text) if is_json else text

            try:
                host = call("POST", "/v1/devices")[1]["device_token"]
                guest = call("POST", "/v1/devices")[1]["device_token"]
                trip_body = {"name": "부산 여행", "region_name": "부산", "nickname": "서윤"}
                _, created = call("POST", "/v1/trips", trip_body, host)
                old_token = created["invite"]["token"]
                trip_path = f"/v1/trips/{created['trip']['trip_id']}/invite"
                new_token = call("POST", trip_path, token=host)[1]["token"]
                join = {"nickname": "민준"}
                statuses = [
                    call("POST", _join_path(new_token), join, guest)[0],
                    call("POST", _join_path(new_token), join, guest)[0],
                    call("POST", _join_path(old_token), join, guest)[0],
                    call("GET", f"/i/{new_token}")[0],
                    call("GET", f"/i/{old_token}")[0],
                ]
            finally:
                http.close()
                server.terminate()
                logs, _ = server.communicate(timeout=10)

    assert statuses == [201, 200, 410, 200, 410]
    assert '"POST /v1/invites/***/join HTTP/1.1" 201 Created' in logs
    assert '"POST /v1/invites/***/join HTTP/1.1" 200 OK' in logs
    assert '"POST /v1/invites/***/join HTTP/1.1" 410 Gone' in logs
    assert '"GET /i/*** HTTP/1.1" 200 OK' in logs
    assert '"GET /i/*** HTTP/1.1" 410 Gone' in logs
    assert old_token not in logs
    assert new_token not in logs
