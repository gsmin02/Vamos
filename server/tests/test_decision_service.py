"""집계 결과(S-10) 테스트. 집계 함수는 DB 없이 검증한다."""

import sqlite3
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, event, insert, update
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
    User,
    Vote,
)
from vamos.services.decision_service import ResultEntry, aggregate_results

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
MEMBERS = [uuid4() for _ in range(4)]  # 여행방 멤버 4명


# --- 집계 함수(DB 없음) ---


def _candidate(
    *,
    created_at: datetime = T0,
    candidate_id: UUID | None = None,
    status: CandidateStatus = CandidateStatus.ACTIVE,
) -> Candidate:
    return Candidate(
        id=candidate_id or uuid4(),
        trip_id=uuid4(),
        place_id=uuid4(),
        added_by=uuid4(),
        categories=["FOOD"],
        status=status,
        created_at=created_at,
    )


def _votes(
    candidate: Candidate,
    *choices: Choice | tuple[Choice, HardReason],
    voters: Sequence[UUID] = MEMBERS,
) -> list[Vote]:
    """choices를 voters가 차례로 남긴 의사."""
    votes = []
    for user_id, value in zip(voters, choices, strict=False):
        choice, reason = value if isinstance(value, tuple) else (value, None)
        votes.append(
            Vote(candidate_id=candidate.id, user_id=user_id, choice=choice, hard_reason=reason)
        )
    assert len(votes) == len(choices)
    return votes


def _names(entries: Sequence[ResultEntry]) -> list[str]:
    return [entry.name for entry in entries]


def test_want_without_hard_is_agreeable() -> None:
    """TC-04: 가고 싶어요 2, 상관없어요 1 → 합의 가능."""
    candidate = _candidate()
    votes = _votes(candidate, Choice.WANT, Choice.WANT, Choice.NEUTRAL)

    results = aggregate_results([candidate], {candidate.id: "카페"}, votes, MEMBERS)

    [entry] = results.agreeable
    assert (entry.candidate, entry.name) == (candidate, "카페")
    assert (entry.votes.want, entry.votes.neutral, entry.votes.hard) == (2, 1, 0)
    assert entry.hard_reasons == []
    assert results.needs_discussion == results.low_interest == []


def test_groups_sort_by_want_then_neutral_then_created_at_then_id() -> None:
    """TC-05: 같은 묶음 안에서 가고 싶어요 → 상관없어요 → 등록 순 → 후보 ID 순이다."""
    late_more_want = _candidate(created_at=T0 + timedelta(hours=3))
    more_neutral = _candidate(created_at=T0 + timedelta(hours=2))
    early = _candidate(created_at=T0)
    same_time_second = _candidate(created_at=T0 + timedelta(hours=1), candidate_id=UUID(int=2))
    same_time_first = _candidate(created_at=T0 + timedelta(hours=1), candidate_id=UUID(int=1))
    names = {
        late_more_want.id: "가고 싶어요 2",
        more_neutral.id: "상관없어요 1",
        early.id: "먼저 등록",
        same_time_second.id: "같은 시각 ID 2",
        same_time_first.id: "같은 시각 ID 1",
    }
    votes = [
        *_votes(late_more_want, Choice.WANT, Choice.WANT),
        *_votes(more_neutral, Choice.WANT, Choice.NEUTRAL),
        *_votes(early, Choice.WANT),
        *_votes(same_time_second, Choice.WANT),
        *_votes(same_time_first, Choice.WANT),
    ]
    candidates = [same_time_second, early, more_neutral, same_time_first, late_more_want]

    results = aggregate_results(candidates, names, votes, MEMBERS)

    assert _names(results.agreeable) == [
        "가고 싶어요 2",
        "상관없어요 1",
        "먼저 등록",
        "같은 시각 ID 1",
        "같은 시각 ID 2",
    ]


def test_needs_discussion_sorts_like_other_groups_regardless_of_hard_count() -> None:
    """조율 필요 묶음도 가고 싶어요 → 상관없어요 → 등록 순 → 후보 ID 순이다.

    어려워요 수는 순서를 바꾸지 않는다. 가고 싶어요와 상관없어요가 같으면 어려워요가 많아도
    먼저 등록한 후보가 앞이다.
    """
    hard = (Choice.HARD, HardReason.DIET)
    late_more_want = _candidate(created_at=T0 + timedelta(hours=3))
    more_neutral = _candidate(created_at=T0 + timedelta(hours=2))
    early_most_hard = _candidate(created_at=T0)
    same_time_second = _candidate(created_at=T0 + timedelta(hours=1), candidate_id=UUID(int=2))
    same_time_first = _candidate(created_at=T0 + timedelta(hours=1), candidate_id=UUID(int=1))
    names = {
        late_more_want.id: "가고 싶어요 2",
        more_neutral.id: "상관없어요 1",
        early_most_hard.id: "먼저 등록, 어려워요 3",
        same_time_second.id: "같은 시각 ID 2, 어려워요 2",
        same_time_first.id: "같은 시각 ID 1, 어려워요 1",
    }
    votes = [
        *_votes(late_more_want, Choice.WANT, Choice.WANT, hard),
        *_votes(more_neutral, Choice.WANT, Choice.NEUTRAL, hard),
        *_votes(early_most_hard, Choice.WANT, hard, hard, hard),
        *_votes(same_time_second, Choice.WANT, hard, hard),
        *_votes(same_time_first, Choice.WANT, hard),
    ]
    candidates = [same_time_second, early_most_hard, more_neutral, same_time_first, late_more_want]

    results = aggregate_results(candidates, names, votes, MEMBERS)

    assert results.agreeable == results.low_interest == []
    assert _names(results.needs_discussion) == [
        "가고 싶어요 2",
        "상관없어요 1",
        "먼저 등록, 어려워요 3",
        "같은 시각 ID 1, 어려워요 1",
        "같은 시각 ID 2, 어려워요 2",
    ]


def test_low_interest_sorts_by_neutral_then_created_at_then_id() -> None:
    """관심 낮음 묶음은 가고 싶어요가 모두 0이므로 상관없어요 → 등록 순 → 후보 ID 순이다."""
    late_more_neutral = _candidate(created_at=T0 + timedelta(hours=3))
    early = _candidate(created_at=T0)
    same_time_second = _candidate(created_at=T0 + timedelta(hours=1), candidate_id=UUID(int=2))
    same_time_first = _candidate(created_at=T0 + timedelta(hours=1), candidate_id=UUID(int=1))
    no_votes = _candidate(created_at=T0 - timedelta(hours=1))
    names = {
        late_more_neutral.id: "상관없어요 2",
        early.id: "먼저 등록",
        same_time_second.id: "같은 시각 ID 2",
        same_time_first.id: "같은 시각 ID 1",
        no_votes.id: "의사 없음",
    }
    votes = [
        *_votes(late_more_neutral, Choice.NEUTRAL, Choice.NEUTRAL),
        *_votes(early, Choice.NEUTRAL),
        *_votes(same_time_second, Choice.NEUTRAL),
        *_votes(same_time_first, Choice.NEUTRAL),
    ]
    candidates = [same_time_second, no_votes, early, same_time_first, late_more_neutral]

    results = aggregate_results(candidates, names, votes, MEMBERS)

    assert results.agreeable == results.needs_discussion == []
    assert _names(results.low_interest) == [
        "상관없어요 2",
        "먼저 등록",
        "같은 시각 ID 1",
        "같은 시각 ID 2",
        "의사 없음",
    ]


def test_only_neutral_or_no_votes_is_low_interest() -> None:
    """TC-06: 전원 상관없어요와 아무도 의사를 밝히지 않은 후보는 관심 낮음이다."""
    all_neutral = _candidate(created_at=T0)
    no_votes = _candidate(created_at=T0 + timedelta(hours=1))
    names = {all_neutral.id: "전원 상관없어요", no_votes.id: "의사 없음"}
    votes = _votes(all_neutral, Choice.NEUTRAL, Choice.NEUTRAL, Choice.NEUTRAL)

    results = aggregate_results([no_votes, all_neutral], names, votes, MEMBERS)

    assert _names(results.low_interest) == ["전원 상관없어요", "의사 없음"]
    assert results.agreeable == results.needs_discussion == []
    empty = results.low_interest[1]
    assert (empty.votes.want, empty.votes.neutral, empty.votes.hard) == (0, 0, 0)


def test_all_members_neutral_is_low_interest() -> None:
    """TC-06: 멤버 4명 모두 상관없어요 → 관심 낮음이다."""
    candidate = _candidate()
    votes = _votes(candidate, *[Choice.NEUTRAL] * len(MEMBERS))

    results = aggregate_results([candidate], {candidate.id: "카페"}, votes, MEMBERS)

    assert results.agreeable == results.needs_discussion == []
    [entry] = results.low_interest
    assert (entry.votes.want, entry.votes.neutral, entry.votes.hard) == (0, 4, 0)
    assert (entry.votes.voted, entry.votes.not_voted) == (4, 0)


@pytest.mark.parametrize(("member_count", "voters"), [(0, 0), (1, 1), (2, 1), (3, 3), (4, 2)])
def test_member_count_bounds(member_count: int, voters: int) -> None:
    """멤버 0~4명에서 member_count, voted, not_voted가 맞다."""
    members = MEMBERS[:member_count]
    candidate = _candidate()
    votes = _votes(candidate, *[Choice.WANT] * voters, voters=members)

    results = aggregate_results([candidate], {candidate.id: "카페"}, votes, members)

    assert results.member_count == member_count
    [entry] = [*results.agreeable, *results.needs_discussion, *results.low_interest]
    assert (entry.votes.voted, entry.votes.not_voted) == (voters, member_count - voters)


def test_any_hard_needs_discussion_with_reasons() -> None:
    """TC-07: 가고 싶어요 3, 어려워요 1 → 조율 필요이고 사유별 인원을 싣는다."""
    popular = _candidate(created_at=T0)
    reasons = _candidate(created_at=T0 + timedelta(hours=1))
    names = {popular.id: "횟집", reasons.id: "사유 여럿"}
    votes = [
        *_votes(popular, Choice.WANT, Choice.WANT, Choice.WANT, (Choice.HARD, HardReason.DIET)),
        *_votes(
            reasons,
            (Choice.HARD, HardReason.OTHER),
            (Choice.HARD, HardReason.BUDGET),
            (Choice.HARD, HardReason.OTHER),
            (Choice.HARD, HardReason.DISTANCE),
        ),
    ]

    results = aggregate_results([reasons, popular], names, votes, MEMBERS)

    assert results.agreeable == results.low_interest == []
    first, second = results.needs_discussion
    assert first.name == "횟집"
    assert (first.votes.want, first.votes.hard) == (3, 1)
    assert first.hard_reasons == [(HardReason.DIET, 1)]
    assert second.hard_reasons == [
        (HardReason.OTHER, 2),
        (HardReason.BUDGET, 1),
        (HardReason.DISTANCE, 1),
    ]


def test_confirmed_candidates_stay_in_their_group() -> None:
    """확정된 후보도 묶음에 들어가고 status로 구분한다(api.md 6.15)."""
    confirmed = _candidate(status=CandidateStatus.CONFIRMED)
    votes = _votes(confirmed, Choice.WANT)

    results = aggregate_results([confirmed], {confirmed.id: "확정"}, votes, MEMBERS)

    assert [entry.candidate.status for entry in results.agreeable] == [CandidateStatus.CONFIRMED]


def test_one_want_of_four_members_is_agreeable_with_three_not_voted() -> None:
    """TC-21: 멤버 4명 중 1명만 가고 싶어요 → 합의 가능, 의사 1명, 미투표 3명."""
    candidate = _candidate()
    votes = _votes(candidate, Choice.WANT)

    results = aggregate_results([candidate], {candidate.id: "카페"}, votes, MEMBERS)

    assert results.member_count == 4
    [entry] = results.agreeable
    assert (entry.votes.voted, entry.votes.not_voted) == (1, 3)


def test_votes_of_non_members_are_not_counted() -> None:
    """지금 멤버가 아닌 사용자(빠진 멤버)의 의사는 인원과 사유에서 모두 뺀다."""
    candidate = _candidate()
    former = uuid4()
    votes = [
        *_votes(candidate, Choice.WANT),
        *_votes(candidate, (Choice.HARD, HardReason.DIET), voters=[former]),
    ]

    results = aggregate_results([candidate], {candidate.id: "카페"}, votes, MEMBERS[:2])

    assert results.member_count == 2
    [entry] = results.agreeable
    assert (entry.votes.want, entry.votes.hard) == (1, 0)
    assert (entry.votes.voted, entry.votes.not_voted) == (1, 1)
    assert entry.hard_reasons == []


# --- 집계 결과 API. 후보와 의사 표시는 DB에 직접 넣는다. ---


@pytest.fixture
def host_id(db_session: Session, trip_id: str) -> UUID:
    db_session.expire_on_commit = False  # 커밋한 행을 다시 읽어 앱의 쓰기를 막지 않는다.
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


def _add_member(client: TestClient, db_session: Session, trip_id: str, nickname: str) -> UUID:
    _, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname=nickname, role=Role.MEMBER)
    )
    db_session.commit()
    return user_id


def _add_candidate(
    db_session: Session,
    trip_id: str,
    added_by: UUID,
    *,
    name: str,
    categories: Sequence[str] = ("FOOD",),
    created_at: datetime = T0,
    status: CandidateStatus = CandidateStatus.ACTIVE,
) -> Candidate:
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=f"place-{uuid4().hex[:8]}",
        name=name,
        lat=35.158,
        lng=129.16,
    )
    db_session.add(place)
    db_session.flush()
    confirmed = status == CandidateStatus.CONFIRMED
    candidate = Candidate(
        trip_id=UUID(trip_id),
        place_id=place.id,
        added_by=added_by,
        categories=list(categories),
        reason="추천 이유",
        status=status,
        confirmed_by=added_by if confirmed else None,
        confirmed_at=T0 + timedelta(days=1) if confirmed else None,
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
    memo: str | None = None,
) -> None:
    db_session.add(
        Vote(
            candidate_id=candidate.id,
            user_id=user_id,
            choice=choice,
            hard_reason=hard_reason,
            memo=memo,
            updated_at=T0,
        )
    )
    db_session.commit()


def _results(client: TestClient, trip_id: object, headers: dict[str, str]) -> httpx2.Response:
    return client.get(f"/v1/trips/{trip_id}/results", headers=headers)


def _ok(response: httpx2.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _group_names(body: dict[str, Any], group: str) -> list[str]:
    return [item["name"] for item in body[group]]


def _error(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


@pytest.fixture
def statements(db_engine: Engine) -> Iterator[list[str]]:
    """앱이 실행한 SQL 문."""
    executed: list[str] = []

    def record(*args: Any) -> None:
        executed.append(args[2])

    event.listen(db_engine, "before_cursor_execute", record)
    yield executed
    event.remove(db_engine, "before_cursor_execute", record)


def test_results_of_trip_without_candidates(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    body = _ok(_results(client, trip_id, auth_headers))

    assert body == {"member_count": 1, "agreeable": [], "needs_discussion": [], "low_interest": []}


def test_results_groups_active_and_confirmed_candidates_anonymously(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    friend = _add_member(client, db_session, trip_id, "민준")
    cafe = _add_candidate(
        db_session,
        trip_id,
        host_id,
        name="바모스커피",
        categories=("CAFE", "SHOP"),
        status=CandidateStatus.CONFIRMED,
    )
    sashimi = _add_candidate(db_session, trip_id, friend, name="바모스횟집")
    _add_candidate(db_session, trip_id, host_id, name="바모스서점", categories=("SHOP",))
    _vote(db_session, cafe, host_id, Choice.WANT)
    _vote(db_session, cafe, friend, Choice.NEUTRAL)
    _vote(db_session, sashimi, host_id, Choice.WANT)
    _vote(db_session, sashimi, friend, Choice.HARD, HardReason.DIET, "해산물 알레르기")

    response = _results(client, trip_id, auth_headers)

    body = _ok(response)
    assert body["member_count"] == 2
    assert body["agreeable"] == [
        {
            "candidate_id": str(cafe.id),
            "name": "바모스커피",
            "categories": ["CAFE", "SHOP"],
            "status": "CONFIRMED",
            "want": 1,
            "neutral": 1,
            "hard": 0,
            "voted": 2,
            "not_voted": 0,
            "hard_reasons": [],
        }
    ]
    [discussion] = body["needs_discussion"]
    assert (discussion["name"], discussion["status"]) == ("바모스횟집", "ACTIVE")
    assert (discussion["want"], discussion["hard"], discussion["not_voted"]) == (1, 1, 0)
    assert discussion["hard_reasons"] == [{"reason": "DIET", "count": 1}]
    [low] = body["low_interest"]
    assert (low["name"], low["voted"], low["not_voted"]) == ("바모스서점", 0, 2)
    # 누가 무엇을 골랐는지, 메모, 등록한 사람은 싣지 않는다(D16).
    for absent in ("해산물 알레르기", "민준", "서윤", str(host_id), str(friend), "추천 이유"):
        assert absent not in response.text


def test_results_count_only_current_members_of_this_trip(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    trip_payload: dict[str, str],
) -> None:
    left = _add_member(client, db_session, trip_id, "떠난 멤버")
    outsider = User(device_token_hash=uuid4().hex)
    db_session.add(outsider)
    db_session.commit()
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")
    _vote(db_session, candidate, host_id, Choice.WANT)
    _vote(db_session, candidate, left, Choice.HARD, HardReason.BUDGET)
    _vote(db_session, candidate, outsider.id, Choice.HARD, HardReason.SCHEDULE)
    db_session.execute(
        delete(TripMember).where(TripMember.trip_id == UUID(trip_id), TripMember.user_id == left)
    )
    db_session.commit()
    other_headers, _ = _register_device(client)
    other_trip = client.post("/v1/trips", json=trip_payload, headers=other_headers)
    assert other_trip.status_code == 201
    other_trip_id = other_trip.json()["trip"]["trip_id"]
    _add_candidate(db_session, other_trip_id, outsider.id, name="다른 여행방 후보")

    body = _ok(_results(client, trip_id, auth_headers))

    assert body["member_count"] == 1
    assert _group_names(body, "agreeable") == ["바모스커피"]
    [item] = body["agreeable"]
    assert (item["want"], item["hard"], item["voted"], item["not_voted"]) == (1, 0, 1, 0)
    assert item["hard_reasons"] == []
    assert body["needs_discussion"] == body["low_interest"] == []


def test_results_sort_each_group(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    friend = _add_member(client, db_session, trip_id, "민준")
    early = _add_candidate(db_session, trip_id, host_id, name="먼저 등록", created_at=T0)
    neutral = _add_candidate(
        db_session, trip_id, host_id, name="상관없어요 많음", created_at=T0 + timedelta(hours=1)
    )
    want = _add_candidate(
        db_session, trip_id, host_id, name="가고 싶어요 많음", created_at=T0 + timedelta(hours=2)
    )
    _vote(db_session, early, host_id, Choice.WANT)
    _vote(db_session, neutral, host_id, Choice.WANT)
    _vote(db_session, neutral, friend, Choice.NEUTRAL)
    _vote(db_session, want, host_id, Choice.WANT)
    _vote(db_session, want, friend, Choice.WANT)

    body = _ok(_results(client, trip_id, auth_headers))

    assert _group_names(body, "agreeable") == ["가고 싶어요 많음", "상관없어요 많음", "먼저 등록"]


def test_results_sort_needs_discussion_and_low_interest(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """조율 필요와 관심 낮음 묶음도 같은 순서이고, 어려워요 수는 순서를 바꾸지 않는다."""
    first = _add_member(client, db_session, trip_id, "민준")
    second = _add_member(client, db_session, trip_id, "지우")

    def add(name: str, hours: int, *votes: tuple[UUID, Choice]) -> None:
        candidate = _add_candidate(
            db_session, trip_id, host_id, name=name, created_at=T0 + timedelta(hours=hours)
        )
        for user_id, choice in votes:
            reason = HardReason.DIET if choice == Choice.HARD else None
            _vote(db_session, candidate, user_id, choice, reason)

    want, neutral, hard = Choice.WANT, Choice.NEUTRAL, Choice.HARD
    add("조율 가고 싶어요 많음", 3, (host_id, want), (first, want), (second, hard))
    add("조율 상관없어요 많음", 2, (host_id, want), (first, neutral), (second, hard))
    add("조율 먼저 등록, 어려워요 2", 0, (host_id, want), (first, hard), (second, hard))
    add("조율 나중 등록, 어려워요 1", 1, (host_id, want), (second, hard))
    add("조율 가장 나중 등록, 어려워요 2", 8, (host_id, want), (first, hard), (second, hard))
    add("관심 상관없어요 많음", 7, (host_id, neutral), (first, neutral))
    add("관심 상관없어요 1", 6, (host_id, neutral))
    add("관심 의사 없음 먼저", 4)
    add("관심 의사 없음 나중", 5)

    body = _ok(_results(client, trip_id, auth_headers))

    assert body["agreeable"] == []
    assert _group_names(body, "needs_discussion") == [
        "조율 가고 싶어요 많음",
        "조율 상관없어요 많음",
        "조율 먼저 등록, 어려워요 2",
        "조율 나중 등록, 어려워요 1",
        "조율 가장 나중 등록, 어려워요 2",
    ]
    assert _group_names(body, "low_interest") == [
        "관심 상관없어요 많음",
        "관심 상관없어요 1",
        "관심 의사 없음 먼저",
        "관심 의사 없음 나중",
    ]


def test_results_queries_do_not_grow_with_candidates(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    statements: list[str],
) -> None:
    friend = _add_member(client, db_session, trip_id, "민준")

    def add_voted_candidate(name: str) -> None:
        candidate = _add_candidate(db_session, trip_id, host_id, name=name)
        _vote(db_session, candidate, host_id, Choice.WANT)
        _vote(db_session, candidate, friend, Choice.HARD, HardReason.DIET)

    add_voted_candidate("후보 1")
    statements.clear()
    _ok(_results(client, trip_id, auth_headers))
    one = len(statements)

    add_voted_candidate("후보 2")
    add_voted_candidate("후보 3")
    statements.clear()
    body = _ok(_results(client, trip_id, auth_headers))

    assert len(body["needs_discussion"]) == 3
    assert len(statements) == one


def _allow_sqlite_writer_during_read(engine: Engine) -> None:
    """SQLite를 WAL 모드로 바꿔 앱이 읽는 동안 다른 연결이 커밋할 수 있게 한다."""
    if engine.dialect.name == "sqlite":
        assert engine.url.database is not None
        with sqlite3.connect(engine.url.database, autocommit=True) as connection:
            assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        connection.close()


def test_results_read_votes_once_during_a_concurrent_vote_change(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """의사는 한 번만 읽는다. 읽은 뒤 바뀐 의사가 인원과 사유 중 한쪽에만 섞이지 않는다."""
    _allow_sqlite_writer_during_read(db_engine)
    friend = _add_member(client, db_session, trip_id, "민준")
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스횟집")
    candidate_id = candidate.id
    _vote(db_session, candidate, host_id, Choice.WANT)
    _vote(db_session, candidate, friend, Choice.HARD, HardReason.DIET)
    vote_reads = 0

    def change_after_read(*args: Any) -> None:
        nonlocal vote_reads
        sql = args[2].lower()
        if sql.startswith("select") and ("from votes" in sql or "join votes" in sql):
            vote_reads += 1
            if vote_reads == 1:
                with db_engine.begin() as writer:
                    writer.execute(
                        update(Vote)
                        .where(Vote.candidate_id == candidate_id, Vote.user_id == friend)
                        .values(choice=Choice.WANT, hard_reason=None)
                    )

    event.listen(db_engine, "after_cursor_execute", change_after_read)
    try:
        response = _results(client, trip_id, auth_headers)
    finally:
        event.remove(db_engine, "after_cursor_execute", change_after_read)

    body = _ok(response)
    assert vote_reads == 1
    assert body["agreeable"] == body["low_interest"] == []
    [item] = body["needs_discussion"]
    assert (item["want"], item["hard"]) == (1, 1)
    assert item["hard_reasons"] == [{"reason": "DIET", "count": 1}]


def test_results_never_count_more_voters_than_members(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """멤버 목록을 읽은 뒤 들어와 의사를 남긴 멤버는 이번 결과의 인원에 넣지 않는다."""
    _allow_sqlite_writer_during_read(db_engine)
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")
    candidate_id = candidate.id
    member_reads = 0

    def join_after_member_read(*args: Any) -> None:
        nonlocal member_reads
        sql = args[2].lower()
        if not (sql.startswith("select") and "from trip_members left outer join votes" in sql):
            return
        member_reads += 1
        if member_reads == 1:
            newcomer = uuid4()
            with db_engine.begin() as writer:
                writer.execute(insert(User).values(id=newcomer, device_token_hash="새 기기"))
                writer.execute(
                    insert(TripMember).values(
                        trip_id=UUID(trip_id),
                        user_id=newcomer,
                        nickname="새 멤버",
                        role=Role.MEMBER,
                        joined_at=T0,
                    )
                )
                writer.execute(
                    insert(Vote).values(
                        candidate_id=candidate_id,
                        user_id=newcomer,
                        choice=Choice.HARD,
                        hard_reason=HardReason.BUDGET,
                        updated_at=T0,
                    )
                )

    event.listen(db_engine, "after_cursor_execute", join_after_member_read)
    try:
        response = _results(client, trip_id, auth_headers)
    finally:
        event.remove(db_engine, "after_cursor_execute", join_after_member_read)

    body = _ok(response)
    assert member_reads == 1
    assert body["member_count"] == 1
    [item] = body["low_interest"]
    assert (item["hard"], item["voted"], item["not_voted"]) == (0, 0, 1)
    assert item["hard_reasons"] == []


def test_results_read_members_and_votes_at_one_point_during_a_leave(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """어느 조회 뒤에 멤버가 빠져도 결과는 빠지기 전이나 빠진 뒤 한 시점의 집계다.

    멤버 수만 빠지기 전이고 의사는 빠진 뒤인 (2, 1, 1, 0)처럼 없는 미투표 인원이 생기면 안 된다.
    """
    _allow_sqlite_writer_during_read(db_engine)
    friend = _add_member(client, db_session, trip_id, "민준")
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스횟집")
    _vote(db_session, candidate, host_id, Choice.WANT)
    _vote(db_session, candidate, friend, Choice.HARD, HardReason.DIET)
    # (member_count, voted, not_voted, hard), 묶음, 사유
    before = ((2, 2, 0, 1), "needs_discussion", [{"reason": "DIET", "count": 1}])
    after: tuple[tuple[int, ...], str, list[dict[str, Any]]] = ((1, 1, 0, 0), "agreeable", [])

    def results_with_leave_after(position: int) -> tuple[dict[str, Any], bool]:
        """position번째 SELECT 뒤에 다른 연결이 일행의 멤버십을 지우고 커밋한다."""
        reads = 0
        left = False

        def leave(*args: Any) -> None:
            nonlocal reads, left
            if not args[2].lower().startswith("select"):
                return
            reads += 1
            if reads == position:
                with db_engine.begin() as writer:
                    writer.execute(
                        delete(TripMember).where(
                            TripMember.trip_id == UUID(trip_id), TripMember.user_id == friend
                        )
                    )
                left = True

        event.listen(db_engine, "after_cursor_execute", leave)
        try:
            response = _results(client, trip_id, auth_headers)
        finally:
            event.remove(db_engine, "after_cursor_execute", leave)
        return _ok(response), left

    leave_after = 0  # 몇 번째 SELECT 뒤에 일행이 빠지는지
    while True:
        leave_after += 1
        body, left = results_with_leave_after(leave_after)
        [(group, item)] = [
            (group, item)
            for group in ("agreeable", "needs_discussion", "low_interest")
            for item in body[group]
        ]
        counts = (body["member_count"], item["voted"], item["not_voted"], item["hard"])
        assert (counts, group, item["hard_reasons"]) in (before, after), leave_after
        if not left:
            break
        db_session.add(
            TripMember(trip_id=UUID(trip_id), user_id=friend, nickname="민준", role=Role.MEMBER)
        )
        db_session.commit()
    assert leave_after > 3  # 인증, 권한 확인, 후보와 집계 조회 뒤를 모두 지났다.


def test_results_error_precedence(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    """401 → 404(여행방 없음) → 403(비멤버) 순이다."""
    missing = uuid4()
    stranger, _ = _register_device(client)

    assert _error(client.get(f"/v1/trips/{missing}/results")) == (401, "UNAUTHORIZED")
    assert _error(_results(client, missing, auth_headers)) == (404, "NOT_FOUND")
    assert _error(_results(client, missing, stranger)) == (404, "NOT_FOUND")
    assert _error(_results(client, trip_id, stranger)) == (403, "NOT_A_MEMBER")
