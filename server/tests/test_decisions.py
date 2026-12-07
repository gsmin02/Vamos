"""방장 확정·확정 취소(S-11) 테스트. 후보와 의사 표시는 DB에 직접 넣는다."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Lock
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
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

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _keep_loaded_rows(db_session: Session) -> None:
    """커밋한 행을 다시 읽지 않는다. 테스트 세션의 읽기 트랜잭션이 앱의 쓰기를 막지 않게 한다."""
    db_session.expire_on_commit = False


@pytest.fixture
def host_id(db_session: Session, trip_id: str) -> UUID:
    trip = db_session.get(Trip, UUID(trip_id))
    assert trip is not None
    host = trip.host_user_id
    db_session.rollback()  # 읽기 트랜잭션을 끝내 앱의 쓰기를 막지 않는다.
    return host


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


def _add_member(
    client: TestClient, db_session: Session, trip_id: str, nickname: str
) -> tuple[dict[str, str], UUID]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname=nickname, role=Role.MEMBER)
    )
    db_session.commit()
    return headers, user_id


def _add_candidate(
    db_session: Session,
    trip_id: str,
    added_by: UUID,
    *,
    name: str,
    categories: Sequence[str] = ("FOOD",),
    created_at: datetime = T0,
    confirmed_at: datetime | None = None,
    candidate_id: UUID | None = None,
) -> Candidate:
    """confirmed_at을 주면 added_by가 그 시각에 확정한 후보다."""
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=f"place-{uuid4().hex[:8]}",
        name=name,
        address=f"부산 {name} 지번",
        road_address=f"부산 {name} 도로명",
        lat=35.158,
        lng=129.16,
        category_group_code="CE7",
        place_url="https://place.map.kakao.com/1",
    )
    db_session.add(place)
    db_session.flush()
    candidate = Candidate(
        id=candidate_id or uuid4(),
        trip_id=UUID(trip_id),
        place_id=place.id,
        added_by=added_by,
        categories=list(categories),
        reason=None,
        status=CandidateStatus.ACTIVE if confirmed_at is None else CandidateStatus.CONFIRMED,
        confirmed_by=None if confirmed_at is None else added_by,
        confirmed_at=confirmed_at,
        created_at=created_at,
    )
    db_session.add(candidate)
    db_session.commit()
    return candidate


def _vote(
    db_session: Session,
    candidate: Candidate,
    user_id: UUID,
    choice: Choice,
    hard_reason: HardReason | None = None,
) -> None:
    db_session.add(
        Vote(
            candidate_id=candidate.id,
            user_id=user_id,
            choice=choice,
            hard_reason=hard_reason,
            updated_at=T0,
        )
    )
    db_session.commit()


def _error(response: httpx2.Response) -> tuple[int, str, str | None]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


def _stored(
    db_session: Session, candidate_id: UUID
) -> tuple[CandidateStatus, datetime | None, UUID | None]:
    """DB에 저장된 (상태, 확정 시각, 확정한 사람)."""
    db_session.expire_all()
    row = db_session.get(Candidate, candidate_id)
    assert row is not None
    stored = row.status, row.confirmed_at, row.confirmed_by
    db_session.rollback()
    return stored


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


# --- 확정·확정 취소 ---


def _confirm(client: TestClient, candidate_id: object, headers: dict[str, str]) -> httpx2.Response:
    return client.post(f"/v1/candidates/{candidate_id}/confirm", headers=headers)


def _unconfirm(
    client: TestClient, candidate_id: object, headers: dict[str, str]
) -> httpx2.Response:
    return client.delete(f"/v1/candidates/{candidate_id}/confirm", headers=headers)


@pytest.fixture
def candidate(db_session: Session, trip_id: str, host_id: UUID) -> Candidate:
    return _add_candidate(db_session, trip_id, host_id, name="바모스커피", categories=["CAFE"])


def test_host_confirms_candidate_and_gets_candidate_summary(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    candidate: Candidate,
) -> None:
    before = datetime.now(UTC)

    response = _confirm(client, candidate.id, auth_headers)

    assert response.status_code == 200, response.text
    status, confirmed_at, confirmed_by = _stored(db_session, candidate.id)
    assert status == CandidateStatus.CONFIRMED
    assert confirmed_by == host_id
    assert confirmed_at is not None and before <= confirmed_at <= datetime.now(UTC)
    summary = response.json()
    assert summary["status"] == "CONFIRMED"
    assert summary["confirmed_at"] == _iso(confirmed_at)
    listed = client.get(f"/v1/trips/{trip_id}/candidates", headers=auth_headers)
    assert summary == listed.json()["candidates"][0]


def test_confirm_twice_keeps_first_confirmation(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    first_at = T0 + timedelta(days=1)
    confirmed = _add_candidate(db_session, trip_id, host_id, name="확정", confirmed_at=first_at)

    response = _confirm(client, confirmed.id, auth_headers)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CONFIRMED"
    assert response.json()["confirmed_at"] == _iso(first_at)
    assert _stored(db_session, confirmed.id) == (CandidateStatus.CONFIRMED, first_at, host_id)


def test_host_unconfirms_candidate(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    confirmed = _add_candidate(
        db_session, trip_id, host_id, name="확정", confirmed_at=T0 + timedelta(days=1)
    )

    response = _unconfirm(client, confirmed.id, auth_headers)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ACTIVE"
    assert response.json()["confirmed_at"] is None
    assert _stored(db_session, confirmed.id) == (CandidateStatus.ACTIVE, None, None)


def test_unconfirm_active_candidate_changes_nothing(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    candidate: Candidate,
) -> None:
    response = _unconfirm(client, candidate.id, auth_headers)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ACTIVE"
    assert response.json()["confirmed_at"] is None
    assert _stored(db_session, candidate.id) == (CandidateStatus.ACTIVE, None, None)


def test_confirm_then_unconfirm_then_confirm_sets_new_time(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], candidate: Candidate
) -> None:
    first = _confirm(client, candidate.id, auth_headers).json()["confirmed_at"]
    assert _unconfirm(client, candidate.id, auth_headers).status_code == 200

    again = _confirm(client, candidate.id, auth_headers)

    assert again.status_code == 200
    _, confirmed_at, _ = _stored(db_session, candidate.id)
    assert confirmed_at is not None
    assert again.json()["confirmed_at"] == _iso(confirmed_at) >= first


@pytest.mark.parametrize(
    "votes",
    [
        [],  # 아무도 의사를 밝히지 않음(관심 낮음)
        [Choice.HARD],  # 어려워요 있음(조율 필요)
        [Choice.WANT],  # 미투표자 있는 합의 가능
    ],
)
def test_host_confirms_regardless_of_votes(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    candidate: Candidate,
    votes: list[Choice],
) -> None:
    """확인 대화상자는 앱이 띄운다. 서버는 묶음과 관계없이 확정한다(api.md 7.21)."""
    _, friend = _add_member(client, db_session, trip_id, "민준")
    for choice in votes:
        reason = HardReason.DIET if choice == Choice.HARD else None
        _vote(db_session, candidate, friend, choice, reason)

    response = _confirm(client, candidate.id, auth_headers)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CONFIRMED"
    assert response.json()["votes"]["voted"] == len(votes)
    assert response.json()["votes"]["not_voted"] == 2 - len(votes)


def _run_concurrently(
    db_engine: Engine, first: Any, second: Any
) -> tuple[httpx2.Response, httpx2.Response]:
    """두 요청이 모두 후보 행을 읽은(PG는 잠그기 직전인) 뒤 진행하게 한다."""
    ready = Barrier(2, timeout=10)
    lock = Lock()
    reads = 0

    def synchronize_first_reads(*args: Any) -> None:
        if "from candidates" not in args[2].lower():
            return
        nonlocal reads
        with lock:
            reads += 1
            first_attempt = reads <= 2
        if first_attempt:
            ready.wait()

    # SQLite에서는 두 요청이 읽은 뒤 쓰기를 시도한다. PG에서는 행 잠금 전에 만난다.
    cursor_event = (
        "after_cursor_execute" if db_engine.dialect.name == "sqlite" else "before_cursor_execute"
    )
    event.listen(db_engine, cursor_event, synchronize_first_reads)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = executor.submit(first), executor.submit(second)
            return futures[0].result(timeout=30), futures[1].result(timeout=30)
    finally:
        event.remove(db_engine, cursor_event, synchronize_first_reads)


def test_concurrent_confirms_keep_first_confirmed_at(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    host_id: UUID,
    candidate: Candidate,
) -> None:
    candidate_id = candidate.id

    responses = _run_concurrently(
        db_engine,
        lambda: _confirm(client, candidate_id, auth_headers),
        lambda: _confirm(client, candidate_id, auth_headers),
    )

    assert [response.status_code for response in responses] == [200, 200]
    status, confirmed_at, confirmed_by = _stored(db_session, candidate_id)
    assert (status, confirmed_by) == (CandidateStatus.CONFIRMED, host_id)
    assert confirmed_at is not None
    assert [response.json()["confirmed_at"] for response in responses] == [_iso(confirmed_at)] * 2


def test_concurrent_confirm_and_unconfirm_leave_a_consistent_candidate(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    host_id: UUID,
    candidate: Candidate,
) -> None:
    candidate_id = candidate.id

    responses = _run_concurrently(
        db_engine,
        lambda: _confirm(client, candidate_id, auth_headers),
        lambda: _unconfirm(client, candidate_id, auth_headers),
    )

    assert [response.status_code for response in responses] == [200, 200]
    for response in responses:
        summary = response.json()
        assert (summary["status"] == "CONFIRMED") == (summary["confirmed_at"] is not None)
    status, confirmed_at, confirmed_by = _stored(db_session, candidate_id)
    if status == CandidateStatus.CONFIRMED:
        assert confirmed_at is not None and confirmed_by == host_id
        assert responses[0].json()["confirmed_at"] == _iso(confirmed_at)
    else:
        assert (confirmed_at, confirmed_by) == (None, None)
    assert status in {response.json()["status"] for response in responses}


# --- 확정 권한 ---


@pytest.mark.parametrize("request_confirm", [_confirm, _unconfirm])
@pytest.mark.parametrize("confirmed_at", [None, T0 + timedelta(days=1)])
def test_member_cannot_confirm_or_unconfirm(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    host_id: UUID,
    request_confirm: Any,
    confirmed_at: datetime | None,
) -> None:
    """일행의 확정·확정 취소는 403 HOST_ONLY이고 후보를 바꾸지 않는다(TC-16, NFR-005)."""
    friend_headers, _ = _add_member(client, db_session, trip_id, "민준")
    target = _add_candidate(db_session, trip_id, host_id, name="후보", confirmed_at=confirmed_at)
    before = _stored(db_session, target.id)

    response = request_confirm(client, target.id, friend_headers)

    assert _error(response) == (403, "HOST_ONLY", None)
    assert _stored(db_session, target.id) == before


@pytest.mark.parametrize("request_confirm", [_confirm, _unconfirm])
def test_confirm_error_precedence(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    candidate: Candidate,
    request_confirm: Any,
) -> None:
    """401 → 422(경로) → 404(후보 없음) → 403(비멤버) → 403(일행) 순이다."""
    missing = uuid4()
    stranger, _ = _register_device(client)
    friend_headers, _ = _add_member(client, db_session, trip_id, "민준")

    assert _error(request_confirm(client, "not-a-uuid", {})) == (401, "UNAUTHORIZED", None)
    assert _error(request_confirm(client, missing, {})) == (401, "UNAUTHORIZED", None)
    assert _error(request_confirm(client, "not-a-uuid", stranger)) == (
        422,
        "INVALID_INPUT",
        "candidate_id",
    )
    assert _error(request_confirm(client, missing, stranger)) == (404, "NOT_FOUND", None)
    assert _error(request_confirm(client, missing, friend_headers)) == (404, "NOT_FOUND", None)
    assert _error(request_confirm(client, candidate.id, stranger)) == (403, "NOT_A_MEMBER", None)
    assert _error(request_confirm(client, candidate.id, friend_headers)) == (
        403,
        "HOST_ONLY",
        None,
    )
    assert _stored(db_session, candidate.id) == (CandidateStatus.ACTIVE, None, None)
