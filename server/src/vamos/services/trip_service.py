"""여행방 생성·조회와 첫 초대 발급."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.core.regions import REGIONS
from vamos.repositories import trip_repo
from vamos.repositories.models import Role, Trip, TripMember, utc_now
from vamos.services import invite_service
from vamos.services.invite_service import IssuedInvite


@dataclass(frozen=True)
class MemberInfo:
    user_id: UUID
    nickname: str
    role: Role
    joined_at: datetime


@dataclass(frozen=True)
class TripInfo:
    """여행방 상세(api.md Trip)에 쓰는 값. 커밋으로 만료되는 ORM 객체 대신 값을 담는다."""

    trip_id: UUID
    name: str
    region_code: str | None
    region_name: str
    start_date: date | None
    end_date: date | None
    created_at: datetime
    my_role: Role
    members: list[MemberInfo]
    candidate_count: int
    confirmed_count: int
    unresolved_count: int


def _trip_info(
    trip: Trip,
    role: Role,
    members: Sequence[TripMember],
    candidate_count: int,
    confirmed_count: int,
    unresolved_count: int,
) -> TripInfo:
    return TripInfo(
        trip_id=trip.id,
        name=trip.name,
        region_code=trip.region_code,
        region_name=trip.region_name,
        start_date=trip.start_date,
        end_date=trip.end_date,
        created_at=trip.created_at,
        my_role=role,
        members=[
            MemberInfo(
                user_id=member.user_id,
                nickname=member.nickname,
                role=member.role,
                joined_at=member.joined_at,
            )
            for member in members
        ],
        candidate_count=candidate_count,
        confirmed_count=confirmed_count,
        unresolved_count=unresolved_count,
    )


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
) -> tuple[TripInfo, IssuedInvite]:
    if region_code is not None:
        region = REGIONS.get(region_code)
        if region is None:
            raise APIError(ErrorCode.INVALID_INPUT, field="region_code")
        # 목록에서 고른 지역은 그 이름을 보낸다(api.md 7.5). 다르면 검색 범위와 표시가 어긋난다.
        if region_name != region.name:
            raise APIError(ErrorCode.INVALID_INPUT, field="region_name")
    if start_date is not None and end_date is not None and end_date < start_date:
        raise APIError(ErrorCode.INVALID_INPUT, field="end_date")

    now = utc_now()
    invite = invite_service.issue_invite(now)
    trip = Trip(
        name=name,
        region_code=region_code,
        region_name=region_name,
        start_date=start_date,
        end_date=end_date,
        host_user_id=user_id,
        invite_token_hash=invite.token_hash,
        invite_expires_at=invite.expires_at,
        created_at=now,
    )
    host = TripMember(user_id=user_id, nickname=nickname, role=Role.HOST, joined_at=now)
    trip_repo.add_trip_with_host(db, trip, host)
    # 커밋하면 trip과 host가 만료되어 다시 읽게 되므로 응답 값을 먼저 꺼낸다.
    created = _trip_info(trip, Role.HOST, [host], 0, 0, 0)
    db.commit()
    return created, invite


def list_trips(db: Session, user_id: UUID) -> list[tuple[Trip, Role, int, int, int]]:
    """내가 멤버인 여행방과 (내 역할, 멤버 수, 후보 수, 미해결 공유 수). 최근 생성순이다."""
    return trip_repo.list_trips(db, user_id)


def get_trip(db: Session, trip_id: UUID, user_id: UUID) -> TripInfo:
    """멤버만 볼 수 있는 여행방 상세."""
    member = require_trip_member(db, trip_id, user_id)
    return load_trip(db, trip_id, member.role)


def load_trip(db: Session, trip_id: UUID, role: Role) -> TripInfo:
    """멤버십을 확인한 여행방의 상세. role은 요청한 사용자의 역할이다."""
    trip, candidates, confirmed, unresolved = trip_repo.get_trip_with_counts(db, trip_id)
    members = trip_repo.list_trip_members(db, trip_id)
    return _trip_info(trip, role, members, candidates, confirmed, unresolved)
