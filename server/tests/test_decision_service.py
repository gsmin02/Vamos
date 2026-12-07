"""집계 결과(S-10) 테스트. 집계 함수는 DB 없이 검증한다."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from vamos.repositories.models import Candidate, CandidateStatus, Choice, HardReason, Vote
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
