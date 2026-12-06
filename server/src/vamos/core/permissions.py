"""여행방 권한 확인."""

from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.repositories.models import Role, Trip, TripMember


def require_trip_member(db: Session, trip_id: UUID, user_id: UUID) -> TripMember:
    member = db.get(TripMember, (trip_id, user_id))
    if member is not None:
        return member
    if db.get(Trip, trip_id) is None:
        raise APIError(ErrorCode.NOT_FOUND)
    raise APIError(ErrorCode.NOT_A_MEMBER)


def require_trip_host(db: Session, trip_id: UUID, user_id: UUID) -> TripMember:
    member = require_trip_member(db, trip_id, user_id)
    if member.role != Role.HOST:
        raise APIError(ErrorCode.HOST_ONLY)
    return member
