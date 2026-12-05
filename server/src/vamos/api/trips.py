"""여행방 API."""

import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints
from sqlalchemy.orm import Session

from vamos.api import regions
from vamos.core.auth import CurrentUserId
from vamos.core.config import Settings
from vamos.core.permissions import require_trip_member
from vamos.repositories import trip_repo
from vamos.repositories.db import get_session
from vamos.repositories.models import Role, Trip, TripMember
from vamos.services import trip_service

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
TripName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30, pattern=r"^[^\x00]+$"),
]
Nickname = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=12, pattern=r"^[^\x00]+$"),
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
    model_config = ConfigDict(from_attributes=True)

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


def _trip_detail(
    trip: Trip,
    role: Role,
    members: Sequence[TripMember],
    candidate_count: int,
    confirmed_count: int,
    unresolved_count: int,
) -> TripDetail:
    return TripDetail(
        id=trip.id,
        name=trip.name,
        region_name=trip.region_name,
        start_date=trip.start_date,
        end_date=trip.end_date,
        created_at=trip.created_at,
        region_code=trip.region_code,
        my_role=role,
        members=[Member.model_validate(member) for member in members],
        candidate_count=candidate_count,
        confirmed_count=confirmed_count,
        unresolved_count=unresolved_count,
    )


@router.post("/trips", tags=["trips"], status_code=status.HTTP_201_CREATED)
def create_trip(
    request: TripCreate, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> TripCreated:
    trip, host, token = trip_service.create_trip(
        db,
        user_id,
        name=request.name,
        region_code=request.region_code,
        region_name=request.region_name,
        start_date=request.start_date,
        end_date=request.end_date,
        nickname=request.nickname,
    )
    base_url = Settings().public_base_url.rstrip("/")
    return TripCreated(
        trip=_trip_detail(trip, host.role, [host], 0, 0, 0),
        invite=Invite(token=token, url=f"{base_url}/i/{token}", expires_at=trip.invite_expires_at),
    )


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
            for trip, role, members, candidates, unresolved in trip_repo.list_trips(db, user_id)
        ]
    )


@router.get("/trips/{trip_id}", tags=["trips"])
def get_trip(
    trip_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> TripDetail:
    member = require_trip_member(db, trip_id, user_id)
    trip, candidates, confirmed, unresolved = trip_repo.get_trip_with_counts(db, trip_id)
    members = trip_repo.list_trip_members(db, trip_id)
    return _trip_detail(trip, member.role, members, candidates, confirmed, unresolved)
