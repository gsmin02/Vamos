"""방장 확정과 범주별 확정 목록 API(api.md 6.16, 7.21, 7.22)."""

from datetime import datetime
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vamos.adapters.place_search import Category
from vamos.api.candidates import CandidateSummary, candidate_summary
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.repositories.models import SourceType
from vamos.services import decision_service
from vamos.services.decision_service import DecidedEntry

router = APIRouter(prefix="/v1", tags=["decisions"])


class DecidedSource(BaseModel):
    source_type: SourceType
    source_url: str | None


class DecidedCandidate(BaseModel):
    candidate_id: UUID
    name: str
    categories: list[Category]
    address: str | None
    road_address: str | None
    place_url: str | None
    sources: list[DecidedSource]
    confirmed_at: datetime


class CategoryDecisions(BaseModel):
    category: Category
    candidates: list[DecidedCandidate]


class DecisionGroup(BaseModel):
    """api.md 6.16."""

    groups: list[CategoryDecisions]


def _decided_candidate(entry: DecidedEntry) -> DecidedCandidate:
    candidate, place = entry.candidate, entry.place
    return DecidedCandidate(
        candidate_id=candidate.id,
        name=place.name,
        categories=candidate.categories,
        address=place.address,
        road_address=place.road_address,
        place_url=place.place_url,
        sources=[
            DecidedSource(source_type=share.source_type, source_url=share.source_url)
            for share in entry.sources
        ],
        confirmed_at=cast(datetime, candidate.confirmed_at),  # 확정 후보만 목록에 들어온다.
    )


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


@router.get("/trips/{trip_id}/decisions")
def get_decisions(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> DecisionGroup:
    """후보는 첫 범주 묶음에만 나온다(D17). 묶음은 Category 순, 묶음 안은 확정한 순이다."""
    groups = decision_service.get_decisions(db, trip_id, user_id)
    return DecisionGroup(
        groups=[
            CategoryDecisions(
                category=category,
                candidates=[_decided_candidate(entry) for entry in entries],
            )
            for category, entries in groups
        ]
    )
