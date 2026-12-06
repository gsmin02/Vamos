"""공유 항목 API."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, BeforeValidator, StringConstraints
from sqlalchemy.orm import Session

from vamos.core.auth import CurrentUserId
from vamos.repositories import share_repo
from vamos.repositories.db import get_session
from vamos.repositories.models import FailReason, SharedItem, ShareStatus, SourceType
from vamos.services import share_service

router = APIRouter(prefix="/v1", tags=["shares"])


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


ShareText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^[^\x00]*$")
]


class ShareCreate(BaseModel):
    client_request_id: Annotated[UUID, BeforeValidator(_strip)]
    url: str | None = None
    text: ShareText | None = None


class UserRef(BaseModel):
    user_id: UUID
    nickname: str


class Clue(BaseModel):
    name: str
    branch: str | None
    region: str | None


class Share(BaseModel):
    share_id: UUID
    trip_id: UUID
    status: ShareStatus
    source_type: SourceType
    source_url: str | None
    shared_text: str | None
    meta_title: str | None
    clues: list[Clue]
    fail_reason: FailReason | None
    candidate_id: UUID | None
    shared_by: UserRef
    created_at: datetime
    updated_at: datetime


class SavedShare(Share):
    duplicate: bool


def share_fields(share: SharedItem, nickname: str) -> Share:
    return Share(
        share_id=share.id,
        trip_id=share.trip_id,
        status=share.status,
        source_type=share.source_type,
        source_url=share.source_url,
        shared_text=share.shared_text,
        meta_title=share.meta_title,
        clues=[Clue.model_validate(clue) for clue in share.clues or []],
        fail_reason=share.fail_reason,
        candidate_id=share.candidate_id,
        shared_by=UserRef(user_id=share.shared_by, nickname=nickname),
        created_at=share.created_at,
        updated_at=share.updated_at,
    )


@router.post("/trips/{trip_id}/shares", status_code=status.HTTP_201_CREATED)
def create_share(
    trip_id: UUID,
    request: ShareCreate,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
) -> SavedShare:
    share = share_service.create_share(
        db,
        trip_id,
        user_id,
        client_request_id=request.client_request_id,
        url=request.url,
        text=request.text,
    )
    nickname = share_repo.get_sharer_nickname(db, share)
    return SavedShare(**share_fields(share, nickname).model_dump(), duplicate=False)
