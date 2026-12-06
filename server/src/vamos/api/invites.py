"""초대 링크 재발급과 닉네임 참여 API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vamos.api.trips import Invite, Nickname, TripDetail, _trip_detail
from vamos.core.auth import CurrentUserId
from vamos.core.permissions import require_trip_host
from vamos.repositories import trip_repo
from vamos.repositories.db import get_session
from vamos.services import invite_service

router = APIRouter(prefix="/v1", tags=["invites"])


class JoinRequest(BaseModel):
    nickname: Nickname


@router.post("/trips/{trip_id}/invite")
def reissue_invite(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> Invite:
    require_trip_host(db, trip_id, user_id)
    token, expires_at = invite_service.reissue_invite(db, trip_id)
    return Invite(token=token, url=invite_service.invite_url(token), expires_at=expires_at)


@router.post("/invites/{invite_token}/join", status_code=status.HTTP_201_CREATED)
def join_trip(
    invite_token: str,
    request: JoinRequest,
    response: Response,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
) -> TripDetail:
    trip_id, member, joined = invite_service.join_trip(db, invite_token, user_id, request.nickname)
    if not joined:
        response.status_code = status.HTTP_200_OK
    trip, candidates, confirmed, unresolved = trip_repo.get_trip_with_counts(db, trip_id)
    members = trip_repo.list_trip_members(db, trip_id)
    return _trip_detail(trip, member.role, members, candidates, confirmed, unresolved)
