"""공유 항목 API."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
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


class ShareList(BaseModel):
    shares: list[Share]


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
    response: Response,
) -> SavedShare:
    """새 항목이면 201, 재전송이나 같은 링크의 기존 항목이면 200이다(api.md 7.10)."""
    result = share_service.create_share(
        db,
        trip_id,
        user_id,
        client_request_id=request.client_request_id,
        url=request.url,
        text=request.text,
    )
    if not result.created:
        response.status_code = status.HTTP_200_OK
    nickname = share_repo.get_sharer_nickname(db, result.share)
    share = share_fields(result.share, nickname)
    return SavedShare(**share.model_dump(), duplicate=result.duplicate)


@router.get("/trips/{trip_id}/shares")
def list_shares(
    trip_id: UUID,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
    statuses: Annotated[list[ShareStatus] | None, Query(alias="status")] = None,
) -> ShareList:
    """status는 여러 번 줄 수 있다. 없으면 DISCARDED를 뺀 전체다(api.md 7.11)."""
    shares = share_service.list_shares(db, trip_id, user_id, statuses)
    return ShareList(shares=[share_fields(share, nickname) for share, nickname in shares])


@router.post("/shares/{share_id}/discard")
def discard_share(
    share_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> Share:
    share = share_service.discard_share(db, share_id, user_id)
    return share_fields(share, share_repo.get_sharer_nickname(db, share))
