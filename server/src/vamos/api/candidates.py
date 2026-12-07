"""후보 API. 응답 객체와 조립 함수는 S-09~S-11도 쓴다."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, BeforeValidator, ConfigDict
from sqlalchemy.orm import Session

from vamos.adapters.place_search import Category
from vamos.api.shares import Reason, UserRef
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.repositories.models import CandidateStatus, Choice, HardReason, SourceType, Vote
from vamos.services import candidate_service
from vamos.services.candidate_service import CandidateSort, CandidateView

router = APIRouter(prefix="/v1", tags=["candidates"])


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


class Place(BaseModel):
    """api.md 6.11."""

    model_config = ConfigDict(from_attributes=True)

    provider: Literal["KAKAO"]
    provider_place_id: str
    name: str
    address: str | None
    road_address: str | None
    lat: float
    lng: float
    category_group_code: str | None
    place_url: str | None


class VoteCounts(BaseModel):
    """api.md 6.12."""

    model_config = ConfigDict(from_attributes=True)

    want: int
    neutral: int
    hard: int
    voted: int
    not_voted: int


class MyVote(BaseModel):
    """api.md 6.12. 요청한 사용자 본인의 의사다(D16)."""

    model_config = ConfigDict(from_attributes=True)

    choice: Choice
    hard_reason: HardReason | None
    memo: str | None
    updated_at: datetime


class CandidateSummary(BaseModel):
    """api.md 6.13."""

    candidate_id: UUID
    trip_id: UUID
    status: CandidateStatus
    place: Place
    categories: list[Category]
    reason: str | None
    added_by: UserRef
    source_count: int
    votes: VoteCounts
    my_vote: MyVote | None
    confirmed_at: datetime | None
    created_at: datetime


class Source(BaseModel):
    share_id: UUID
    source_type: SourceType
    source_url: str | None
    meta_title: str | None
    shared_by: UserRef
    created_at: datetime


class HardReasonCount(BaseModel):
    reason: HardReason
    count: int


class HardMemo(BaseModel):
    """작성자를 싣지 않는다(D16)."""

    reason: HardReason
    memo: str


class CandidateDetail(CandidateSummary):
    """api.md 6.14."""

    sources: list[Source]
    hard_reasons: list[HardReasonCount]
    hard_memos: list[HardMemo]


class CandidateList(BaseModel):
    candidates: list[CandidateSummary]


class CandidateUpdate(BaseModel):
    # 값 검사는 INVALID_CATEGORY로 알리도록 서비스가 한다(api.md 7.18).
    categories: list[Any] | None = None
    reason: Reason | None = None


def vote_counts(counts: candidate_service.VoteCounts) -> VoteCounts:
    return VoteCounts.model_validate(counts)


def my_vote(vote: Vote | None) -> MyVote | None:
    return None if vote is None else MyVote.model_validate(vote)


def candidate_summary(view: CandidateView) -> CandidateSummary:
    """서비스의 후보 요약(CandidateView)을 응답 객체로 바꾼다."""
    candidate = view.candidate
    return CandidateSummary(
        candidate_id=candidate.id,
        trip_id=candidate.trip_id,
        status=candidate.status,
        place=Place.model_validate(view.place),
        categories=candidate.categories,
        reason=candidate.reason,
        added_by=UserRef(user_id=candidate.added_by, nickname=view.added_by_nickname),
        source_count=view.source_count,
        votes=vote_counts(view.votes),
        my_vote=my_vote(view.my_vote),
        confirmed_at=candidate.confirmed_at,
        created_at=candidate.created_at,
    )


@router.get("/trips/{trip_id}/candidates")
def list_candidates(
    trip_id: UUID,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
    category: Annotated[str | None, Query(), BeforeValidator(_strip)] = None,
    sort: Annotated[CandidateSort, Query(), BeforeValidator(_strip)] = "votes",
) -> CandidateList:
    """범주 필터와 정렬(api.md 7.16, 9장). 허용값 밖의 sort는 422 INVALID_INPUT이다."""
    views = candidate_service.list_candidates(db, trip_id, user_id, category=category, sort=sort)
    return CandidateList(candidates=[candidate_summary(view) for view in views])


@router.get("/candidates/{candidate_id}")
def get_candidate(
    candidate_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> CandidateDetail:
    detail = candidate_service.get_candidate_detail(db, candidate_id, user_id)
    return CandidateDetail(
        **candidate_summary(detail.summary).model_dump(),
        sources=[
            Source(
                share_id=share.id,
                source_type=share.source_type,
                source_url=share.source_url,
                meta_title=share.meta_title,
                shared_by=UserRef(user_id=share.shared_by, nickname=nickname),
                created_at=share.created_at,
            )
            for share, nickname in detail.sources
        ],
        hard_reasons=[
            HardReasonCount(reason=reason, count=count)
            for reason, count in detail.summary.hard_reasons
        ],
        hard_memos=[HardMemo(reason=reason, memo=memo) for reason, memo in detail.hard_memos],
    )


@router.patch("/candidates/{candidate_id}")
def update_candidate(
    candidate_id: UUID,
    request: CandidateUpdate,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
) -> CandidateSummary:
    """보낸 필드만 고친다. 공백만 있는 reason은 null처럼 지운다(api.md 7.18)."""
    return candidate_service.update_candidate(
        db,
        candidate_id,
        user_id,
        fields=request.model_fields_set,
        categories=request.categories,
        reason=request.reason or None,
        build_response=candidate_summary,
    )
