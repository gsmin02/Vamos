"""방장 확정 API(api.md 7.21)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from vamos.api.candidates import CandidateSummary, candidate_summary
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.services import decision_service

router = APIRouter(prefix="/v1", tags=["decisions"])


@router.post("/candidates/{candidate_id}/confirm")
def confirm_candidate(
    candidate_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> CandidateSummary:
    """후보를 CONFIRMED로 바꾼다. 이미 확정된 후보는 그대로 200이다."""
    return decision_service.set_confirmed(
        db, candidate_id, user_id, confirmed=True, build_response=candidate_summary
    )


@router.delete("/candidates/{candidate_id}/confirm")
def unconfirm_candidate(
    candidate_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> CandidateSummary:
    """후보를 ACTIVE로 되돌린다. 확정 전 후보는 그대로 200이다."""
    return decision_service.set_confirmed(
        db, candidate_id, user_id, confirmed=False, build_response=candidate_summary
    )
