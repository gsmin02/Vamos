"""여행방과 멤버 저장·조회."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.repositories.models import Candidate, Role, SharedItem, ShareStatus, Trip, TripMember

_UNRESOLVED_STATUSES = (
    ShareStatus.RECEIVED,
    ShareStatus.NEEDS_CONFIRMATION,
    ShareStatus.NEEDS_INPUT,
)

_CANDIDATE_COUNT = (
    select(func.count())
    .select_from(Candidate)
    .where(Candidate.trip_id == Trip.id)
    .scalar_subquery()
)
_UNRESOLVED_COUNT = (
    select(func.count())
    .select_from(SharedItem)
    .where(SharedItem.trip_id == Trip.id, SharedItem.status.in_(_UNRESOLVED_STATUSES))
    .scalar_subquery()
)


def add_trip_with_host(db: Session, trip: Trip, host: TripMember) -> None:
    db.add(trip)
    db.flush()
    host.trip_id = trip.id
    db.add(host)


def list_trips(db: Session, user_id: UUID) -> list[tuple[Trip, Role, int, int, int]]:
    member_count = (
        select(func.count())
        .select_from(TripMember)
        .where(TripMember.trip_id == Trip.id)
        .correlate(Trip)
        .scalar_subquery()
    )
    statement = (
        select(Trip, TripMember.role, member_count, _CANDIDATE_COUNT, _UNRESOLVED_COUNT)
        .join(TripMember, TripMember.trip_id == Trip.id)
        .where(TripMember.user_id == user_id)
        .order_by(Trip.created_at.desc(), Trip.id.desc())
    )
    return [
        (trip, role, members, candidates, unresolved)
        for trip, role, members, candidates, unresolved in db.execute(statement)
    ]
