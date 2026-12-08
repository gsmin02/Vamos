"""S-04 초대와 참여."""

import json
import logging
import logging.config
import os
import socket
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any, cast
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, ExceptionContext, event, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from uvicorn.config import LOGGING_CONFIG
from uvicorn.logging import AccessFormatter
from uvicorn.protocols.utils import get_path_with_query_string

from vamos.core.access_log import ACCESS_LOGGER, InviteTokenFilter, mask_invite_tokens
from vamos.core.config import get_settings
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
    get_settings.cache_clear()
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


def test_join_reads_only_trip_detail_after_commit(
    client: TestClient, created: dict[str, Any], executed_sql: list[str]
) -> None:
    """커밋 뒤에는 응답의 여행방 상세(집계·멤버 목록)만 읽는다. 만료된 멤버를 다시 읽지 않는다."""
    device = client.post("/v1/devices").json()
    headers = {"Authorization": f"Bearer {device['device_token']}"}
    executed_sql.clear()

    response = client.post(
        _join_path(created["invite"]["token"]), json={"nickname": "민준"}, headers=headers
    )

    assert response.status_code == 201
    after_commit = executed_sql[executed_sql.index("COMMIT") + 1 :]
    assert len(after_commit) == 2, after_commit
    assert after_commit[0].startswith("SELECT trips.id")
    assert after_commit[1].startswith("SELECT trip_members.")
    assert "ORDER BY" in after_commit[1]


def test_sqlite_busy_retry_spreads_waits(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """동시에 막힌 쓰기가 같은 간격으로 다시 부딪히지 않게 대기 시간에 무작위 값을 더한다."""
    waits: list[float] = []
    monkeypatch.setattr(invite_service, "sleep", waits.append)
    monkeypatch.setattr(invite_service, "uniform", lambda low, high: high)
    busy = sqlite3.OperationalError("database is locked")
    busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
    attempts = 0

    def operation() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise OperationalError("UPDATE trips", {}, busy)
        return "done"

    assert invite_service._retry_sqlite_busy(db_session, operation) == "done"
    assert waits == pytest.approx([0.02, 0.04])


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


@pytest.fixture
def race_requests(
    db_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., tuple[Response, Response, bool]]:
    """첫 HTTP 요청의 트랜잭션을 열어 둔 채 둘째 요청이 DB에 도달했는지 확인한다."""

    def run(
        first: Callable[[], Response],
        second: Callable[[], Response],
        *,
        before_insert: bool = False,
    ) -> tuple[Response, Response, bool]:
        paused, release, busy = Event(), Event(), Event()
        blocker_pid: int | None = None
        postgres = db_engine.dialect.name == "postgresql"
        get_member = trip_repo.get_member

        def pause(db: Session) -> None:
            nonlocal blocker_pid
            if paused.is_set():
                return
            if postgres:
                blocker_pid = db.scalar(text("SELECT pg_backend_pid()"))
            paused.set()
            assert release.wait(10)

        def pause_after_member_lookup(
            db: Session, trip_id: UUID, user_id: UUID
        ) -> TripMember | None:
            member = get_member(db, trip_id, user_id)
            pause(db)
            return member

        def after_flush(db: Session, _flush_context: object) -> None:
            pause(db)

        def observe_busy(context: ExceptionContext) -> None:
            error = context.original_exception
            if (
                isinstance(error, sqlite3.OperationalError)
                and error.sqlite_errorcode == sqlite3.SQLITE_BUSY
            ):
                busy.set()

        if before_insert:
            monkeypatch.setattr(trip_repo, "get_member", pause_after_member_lookup)
        else:
            event.listen(Session, "after_flush", after_flush)
        if not postgres:
            event.listen(db_engine, "handle_error", observe_busy)
        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                first_response = executor.submit(first)
                try:
                    assert paused.wait(5)
                    second_response = executor.submit(second)
                    if postgres:
                        deadline = monotonic() + 5
                        # PostgreSQL은 한 트랜잭션의 첫 pg_stat_activity 조회 값을 재사용한다.
                        # 각 조회가 새 연결도 관찰하도록 트랜잭션을 나눈다.
                        with db_engine.connect().execution_options(
                            isolation_level="AUTOCOMMIT"
                        ) as observer:
                            while not second_response.done():
                                blocked = observer.scalar(
                                    text(
                                        "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                                        "WHERE :pid = ANY(pg_blocking_pids(pid)))"
                                    ),
                                    {"pid": blocker_pid},
                                )
                                if blocked:
                                    break
                                assert monotonic() < deadline
                                sleep(0.01)
                            else:
                                blocked = False
                    else:
                        blocked = busy.wait(5)
                finally:
                    release.set()
                return first_response.result(10), second_response.result(10), bool(blocked)
        finally:
            if not before_insert:
                event.remove(Session, "after_flush", after_flush)
            if not postgres:
                event.remove(db_engine, "handle_error", observe_busy)

    return run


@pytest.mark.parametrize(
    ("same_device", "nickname", "status"),
    [(False, "지우", 201), (False, "민준", 409), (True, "민준", 200), (True, "지우", 200)],
)
def test_concurrent_joins(
    client: TestClient,
    created: dict[str, Any],
    other_headers: dict[str, str],
    db_engine: Engine,
    race_requests: Callable[..., tuple[Response, Response, bool]],
    same_device: bool,
    nickname: str,
    status: int,
) -> None:
    path = _join_path(created["invite"]["token"])
    second_headers = other_headers
    if not same_device:
        device = client.post("/v1/devices")
        assert device.status_code == 201
        second_headers = {"Authorization": f"Bearer {device.json()['device_token']}"}

    first, second, blocked = race_requests(
        lambda: client.post(path, json={"nickname": "민준"}, headers=other_headers),
        lambda: client.post(path, json={"nickname": nickname}, headers=second_headers),
        before_insert=db_engine.dialect.name == "postgresql",
    )

    assert first.status_code == 201, first.text
    assert second.status_code == status, second.text
    assert blocked
    if status == 409:
        assert second.json()["error"]["code"] == "NICKNAME_TAKEN"
    else:
        guest_names = {
            member["nickname"] for member in second.json()["members"] if member["role"] == "MEMBER"
        }
        assert guest_names == ({"민준", nickname} if status == 201 else {"민준"})


@pytest.mark.parametrize("reissue_first", [True, False])
def test_concurrent_join_and_reissue(
    client: TestClient,
    created: dict[str, Any],
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    db_engine: Engine,
    race_requests: Callable[..., tuple[Response, Response, bool]],
    reissue_first: bool,
) -> None:
    def join() -> Response:
        return client.post(
            _join_path(created["invite"]["token"]), json={"nickname": "민준"}, headers=other_headers
        )

    def reissue() -> Response:
        return client.post(_reissue_path(created), headers=auth_headers)

    if reissue_first:
        issued, joined, blocked = race_requests(reissue, join)
        _assert_invite_expired(joined)
    else:
        joined, issued, blocked = race_requests(
            join, reissue, before_insert=db_engine.dialect.name == "postgresql"
        )
        assert joined.status_code == 201, joined.text
    assert issued.status_code == 200, issued.text
    assert blocked
    detail = client.get(f"/v1/trips/{created['trip']['trip_id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert (
        "민준" in {member["nickname"] for member in detail.json()["members"]}
    ) is not reissue_first
    _assert_invite_expired(join())


def test_join_does_not_report_foreign_key_error_as_nickname_taken(
    client: TestClient,
    other_headers: dict[str, str],
    created: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def member_with_missing_user(**fields: Any) -> TripMember:
        fields["user_id"] = uuid4()
        return TripMember(**fields)

    monkeypatch.setattr(invite_service, "TripMember", member_with_missing_user)
    response = client.post(
        _join_path(created["invite"]["token"]), json={"nickname": "민준"}, headers=other_headers
    )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def _assert_page_headers(response: Any) -> None:
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert '<meta name="robots" content="noindex">' in response.text
    # HTML을 읽지 않는 크롤러, MIME 추측, 다른 사이트의 프레임 삽입도 막는다.
    assert response.headers["x-robots-tag"] == "noindex"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_invite_page(client: TestClient, created: dict[str, Any]) -> None:
    token = created["invite"]["token"]

    response = client.get(f"/i/{token}")

    assert response.status_code == 200
    _assert_page_headers(response)
    assert f'<a id="open-app" href="vamos://join/{token}">앱에서 열기</a>' in response.text
    assert (
        '<script>window.location.href = document.getElementById("open-app").href;</script>'
        in response.text
    )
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
        ("/i/q3ZkP0-_abc?from=kakao", "/i/***"),
        ("/v1/invites/q3ZkP0-_abc/join", "/v1/invites/***/join"),
        ("/v1/invites/q3ZkP0-_abc", "/v1/invites/***"),
        ("/i%2Fq3ZkP0-_abc", "/i/***"),
        ("/v1/invites%2Fq3ZkP0-_abc%2Fjoin", "/v1/invites/***/join"),
        ("/i/%71%33ZkP0-_abc", "/i/***"),
        ("/i/q3Zk%3Fprivate%0Aforged%20log?source=kakao", "/i/***"),
        # 토큰 밖의 제어 문자는 다시 인코딩해 로그 줄을 위조하지 못한다.
        ("/i/q3Zk/suffix%0Aforged%20log", "/i/***/suffix%0Aforged%20log"),
        ("/v1/trips/9a41/invite", "/v1/trips/9a41/invite"),
        ("/health", "/health"),
        ("/health?source=test", "/health?source=test"),
        ("/v1/shares?url=%2Fi%2Fq3ZkP0", "/v1/shares?url=/i/***"),
        # 경로로 시작하지 않는 문자열(포맷된 로그 줄, 전체 URL)도 초대 경로 뒤 쿼리를 지운다.
        ('"GET /i/q3ZkP0-_abc?from=kakao HTTP/1.1" 410', '"GET /i/*** HTTP/1.1" 410'),
        (
            "https://vamos.example.com/v1/invites/q3ZkP0/join?next=room",
            "https://vamos.example.com/v1/invites/***/join",
        ),
        ("ws://127.0.0.1:8000/i/q3ZkP0?source=kakao 403", "ws://127.0.0.1:8000/i/*** 403"),
        # 인코딩된 공백·#·따옴표는 원문의 공백·따옴표로 나눈 조각 안에서 디코딩한다.
        (
            "ws://127.0.0.1:8000/i/secret?next=a%20b&token=leak 403",
            "ws://127.0.0.1:8000/i/*** 403",
        ),
        ('"GET /i/abc%23secret HTTP/1.1" 410', '"GET /i/*** HTTP/1.1" 410'),
        ('"GET /i/abc%20secret HTTP/1.1" 410', '"GET /i/*** HTTP/1.1" 410'),
        ('path="/i/q3ZkP0?from=kakao"', 'path="/i/***"'),
        # 한 문자열에 든 초대 경로는 모두 가린다.
        (
            '"GET /x/i/tokA/v1/invites/tokB/join HTTP/1.1"',
            '"GET /x/i/***/v1/invites/***/join HTTP/1.1"',
        ),
        ("from /i/tokA?x=1 to /i/tokB?y=2", "from /i/*** to /i/***"),
    ],
)
def test_mask_invite_tokens(path: str, logged: str) -> None:
    assert mask_invite_tokens(path) == logged


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(("/i/q3ZkP0?from=kakao",), id="tuple"),
        pytest.param({"path": "/i/q3ZkP0?from=kakao"}, id="mapping"),
    ],
)
def test_invite_token_filter_masks_log_arguments(args: Any) -> None:
    record = logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, "%s", None, None)
    record.args = args

    assert InviteTokenFilter().filter(record)

    values = record.args.values() if isinstance(record.args, dict) else record.args
    assert list(values or ()) == ["/i/***"]


@pytest.mark.parametrize(
    ("msg", "args", "message"),
    [
        pytest.param("GET /i/%s HTTP/1.1", ("q3ZkP0",), "GET /i/*** HTTP/1.1", id="token-arg"),
        pytest.param(
            "거부: ws://h/i/q3ZkP0?n=a%%20b at %s",
            ("now",),
            "거부: ws://h/i/*** at now",
            id="escape",
        ),
        pytest.param("100% 완료 /i/q3ZkP0?n=a%20b", None, "100% 완료 /i/***", id="no-args"),
    ],
)
def test_invite_token_filter_keeps_message_format(msg: str, args: Any, message: str) -> None:
    """메시지 템플릿에 초대 경로가 있어도 `%` 지시자와 본문을 망가뜨리지 않고 가린다."""
    record = logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, msg, args, None)

    assert InviteTokenFilter().filter(record)

    assert record.getMessage() == message


def test_invite_token_filter_leaves_broken_template_to_handler() -> None:
    """인자와 맞지 않는 템플릿이어도 로그를 남긴 쪽에서 예외가 나지 않고, 템플릿의 토큰은 가린다."""
    record = logging.LogRecord(
        "uvicorn.error", logging.INFO, __file__, 1, "GET /i/q3ZkP0 %d", ("x",), None
    )

    assert InviteTokenFilter().filter(record)

    assert record.msg == "GET /i/*** %d"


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
        '127.0.0.1:50000 - "GET /i/*** HTTP/1.1" 410 Gone',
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
        # 거부된 WebSocket 핸드셰이크 주소는 uvicorn.error에 남는다(D37).
        for name in (ACCESS_LOGGER, "uvicorn.error"):
            filters = logging.getLogger(name).filters
            assert [type(f) for f in filters].count(InviteTokenFilter) == 1, name
    finally:
        for logger, (handlers, level, propagate) in zip(loggers, saved, strict=True):
            logger.handlers[:], logger.level, logger.propagate = handlers, level, propagate


@pytest.mark.parametrize("protocol", ["h11", "httptools"])
@pytest.mark.parametrize("encoded", [False, True])
def test_uvicorn_access_log_masks_invite_tokens(
    db_url: str, db_engine: Engine, protocol: str, encoded: bool
) -> None:
    """README의 기본 실행 명령(접근 로그 켜짐)으로 띄운 서버의 로그에 초대 토큰 원문이 없다(D21)."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        fd = listener.fileno()
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "vamos.main:app",
                "--fd",
                str(fd),
                "--http",
                protocol,
            ],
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

            def with_query(path: str) -> str:
                if encoded:
                    path = "/" + path[1:].replace("/", "%2F")
                return f"{path}?source=review-query-marker&extra=%2Fprivate%3Fvalue"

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
                    call("POST", with_query(_join_path(new_token)), join, guest)[0],
                    call("POST", with_query(_join_path(new_token)), join, guest)[0],
                    call("POST", with_query(_join_path(old_token)), join, guest)[0],
                    call("GET", with_query(f"/i/{new_token}"))[0],
                    call("GET", with_query(f"/i/{old_token}"))[0],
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
    assert "source=" not in logs
    assert "review-query-marker" not in logs
    assert "extra=" not in logs
