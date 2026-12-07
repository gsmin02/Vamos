"""방장 확정·확정 취소와 범주별 확정 목록(S-11) 테스트. 후보와 의사 표시는 DB에 직접 넣는다."""

from collections.abc import Iterator, Sequence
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
    SharedItem,
    ShareStatus,
    SourceType,
    Trip,
    TripMember,
    User,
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
    with_place_details: bool = True,
) -> Candidate:
    """confirmed_at을 주면 added_by가 그 시각에 확정한 후보다.

    with_place_details가 거짓이면 장소의 선택 필드(지번·도로명 주소, 장소 링크)가 비어 있다.
    """
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=f"place-{uuid4().hex[:8]}",
        name=name,
        address=f"부산 {name} 지번" if with_place_details else None,
        road_address=f"부산 {name} 도로명" if with_place_details else None,
        lat=35.158,
        lng=129.16,
        category_group_code="CE7",
        place_url="https://place.map.kakao.com/1" if with_place_details else None,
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
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """확정 취소 뒤 다시 확정하면 처음 확정 시각을 버리고 새 시각을 기록한다(api.md 8.2)."""
    confirmed = _add_candidate(db_session, trip_id, host_id, name="확정", confirmed_at=T0)
    assert _unconfirm(client, confirmed.id, auth_headers).status_code == 200
    before = datetime.now(UTC)

    again = _confirm(client, confirmed.id, auth_headers)

    assert again.status_code == 200
    _, confirmed_at, _ = _stored(db_session, confirmed.id)
    assert confirmed_at is not None
    assert T0 < before <= confirmed_at <= datetime.now(UTC)
    assert again.json()["confirmed_at"] == _iso(confirmed_at)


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


def test_confirm_locks_votes_and_unconfirm_unlocks_them(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    candidate: Candidate,
) -> None:
    """확정하면 의사 표시가 잠기고 확정 취소하면 풀린다(TC-15, api.md 8.2)."""
    friend_headers, _ = _add_member(client, db_session, trip_id, "민준")
    vote_url = f"/v1/candidates/{candidate.id}/vote"

    assert _confirm(client, candidate.id, auth_headers).status_code == 200
    locked = client.put(vote_url, json={"choice": "WANT"}, headers=friend_headers)
    assert _error(locked) == (409, "CANDIDATE_LOCKED", None)

    assert _unconfirm(client, candidate.id, auth_headers).status_code == 200
    unlocked = client.put(vote_url, json={"choice": "WANT"}, headers=friend_headers)
    assert unlocked.status_code == 200, unlocked.text
    assert unlocked.json()["votes"]["want"] == 1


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


# --- 범주별 확정 목록 ---


def _decisions(client: TestClient, trip_id: str, headers: dict[str, str]) -> httpx2.Response:
    return client.get(f"/v1/trips/{trip_id}/decisions", headers=headers)


def _grouped_names(response: httpx2.Response) -> list[tuple[str, list[str]]]:
    assert response.status_code == 200, response.text
    return [
        (group["category"], [candidate["name"] for candidate in group["candidates"]])
        for group in response.json()["groups"]
    ]


def _add_source(
    db_session: Session,
    candidate: Candidate,
    shared_by: UUID,
    *,
    url: str | None,
    created_at: datetime = T0,
    status: ShareStatus = ShareStatus.CONFIRMED,
    share_id: UUID | None = None,
) -> None:
    db_session.add(
        SharedItem(
            id=share_id or uuid4(),
            trip_id=candidate.trip_id,
            shared_by=shared_by,
            client_request_id=uuid4(),
            source_url=url,
            normalized_url=url,
            source_type=SourceType.INSTAGRAM if url else SourceType.OTHER,
            shared_text=None if url else "장소명",
            status=status,
            candidate_id=candidate.id,
            created_at=created_at,
        )
    )
    db_session.commit()


def _former_member(db_session: Session) -> UUID:
    """여행방에서 빠진 사용자(멤버십 행이 없다)."""
    user = User(device_token_hash=uuid4().hex)
    db_session.add(user)
    db_session.commit()
    return user.id


@pytest.fixture
def statements(db_engine: Engine) -> Iterator[list[str]]:
    """앱이 실행한 SQL 문."""
    executed: list[str] = []

    def record(*args: Any) -> None:
        executed.append(args[2])

    event.listen(db_engine, "before_cursor_execute", record)
    yield executed
    event.remove(db_engine, "before_cursor_execute", record)


def test_decisions_are_empty_without_confirmed_candidates(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, candidate: Candidate
) -> None:
    response = _decisions(client, trip_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {"groups": []}


def test_decisions_return_decided_candidate(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    confirmed_at = T0 + timedelta(days=1)
    decided = _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="바모스커피",
        categories=["CAFE", "SHOP"],
        confirmed_at=confirmed_at,
    )
    former = _former_member(db_session)
    later, earlier = UUID(int=2), UUID(int=1)
    _add_source(db_session, decided, host_id, url="https://blog.naver.com/b", share_id=later)
    _add_source(db_session, decided, former, url=None, created_at=T0 - timedelta(hours=1))
    _add_source(db_session, decided, host_id, url="https://www.instagram.com/p/a", share_id=earlier)
    # 후보와 연결된 채 버린 항목도 출처가 아니다(상태로 거른다).
    _add_source(db_session, decided, host_id, url="https://x.com/1", status=ShareStatus.DISCARDED)

    response = _decisions(client, trip_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "groups": [
            {
                "category": "CAFE",
                "candidates": [
                    {
                        "candidate_id": str(decided.id),
                        "name": "바모스커피",
                        "categories": ["CAFE", "SHOP"],
                        "address": "부산 바모스커피 지번",
                        "road_address": "부산 바모스커피 도로명",
                        "place_url": "https://place.map.kakao.com/1",
                        "sources": [
                            {"source_type": "OTHER", "source_url": None},
                            {
                                "source_type": "INSTAGRAM",
                                "source_url": "https://www.instagram.com/p/a",
                            },
                            {"source_type": "INSTAGRAM", "source_url": "https://blog.naver.com/b"},
                        ],
                        "confirmed_at": "2026-12-02T10:00:00Z",
                    }
                ],
            }
        ]
    }


def test_decisions_return_null_place_details_and_empty_sources(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """값이 없는 장소 필드는 null로, 출처가 없으면 빈 배열로 내려준다(api.md 1장, 6.16)."""
    decided = _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="이름만",
        confirmed_at=datetime(2026, 12, 2, 1, 2, 3, 456789, tzinfo=UTC),
        with_place_details=False,
    )

    response = _decisions(client, trip_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "groups": [
            {
                "category": "FOOD",
                "candidates": [
                    {
                        "candidate_id": str(decided.id),
                        "name": "이름만",
                        "categories": ["FOOD"],
                        "address": None,
                        "road_address": None,
                        "place_url": None,
                        "sources": [],
                        "confirmed_at": "2026-12-02T01:02:03.456789Z",
                    }
                ],
            }
        ]
    }


def test_decisions_groups_follow_category_display_order(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """묶음은 api.md 4장 Category 표의 표시 순서를 따른다. 범주를 모두 채워 순서를 고정한다."""
    display_order = ["FOOD", "CAFE", "SIGHT", "CULTURE", "SHOP", "STAY", "ETC"]
    for category in reversed(display_order):
        _add_candidate(
            db_session, trip_id, host_id, name=category, categories=[category], confirmed_at=T0
        )

    response = _decisions(client, trip_id, auth_headers)

    assert [category for category, _ in _grouped_names(response)] == display_order


def test_decisions_group_by_first_category_in_category_order(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """묶음은 Category 순, 묶음 안은 확정한 순 → 등록한 순 → 후보 ID 순이다(D17, api.md 6.16)."""
    day = T0 + timedelta(days=1)
    other_headers, other_host = _register_device(client)
    other_trip = client.post(
        "/v1/trips",
        json={
            "name": "다른 여행",
            "region_code": "BUSAN",
            "region_name": "부산",
            "nickname": "다른",
        },
        headers=other_headers,
    ).json()["trip"]["trip_id"]
    _add_candidate(db_session, other_trip, other_host, name="다른 여행방", confirmed_at=day)
    _add_candidate(db_session, trip_id, host_id, name="확정 전", categories=["FOOD"])
    _add_candidate(
        db_session, trip_id, host_id, name="숙소", categories=["STAY", "FOOD"], confirmed_at=day
    )
    _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="늦게 확정",
        categories=["FOOD"],
        confirmed_at=day + timedelta(hours=1),
    )
    _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="같은 시각 ID 큼",
        categories=["FOOD"],
        confirmed_at=day,
        candidate_id=UUID(int=2),
    )
    _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="같은 시각 ID 작음",
        categories=["FOOD"],
        confirmed_at=day,
        candidate_id=UUID(int=1),
    )
    _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="먼저 등록",
        categories=["FOOD", "CAFE"],
        confirmed_at=day,
        created_at=T0 - timedelta(days=1),
    )
    _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="카페",
        categories=["CAFE", "FOOD", "ETC"],
        confirmed_at=day + timedelta(days=1),
    )

    response = _decisions(client, trip_id, auth_headers)

    assert _grouped_names(response) == [
        ("FOOD", ["먼저 등록", "같은 시각 ID 작음", "같은 시각 ID 큼", "늦게 확정"]),
        ("CAFE", ["카페"]),
        ("STAY", ["숙소"]),
    ]


def test_decisions_follow_changed_category_order_and_confirmation(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """범주 순서를 바꾸면 새 첫 범주 묶음으로 옮기고, 확정 취소하면 빠진다(D17)."""
    friend_headers, _ = _add_member(client, db_session, trip_id, "민준")
    decided = _add_candidate(
        db_session, trip_id, host_id, name="바모스커피", categories=["CAFE", "SHOP"]
    )
    assert _confirm(client, decided.id, auth_headers).status_code == 200
    assert _grouped_names(_decisions(client, trip_id, friend_headers)) == [("CAFE", ["바모스커피"])]

    patched = client.patch(
        f"/v1/candidates/{decided.id}", json={"categories": ["SHOP", "CAFE"]}, headers=auth_headers
    )
    assert patched.status_code == 200

    assert _grouped_names(_decisions(client, trip_id, friend_headers)) == [("SHOP", ["바모스커피"])]
    assert _unconfirm(client, decided.id, auth_headers).status_code == 200
    assert _decisions(client, trip_id, friend_headers).json() == {"groups": []}


def test_decisions_queries_do_not_grow_with_candidates(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    statements: list[str],
) -> None:
    """확정 후보 수와 관계없이 같은 수의 쿼리로 목록을 만든다(N+1 없음)."""
    first = _add_candidate(db_session, trip_id, host_id, name="첫째", confirmed_at=T0)
    _add_source(db_session, first, host_id, url="https://x.com/0")
    statements.clear()
    assert _grouped_names(_decisions(client, trip_id, auth_headers)) == [("FOOD", ["첫째"])]
    one = len(statements)

    for number, category in enumerate(["CAFE", "SIGHT"], start=1):
        decided = _add_candidate(
            db_session,
            trip_id,
            host_id,
            name=f"후보{number}",
            categories=[category],
            confirmed_at=T0,
        )
        _add_source(db_session, decided, host_id, url=f"https://x.com/{number}")
    statements.clear()
    assert len(_grouped_names(_decisions(client, trip_id, auth_headers))) == 3

    assert len(statements) == one


def test_decisions_error_precedence(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    """401 → 422(경로) → 404(여행방 없음) → 403(비멤버) 순이다."""
    missing = str(uuid4())
    stranger, _ = _register_device(client)

    assert _error(_decisions(client, "not-a-uuid", {})) == (401, "UNAUTHORIZED", None)
    assert _error(_decisions(client, "not-a-uuid", stranger)) == (422, "INVALID_INPUT", "trip_id")
    assert _error(_decisions(client, missing, stranger)) == (404, "NOT_FOUND", None)
    assert _error(_decisions(client, trip_id, stranger)) == (403, "NOT_A_MEMBER", None)
