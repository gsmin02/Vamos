"""여행방 API."""

import re
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints
from sqlalchemy.orm import Session

from vamos.api import regions
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.repositories.models import Role
from vamos.services import invite_service, trip_service
from vamos.services.invite_service import IssuedInvite
from vamos.services.trip_service import TripInfo

router = APIRouter(prefix="/v1")
router.include_router(regions.router)


def _require_date_string(value: object) -> object:
    if not isinstance(value, str):
        raise ValueError("Expected a YYYY-MM-DD date")
    value = value.strip()
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        raise ValueError("Expected a YYYY-MM-DD date")
    return value


DateString = Annotated[date, BeforeValidator(_require_date_string)]
# 앞뒤 공백을 지운 뒤, 안쪽의 제어 문자(NUL·개행·탭 등 U+0000~U+001F와 DEL)는 받지 않는다.
_NO_CONTROL_CHARS = r"^[^\x00-\x1f\x7f]+$"
TripName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=30, pattern=_NO_CONTROL_CHARS
    ),
]
Nickname = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=2, max_length=12, pattern=_NO_CONTROL_CHARS
    ),
]


class TripCreate(BaseModel):
    name: TripName
    region_code: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    region_name: TripName
    start_date: DateString | None = None
    end_date: DateString | None = None
    nickname: Nickname


class Member(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    nickname: str
    role: Role
    joined_at: datetime


class TripFields(BaseModel):
    trip_id: UUID = Field(validation_alias="id")
    name: str
    region_name: str
    start_date: date | None
    end_date: date | None
    created_at: datetime


class TripDetail(TripFields):
    region_code: str | None
    my_role: Role
    members: list[Member]
    candidate_count: int
    confirmed_count: int
    unresolved_count: int


class Invite(BaseModel):
    token: str
    url: str
    expires_at: datetime


class TripCreated(BaseModel):
    trip: TripDetail
    invite: Invite


class TripSummary(TripFields):
    my_role: Role
    member_count: int
    candidate_count: int
    unresolved_count: int


class TripList(BaseModel):
    trips: list[TripSummary]


def trip_detail(trip: TripInfo) -> TripDetail:
    """여행방 상세 응답(api.md Trip). 여행방 생성·조회와 초대 참여가 함께 쓴다."""
    return TripDetail(
        id=trip.trip_id,
        name=trip.name,
        region_name=trip.region_name,
        start_date=trip.start_date,
        end_date=trip.end_date,
        created_at=trip.created_at,
        region_code=trip.region_code,
        my_role=trip.my_role,
        members=[Member.model_validate(member) for member in trip.members],
        candidate_count=trip.candidate_count,
        confirmed_count=trip.confirmed_count,
        unresolved_count=trip.unresolved_count,
    )


def invite_body(invite: IssuedInvite) -> Invite:
    """초대 응답(api.md Invite). 여행방 생성과 초대 재발급이 함께 쓴다."""
    return Invite(
        token=invite.token,
        url=invite_service.invite_url(invite.token),
        expires_at=invite.expires_at,
    )


@router.post("/trips", tags=["trips"], status_code=status.HTTP_201_CREATED)
def create_trip(
    request: TripCreate, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> TripCreated:
    trip, invite = trip_service.create_trip(
        db,
        user_id,
        name=request.name,
        region_code=request.region_code,
        region_name=request.region_name,
        start_date=request.start_date,
        end_date=request.end_date,
        nickname=request.nickname,
    )
    return TripCreated(trip=trip_detail(trip), invite=invite_body(invite))


@router.get("/trips", tags=["trips"])
def list_trips(user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]) -> TripList:
    return TripList(
        trips=[
            TripSummary(
                id=trip.id,
                name=trip.name,
                region_name=trip.region_name,
                start_date=trip.start_date,
                end_date=trip.end_date,
                created_at=trip.created_at,
                my_role=role,
                member_count=members,
                candidate_count=candidates,
                unresolved_count=unresolved,
            )
            for trip, role, members, candidates, unresolved in trip_service.list_trips(db, user_id)
        ]
    )


@router.get("/trips/{trip_id}", tags=["trips"])
def get_trip(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> TripDetail:
    return trip_detail(trip_service.get_trip(db, trip_id, user_id))
