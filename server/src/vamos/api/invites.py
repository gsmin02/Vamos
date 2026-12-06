"""초대 링크 재발급과 닉네임 참여 API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from vamos.api.trips import Invite
from vamos.core.auth import CurrentUserId
from vamos.core.permissions import require_trip_member
from vamos.repositories.db import get_session
from vamos.services import invite_service

router = APIRouter(prefix="/v1", tags=["invites"])


@router.post("/trips/{trip_id}/invite")
def reissue_invite(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> Invite:
    require_trip_member(db, trip_id, user_id)
    token, expires_at = invite_service.reissue_invite(db, trip_id)
    return Invite(token=token, url=invite_service.invite_url(token), expires_at=expires_at)
