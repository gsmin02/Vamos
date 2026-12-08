"""후보 의사 표시(S-09) 테스트."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, event, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Choice,
    HardReason,
    Place,
    Provider,
    Role,
    Trip,
    TripMember,
    Vote,
)


@pytest.fixture
def candidate_id(db_session: Session, trip_id: str) -> UUID:
    trip = db_session.get_one(Trip, UUID(trip_id))
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=uuid4().hex,
        name="부산 식당",
        lat=35.158,
        lng=129.16,
    )
    db_session.add(place)
    db_session.flush()
    candidate_id = uuid4()
    db_session.add(
        Candidate(
            id=candidate_id,
            trip_id=trip.id,
            place_id=place.id,
            added_by=trip.host_user_id,
            categories=["FOOD"],
            status=CandidateStatus.ACTIVE,
        )
    )
    db_session.commit()
    return candidate_id


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


@pytest.fixture
def member(client: TestClient, db_session: Session, trip_id: str) -> tuple[dict[str, str], UUID]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname="지우", role=Role.MEMBER)
    )
    db_session.commit()
    return headers, user_id


def _vote_rows(db_session: Session, candidate_id: UUID) -> list[Vote]:
    return list(db_session.scalars(select(Vote).where(Vote.candidate_id == candidate_id)))


@pytest.mark.parametrize(
    "payload",
    [
        {"choice": "WANT", "memo": "  "},
        {"choice": "NEUTRAL", "memo": ""},
        {"choice": "HARD", "hard_reason": "DIET", "memo": " \n "},
    ],
)
def test_blank_memo_is_no_value(
    client: TestClient,
    candidate_id: UUID,
    member: tuple[dict[str, str], UUID],
    payload: dict[str, str],
) -> None:
    """앞뒤 공백을 지워 빈 메모는 '값 없음'이다(api.md 1장, D41). 어떤 의사든 null로 저장한다."""
    headers, _ = member
    response = client.put(f"/v1/candidates/{candidate_id}/vote", json=payload, headers=headers)

    assert response.status_code == 200
    assert response.json()["memo"] is None


def test_put_vote_replaces_choice_and_memo(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    member: tuple[dict[str, str], UUID],
) -> None:
    headers, user_id = member
    url = f"/v1/candidates/{candidate_id}/vote"
    cases = [
        ({"choice": "WANT"}, ("WANT", None, None), (1, 0, 0)),
        (
            {"choice": "HARD", "hard_reason": "DIET", "memo": "회는 못 먹어요"},
            ("HARD", "DIET", "회는 못 먹어요"),
            (0, 0, 1),
        ),
        ({"choice": "HARD", "hard_reason": "DIET"}, ("HARD", "DIET", None), (0, 0, 1)),
        ({"choice": "NEUTRAL"}, ("NEUTRAL", None, None), (0, 1, 0)),
    ]
    for payload, (choice, reason, memo), (want, neutral, hard) in cases:
        response = client.put(url, json=payload, headers=headers)
        assert response.status_code == 200
        assert response.json() == {
            "candidate_id": str(candidate_id),
            "choice": choice,
            "hard_reason": reason,
            "memo": memo,
            "votes": {"want": want, "neutral": neutral, "hard": hard, "voted": 1, "not_voted": 1},
        }
        [saved] = _vote_rows(db_session, candidate_id)
        assert (saved.user_id, saved.choice, saved.hard_reason, saved.memo) == (
            user_id,
            choice,
            reason,
            memo,
        )
        db_session.rollback()


@pytest.mark.parametrize(
    "payload",
    [
        {"choice": "HARD", "hard_reason": "DIET", "memo": "회는 못 먹어요"},
        {"choice": "WANT"},
        {"choice": "HARD", "hard_reason": "DIET", "memo": "날것은 못 먹어요"},
    ],
    ids=["same-vote", "changed-choice", "changed-memo"],
)
def test_put_vote_updates_timestamp(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    member: tuple[dict[str, str], UUID],
    payload: dict[str, str],
) -> None:
    headers, user_id = member
    previous_updated_at = datetime(2000, 1, 1, tzinfo=UTC)
    vote = Vote(
        candidate_id=candidate_id,
        user_id=user_id,
        choice=Choice.HARD,
        hard_reason=HardReason.DIET,
        memo="회는 못 먹어요",
        updated_at=previous_updated_at,
    )
    db_session.add(vote)
    db_session.commit()

    response = client.put(f"/v1/candidates/{candidate_id}/vote", json=payload, headers=headers)

    assert response.status_code == 200
    db_session.refresh(vote)
    assert vote.updated_at > previous_updated_at


def test_vote_counts_ignore_former_member(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    member: tuple[dict[str, str], UUID],
) -> None:
    _, former_member_id = _register_device(client)
    db_session.add(
        Vote(
            candidate_id=candidate_id,
            user_id=former_member_id,
            choice=Choice.HARD,
            hard_reason=HardReason.BUDGET,
        )
    )
    db_session.commit()
    response = client.put(
        f"/v1/candidates/{candidate_id}/vote", json={"choice": "WANT"}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["votes"] == {
        "want": 1,
        "neutral": 0,
        "hard": 0,
        "voted": 1,
        "not_voted": 1,
    }


@pytest.mark.parametrize(
    ("payload", "code", "field"),
    [
        ({"choice": "HARD"}, "HARD_REASON_REQUIRED", "hard_reason"),
        ({"choice": "HARD", "hard_reason": None}, "HARD_REASON_REQUIRED", "hard_reason"),
        ({}, "INVALID_INPUT", "choice"),
        ({"choice": "UNKNOWN"}, "INVALID_INPUT", "choice"),
        ({"choice": "HARD", "hard_reason": "UNKNOWN"}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": 10}, "INVALID_INPUT", "memo"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": "가" * 101}, "INVALID_INPUT", "memo"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": "가\x00나"}, "INVALID_INPUT", "memo"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": "\ud800"}, "INVALID_INPUT", "memo"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": "\udfff"}, "INVALID_INPUT", "memo"),
        ({"choice": "WANT", "hard_reason": "DIET"}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "WANT", "memo": " 메모 "}, "INVALID_INPUT", "memo"),
        ({"choice": "NEUTRAL", "hard_reason": "DIET"}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "   "}, "INVALID_INPUT", "choice"),
        # 문자열이 아닌 값은 공백을 지우지 않고 그대로 허용값 검사로 넘긴다.
        ({"choice": 123}, "INVALID_INPUT", "choice"),
        ({"choice": None}, "INVALID_INPUT", "choice"),
        ({"choice": ["WANT"]}, "INVALID_INPUT", "choice"),
        ({"choice": "HARD", "hard_reason": 123}, "INVALID_INPUT", "hard_reason"),
        # 공백만 있는 사유는 앞뒤 공백을 지우면 빈 문자열이다. 생략·null이 아니므로 사유 누락이
        # 아니라 허용값 밖의 값이다(빈 문자열과 같다).
        ({"choice": "HARD", "hard_reason": "   "}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "HARD", "hard_reason": ""}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "WANT", "hard_reason": " "}, "INVALID_INPUT", "hard_reason"),
    ],
)
def test_vote_rejects_invalid_input(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    payload: dict[str, object],
    code: str,
    field: str,
) -> None:
    response = client.put(
        f"/v1/candidates/{candidate_id}/vote",
        content=json.dumps(payload),
        headers={**auth_headers, "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["field"] == field
    assert _vote_rows(db_session, candidate_id) == []


@pytest.mark.parametrize(
    ("choice", "reason", "memo", "stored_memo"),
    [
        ("HARD", "DIET", " " + "가" * 100 + "\t", "가" * 100),
        ("HARD", "DIET", " \t\n", None),
        ("HARD", "DIET", None, None),
        ("WANT", None, None, None),
        ("NEUTRAL", None, None, None),
    ],
)
def test_vote_accepts_null_and_trims_hard_memo(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    choice: str,
    reason: str | None,
    memo: str | None,
    stored_memo: str | None,
) -> None:
    response = client.put(
        f"/v1/candidates/{candidate_id}/vote",
        json={"choice": choice, "hard_reason": reason, "memo": memo},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["memo"] == stored_memo
    [saved] = _vote_rows(db_session, candidate_id)
    assert saved.memo == stored_memo


@pytest.mark.parametrize(
    ("payload", "stored"),
    [
        ({"choice": " WANT "}, ("WANT", None, None)),
        ({"choice": "\tNEUTRAL\n"}, ("NEUTRAL", None, None)),
        ({"choice": " HARD ", "hard_reason": " DIET "}, ("HARD", "DIET", None)),
        (
            {"choice": "HARD", "hard_reason": "\tBUDGET ", "memo": " 비싸요 "},
            ("HARD", "BUDGET", "비싸요"),
        ),
    ],
)
def test_vote_trims_choice_and_hard_reason(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    payload: dict[str, str],
    stored: tuple[str, str | None, str | None],
) -> None:
    """의사와 사유도 앞뒤 공백을 지운 뒤 검사하고 저장한다(api.md 1장)."""
    response = client.put(f"/v1/candidates/{candidate_id}/vote", json=payload, headers=auth_headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["choice"], body["hard_reason"], body["memo"]) == stored
    [saved] = _vote_rows(db_session, candidate_id)
    assert (saved.choice, saved.hard_reason, saved.memo) == stored


def _confirm_candidate(connection: Connection, candidate_id: UUID) -> None:
    connection.execute(
        update(Candidate)
        .where(Candidate.id == candidate_id)
        .values(
            status=CandidateStatus.CONFIRMED,
            confirmed_by=Candidate.added_by,
            confirmed_at=datetime.now(UTC),
        )
    )


def test_vote_error_precedence(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    candidate_id: UUID,
    auth_headers: dict[str, str],
) -> None:
    stranger, _ = _register_device(client)
    url = f"/v1/candidates/{candidate_id}/vote"
    missing_url = f"/v1/candidates/{uuid4()}/vote"
    valid = {"choice": "WANT"}
    assert client.put(url, json=valid, headers=auth_headers).status_code == 200
    with db_engine.begin() as connection:
        _confirm_candidate(connection, candidate_id)

    cases = [
        (missing_url, None, {}, 401, "UNAUTHORIZED"),
        (missing_url, stranger, {}, 422, "INVALID_INPUT"),
        (missing_url, stranger, {"choice": "HARD"}, 422, "HARD_REASON_REQUIRED"),
        (missing_url, stranger, valid, 404, "NOT_FOUND"),
        (url, stranger, {}, 422, "INVALID_INPUT"),
        (url, stranger, valid, 403, "NOT_A_MEMBER"),
        (url, auth_headers, {"choice": "HARD"}, 422, "HARD_REASON_REQUIRED"),
        (url, auth_headers, {"choice": "NEUTRAL"}, 409, "CANDIDATE_LOCKED"),
    ]
    for path, headers, payload, status, code in cases:
        response = client.put(path, json=payload, headers=headers)
        assert response.status_code == status
        assert response.json()["error"]["code"] == code

    [saved] = _vote_rows(db_session, candidate_id)
    assert saved.choice == Choice.WANT


@pytest.mark.parametrize("same_user", [True, False], ids=["same-user", "different-members"])
def test_concurrent_puts_serialize_votes_and_counts(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    member: tuple[dict[str, str], UUID],
    same_user: bool,
) -> None:
    ready = Barrier(2, timeout=10)
    lock = Lock()
    first_connections: set[Connection] = set()

    def synchronize_candidate_reads(*args: Any) -> None:
        if "from candidates" not in args[2].lower():
            return
        with lock:
            if len(first_connections) == 2:
                return
            first_connections.add(args[0])
        ready.wait()

    # PG에서는 잠금을 얻기 전, SQLite에서는 두 읽기 트랜잭션이 열린 뒤 만난다.
    cursor_event = (
        "after_cursor_execute" if db_engine.dialect.name == "sqlite" else "before_cursor_execute"
    )
    url = f"/v1/candidates/{candidate_id}/vote"
    second_headers = auth_headers if same_user else member[0]
    event.listen(db_engine, cursor_event, synchronize_candidate_reads)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            want = pool.submit(client.put, url, json={"choice": "WANT"}, headers=auth_headers)
            neutral = pool.submit(
                client.put, url, json={"choice": "NEUTRAL"}, headers=second_headers
            )
            responses = [want.result(timeout=15), neutral.result(timeout=15)]
    finally:
        event.remove(db_engine, cursor_event, synchronize_candidate_reads)

    assert len(first_connections) == 2
    assert [response.status_code for response in responses] == [200, 200]
    counts = [response.json()["votes"] for response in responses]
    stored_choices = [vote.choice for vote in _vote_rows(db_session, candidate_id)]
    if same_user:
        assert [(row["voted"], row["not_voted"]) for row in counts] == [(1, 1), (1, 1)]
        assert [(row["want"], row["neutral"]) for row in counts] == [(1, 0), (0, 1)]
        assert len(stored_choices) == 1
    else:
        first, second = sorted(counts, key=lambda row: row["voted"])
        assert (first["voted"], first["not_voted"]) == (1, 1)
        assert second == {"want": 1, "neutral": 1, "hard": 0, "voted": 2, "not_voted": 0}
        assert sorted(stored_choices) == [Choice.NEUTRAL, Choice.WANT]


def test_confirmation_wins_over_concurrent_vote(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    candidate_id: UUID,
    auth_headers: dict[str, str],
) -> None:
    is_sqlite = db_engine.dialect.name == "sqlite"
    if is_sqlite:
        assert db_engine.url.database is not None
        with closing(sqlite3.connect(db_engine.url.database, autocommit=True)) as connection:
            assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)

    before_vote = Event()
    confirmation_committed = Event()
    candidate_reads: list[str] = []
    vote_pid: int | None = None

    def wait_for_confirmation(*args: Any) -> None:
        nonlocal vote_pid
        statement = args[2].lower()
        if "from candidates" not in statement:
            return
        candidate_reads.append(statement)
        if len(candidate_reads) == 1:
            if not is_sqlite:
                vote_pid = args[0].connection.driver_connection.info.backend_pid
            before_vote.set()
            if is_sqlite:
                assert confirmation_committed.wait(10)

    cursor_event = "after_cursor_execute" if is_sqlite else "before_cursor_execute"
    event.listen(db_engine, cursor_event, wait_for_confirmation)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with db_engine.begin() as writer:
                _confirm_candidate(writer, candidate_id)
                result = pool.submit(
                    client.put,
                    f"/v1/candidates/{candidate_id}/vote",
                    headers=auth_headers,
                    json={"choice": "WANT"},
                )
                assert before_vote.wait(10)
                if not is_sqlite:
                    # 확정 트랜잭션에 실제로 막힌 것을 확인한 뒤 커밋한다.
                    assert vote_pid is not None
                    blocked_by_writer = text(
                        "SELECT pg_backend_pid() = ANY(pg_blocking_pids(:vote_pid))"
                    )
                    deadline = monotonic() + 10
                    while not writer.scalar(blocked_by_writer, {"vote_pid": vote_pid}):
                        assert monotonic() < deadline
                        sleep(0.01)
            confirmation_committed.set()
            response = result.result(timeout=15)
    finally:
        event.remove(db_engine, cursor_event, wait_for_confirmation)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CANDIDATE_LOCKED"
    if is_sqlite:
        # 확정 전 읽기에서 쓰려다 SQLITE_BUSY_SNAPSHOT으로 되돌아와 다시 읽는다.
        assert len(candidate_reads) == 2
    else:
        [statement] = candidate_reads
        assert "for update" in statement
    assert _vote_rows(db_session, candidate_id) == []


def test_vote_recovers_from_duplicate_key_in_savepoint(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    member: tuple[dict[str, str], UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, user_id = member
    db_session.add(Vote(candidate_id=candidate_id, user_id=user_id, choice=Choice.WANT))
    db_session.commit()
    get_row = Session.get
    lookups = 0

    def miss_first_lookup(session: Session, entity: Any, ident: Any, **kwargs: Any) -> Any:
        nonlocal lookups
        if entity is Vote:
            lookups += 1
            if lookups == 1:
                # 삽입의 실제 PK 충돌이 일어나도록 첫 조회만 이전 상태를 돌려준다.
                return None
        return get_row(session, entity, ident, **kwargs)

    monkeypatch.setattr(Session, "get", miss_first_lookup)
    response = client.put(
        f"/v1/candidates/{candidate_id}/vote", headers=headers, json={"choice": "NEUTRAL"}
    )

    assert response.status_code == 200
    assert lookups == 2
    assert response.json()["votes"]["voted"] == 1
    [saved] = _vote_rows(db_session, candidate_id)
    assert saved.choice == Choice.NEUTRAL


@pytest.mark.parametrize(
    ("error_code", "attempts"),
    [(sqlite3.SQLITE_BUSY, 4), (sqlite3.SQLITE_ERROR, 1)],
    ids=["busy", "other-operational-error"],
)
def test_vote_retries_only_sqlite_busy(
    client: TestClient,
    auth_headers: dict[str, str],
    candidate_id: UUID,
    db_engine: Engine,
    error_code: int,
    attempts: int,
) -> None:
    reads = 0

    def fail_candidate_read(*args: Any) -> None:
        if "from candidates" not in args[2].lower():
            return
        nonlocal reads
        reads += 1
        original = sqlite3.OperationalError("test database error")
        original.sqlite_errorcode = error_code
        raise OperationalError(args[2], args[3], original)

    event.listen(db_engine, "before_cursor_execute", fail_candidate_read)
    try:
        response = client.put(
            f"/v1/candidates/{candidate_id}/vote", headers=auth_headers, json={"choice": "WANT"}
        )
    finally:
        event.remove(db_engine, "before_cursor_execute", fail_candidate_read)

    assert response.status_code == 500
    assert reads == attempts
