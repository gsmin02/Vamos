"""집계 결과 API(api.md 6.15, 7.20)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vamos.adapters.place_search import Category
from vamos.api.candidates import HardReasonCount
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.repositories.models import CandidateStatus
from vamos.services import decision_service
from vamos.services.decision_service import ResultEntry

router = APIRouter(prefix="/v1", tags=["results"])


class ResultItem(BaseModel):
    """개인의 의사, 작성자, 메모는 싣지 않는다(D16)."""

    candidate_id: UUID
    name: str
    categories: list[Category]
    status: CandidateStatus
    want: int
    neutral: int
    hard: int
    voted: int
    not_voted: int
    hard_reasons: list[HardReasonCount]


class Results(BaseModel):
    member_count: int
    agreeable: list[ResultItem]
    needs_discussion: list[ResultItem]
    low_interest: list[ResultItem]


def _result_item(entry: ResultEntry) -> ResultItem:
    candidate, votes = entry.candidate, entry.votes
    return ResultItem(
        candidate_id=candidate.id,
        name=entry.name,
        categories=candidate.categories,
        status=candidate.status,
        want=votes.want,
        neutral=votes.neutral,
        hard=votes.hard,
        voted=votes.voted,
        not_voted=votes.not_voted,
        hard_reasons=[
            HardReasonCount(reason=reason, count=count) for reason, count in entry.hard_reasons
        ],
    )


@router.get("/trips/{trip_id}/results")
def get_results(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> Results:
    """묶음 규칙과 정렬은 api.md 9장을 따른다."""
    results = decision_service.get_results(db, trip_id, user_id)
    return Results(
        member_count=results.member_count,
        agreeable=[_result_item(entry) for entry in results.agreeable],
        needs_discussion=[_result_item(entry) for entry in results.needs_discussion],
        low_interest=[_result_item(entry) for entry in results.low_interest],
    )
