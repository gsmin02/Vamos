"""후보 의사 표시 API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, BeforeValidator
from sqlalchemy.orm import Session

from vamos.api.candidates import VoteCounts, vote_counts
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.repositories.models import Choice, HardReason, Vote
from vamos.services import candidate_service, vote_service

router = APIRouter(prefix="/v1", tags=["votes"])


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


class VoteInput(BaseModel):
    """앞뒤 공백을 지운 뒤 허용값인지 본다(api.md 1장). 메모는 vote_service가 다듬는다."""

    choice: Annotated[Choice, BeforeValidator(_strip)]
    hard_reason: Annotated[HardReason | None, BeforeValidator(_strip)] = None
    memo: str | None = None


class VoteResult(BaseModel):
    candidate_id: UUID
    choice: Choice
    hard_reason: HardReason | None
    memo: str | None
    votes: VoteCounts


def _vote_result(vote: Vote, counts: candidate_service.VoteCounts) -> VoteResult:
    return VoteResult(
        candidate_id=vote.candidate_id,
        choice=vote.choice,
        hard_reason=vote.hard_reason,
        memo=vote.memo,
        votes=vote_counts(counts),
    )


@router.put("/candidates/{candidate_id}/vote")
def put_vote(
    candidate_id: UUID,
    request: VoteInput,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
) -> VoteResult:
    return vote_service.save_vote(
        db,
        candidate_id,
        user_id,
        choice=request.choice,
        hard_reason=request.hard_reason,
        memo=request.memo,
        build_response=_vote_result,
    )
