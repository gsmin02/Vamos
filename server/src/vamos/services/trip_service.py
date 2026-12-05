"""여행방 생성과 초대 발급."""

import hashlib
import secrets
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.core.regions import REGIONS
from vamos.repositories import trip_repo
from vamos.repositories.models import Role, Trip, TripMember, utc_now


def create_trip(
    db: Session,
    user_id: UUID,
    *,
    name: str,
    region_code: str | None,
    region_name: str,
    start_date: date | None,
    end_date: date | None,
    nickname: str,
) -> tuple[Trip, TripMember, str]:
    if region_code is not None and region_code not in REGIONS:
        raise APIError(ErrorCode.INVALID_INPUT, field="region_code")
    if start_date is not None and end_date is not None and end_date < start_date:
        raise APIError(ErrorCode.INVALID_INPUT, field="end_date")

    token = secrets.token_urlsafe(32)
    now = utc_now()
    trip = Trip(
        name=name,
        region_code=region_code,
        region_name=region_name,
        start_date=start_date,
        end_date=end_date,
        host_user_id=user_id,
        invite_token_hash=hashlib.sha256(token.encode()).hexdigest(),
        invite_expires_at=now + timedelta(days=30),
        created_at=now,
    )
    host = TripMember(user_id=user_id, nickname=nickname, role=Role.HOST, joined_at=now)
    trip_repo.add_trip_with_host(db, trip, host)
    db.commit()
    return trip, host, token
