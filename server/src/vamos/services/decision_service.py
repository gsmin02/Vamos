"""의사 집계 결과(api.md 6.15, 7.20, 9장, 설계서 10.3)와 방장 확정(api.md 6.16, 7.21, 7.22, 8.2).

집계 함수는 DB 없이 쓸 수 있다. 개인의 의사, 작성자, 메모는 결과에 싣지 않는다(D16).
"""

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.adapters.place_search import Category
from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_host, require_trip_member
from vamos.repositories import candidate_repo
from vamos.repositories.db import retry_sqlite_busy
from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    HardReason,
    Place,
    SharedItem,
    Vote,
    utc_now,
)
from vamos.services.candidate_service import (
    CandidateView,
    VoteCounts,
    count_hard_reasons,
    count_votes,
    summarize_candidates,
)

ResultGroup = Literal["agreeable", "needs_discussion", "low_interest"]


@dataclass(frozen=True)
class ResultEntry:
    """집계 결과의 후보 하나(ResultItem, api.md 6.15)에 필요한 값."""

    candidate: Candidate
    name: str  # 장소 이름
    votes: VoteCounts
    hard_reasons: list[tuple[HardReason, int]]


@dataclass(frozen=True)
class TripResults:
    """묶음별 후보. 묶음 안은 api.md 9장의 순서다."""

    member_count: int
    agreeable: list[ResultEntry]
    needs_discussion: list[ResultEntry]
    low_interest: list[ResultEntry]


def classify(votes: VoteCounts) -> ResultGroup:
    """어려워요가 있으면 조율 필요, 없고 가고 싶어요가 있으면 합의 가능, 둘 다 없으면 관심 낮음."""
    if votes.hard > 0:
        return "needs_discussion"
    if votes.want > 0:
        return "agreeable"
    return "low_interest"


def _sort_key(entry: ResultEntry) -> tuple[int, int, datetime, UUID]:
    """가고 싶어요 많은 순 → 상관없어요 많은 순 → 먼저 등록한 순 → 후보 ID 순."""
    candidate = entry.candidate
    return -entry.votes.want, -entry.votes.neutral, candidate.created_at, candidate.id


def aggregate_results(
    candidates: Iterable[Candidate],
    names: Mapping[UUID, str],
    votes: Iterable[Vote],
    member_ids: Collection[UUID],
) -> TripResults:
    """후보마다 의사를 세어 묶음으로 나누고 묶음 안을 정렬한다.

    names는 후보 ID별 장소 이름, member_ids는 지금 여행방 멤버다. member_ids에 없는 사용자의
    의사는 세지 않으므로 voted는 member_count를 넘지 않는다. 한 후보의 인원과 사유는 같은
    votes에서 센다.
    """
    members = frozenset(member_ids)
    by_candidate: defaultdict[UUID, list[Vote]] = defaultdict(list)
    for vote in votes:
        if vote.user_id in members:
            by_candidate[vote.candidate_id].append(vote)
    groups: dict[ResultGroup, list[ResultEntry]] = {
        "agreeable": [],
        "needs_discussion": [],
        "low_interest": [],
    }
    for candidate in candidates:
        candidate_votes: Sequence[Vote] = by_candidate[candidate.id]
        entry = ResultEntry(
            candidate=candidate,
            name=names[candidate.id],
            votes=count_votes(candidate_votes, len(members)),
            hard_reasons=count_hard_reasons(candidate_votes),
        )
        groups[classify(entry.votes)].append(entry)
    return TripResults(
        member_count=len(members),
        agreeable=sorted(groups["agreeable"], key=_sort_key),
        needs_discussion=sorted(groups["needs_discussion"], key=_sort_key),
        low_interest=sorted(groups["low_interest"], key=_sort_key),
    )


def get_results(db: Session, trip_id: UUID, user_id: UUID) -> TripResults:
    """집계 결과(api.md 7.20). ACTIVE와 CONFIRMED 후보를 모두 묶는다.

    여행방이 없으면 404, 멤버가 아니면 403이다. 후보 수와 관계없이 쿼리 수가 같다. 멤버와 그
    멤버의 의사는 한 SQL 문으로 한 번만 읽는다. 그래서 그 사이 멤버가 들어오거나 빠져도
    member_count와 의사가 한 시점의 것이고, 한 후보의 인원과 사유도 같은 읽기에서 나온다.
    """
    require_trip_member(db, trip_id, user_id)
    candidates = candidate_repo.list_trip_candidates(db, trip_id)
    ids = [candidate.id for candidate in candidates]
    rows = candidate_repo.list_members_with_votes(db, trip_id, ids)
    member_ids = {member_id for member_id, _ in rows}
    votes = [vote for _, vote in rows if vote is not None]
    if not candidates:
        return aggregate_results([], {}, [], member_ids)
    places = candidate_repo.get_places(db, {candidate.place_id for candidate in candidates})
    names = {candidate.id: places[candidate.place_id].name for candidate in candidates}
    return aggregate_results(candidates, names, votes, member_ids)


def set_confirmed[Result](
    db: Session,
    candidate_id: UUID,
    user_id: UUID,
    *,
    confirmed: bool,
    build_response: Callable[[CandidateView], Result],
) -> Result:
    """방장 확정(confirmed=True)과 확정 취소(False)(api.md 7.21, 8.2).

    후보 행을 잠근 뒤 권한을 다시 본다. 후보가 없으면 404, 멤버가 아니면 403 NOT_A_MEMBER,
    일행이면 403 HOST_ONLY이고 후보를 바꾸지 않는다(TC-16, NFR-005). 이미 그
    상태면 바꾸지 않고 200이다. 다시 확정해도 처음 확정한 시각과 사람이 남는다. 의사 묶음과
    관계없이 확정한다. 저장한 값에서 응답을 조립한 뒤 커밋한다.
    """

    def save() -> Result:
        candidate = candidate_repo.get_candidate_for_update(db, candidate_id)
        if candidate is None:
            raise APIError(ErrorCode.NOT_FOUND)
        require_trip_host(db, candidate.trip_id, user_id)
        if confirmed and candidate.status != CandidateStatus.CONFIRMED:
            candidate.status = CandidateStatus.CONFIRMED
            candidate.confirmed_at = utc_now()
            candidate.confirmed_by = user_id
        elif not confirmed and candidate.status != CandidateStatus.ACTIVE:
            candidate.status = CandidateStatus.ACTIVE
            candidate.confirmed_at = None
            candidate.confirmed_by = None
        db.flush()
        [summary] = summarize_candidates(db, candidate.trip_id, user_id, [candidate])
        response = build_response(summary)
        db.commit()
        return response

    return retry_sqlite_busy(db, save)


@dataclass(frozen=True)
class DecidedEntry:
    """확정 목록의 후보 하나(DecidedCandidate, api.md 6.16)에 필요한 값."""

    candidate: Candidate
    place: Place
    sources: list[SharedItem]  # 이 후보로 확정된 공유 항목, 등록순


def get_decisions(
    db: Session, trip_id: UUID, user_id: UUID
) -> list[tuple[Category, list[DecidedEntry]]]:
    """범주별 확정 목록(api.md 7.22). (범주, 후보들) 묶음을 Category 순으로 돌려준다.

    후보는 첫 범주(categories[0]) 묶음에만 넣는다(D17). 후보가 없는 묶음은 빠진다. 묶음 안은
    확정한 순이다. 여행방이 없으면 404, 멤버가 아니면 403이다. 확정 후보 수와 관계없이 쿼리 수가
    같다.
    """
    require_trip_member(db, trip_id, user_id)
    candidates = candidate_repo.list_confirmed_candidates(db, trip_id)
    if not candidates:
        return []
    places = candidate_repo.get_places(db, {candidate.place_id for candidate in candidates})
    sources: defaultdict[UUID | None, list[SharedItem]] = defaultdict(list)
    for share in candidate_repo.list_confirmed_shares(db, [c.id for c in candidates]):
        sources[share.candidate_id].append(share)
    groups: defaultdict[str, list[DecidedEntry]] = defaultdict(list)
    for candidate in candidates:
        entry = DecidedEntry(candidate, places[candidate.place_id], sources[candidate.id])
        groups[candidate.categories[0]].append(entry)
    return [(category, groups[category]) for category in get_args(Category) if category in groups]
