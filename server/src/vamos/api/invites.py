"""초대 링크 재발급과 닉네임 참여 API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vamos.api import invite_page
from vamos.api.trips import Invite, Nickname, TripDetail, invite_body, trip_detail
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.services import invite_service, trip_service

_api_router = APIRouter(prefix="/v1", tags=["invites"])


class JoinRequest(BaseModel):
    nickname: Nickname


@_api_router.post("/trips/{trip_id}/invite")
def reissue_invite(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> Invite:
    return invite_body(invite_service.reissue_invite(db, trip_id, user_id))


@_api_router.post("/invites/{invite_token}/join", status_code=status.HTTP_201_CREATED)
def join_trip(
    invite_token: str,
    request: JoinRequest,
    response: Response,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
) -> TripDetail:
    trip_id, role, joined = invite_service.join_trip(db, invite_token, user_id, request.nickname)
    if not joined:
        response.status_code = status.HTTP_200_OK
    return trip_detail(trip_service.load_trip(db, trip_id, role))


router = APIRouter()
router.include_router(_api_router)
router.include_router(invite_page.router)
