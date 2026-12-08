"""여행방과 멤버 저장·조회."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Role,
    SharedItem,
    ShareStatus,
    Trip,
    TripMember,
)

_UNRESOLVED_STATUSES = (
    ShareStatus.RECEIVED,
    ShareStatus.NEEDS_CONFIRMATION,
    ShareStatus.NEEDS_INPUT,
)

_CANDIDATE_COUNT = (
    select(func.count())
    .select_from(Candidate)
    .where(Candidate.trip_id == Trip.id)
    .correlate(Trip)
    .scalar_subquery()
)
_UNRESOLVED_COUNT = (
    select(func.count())
    .select_from(SharedItem)
    .where(SharedItem.trip_id == Trip.id, SharedItem.status.in_(_UNRESOLVED_STATUSES))
    .correlate(Trip)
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


def get_trip_with_counts(db: Session, trip_id: UUID) -> tuple[Trip, int, int, int]:
    confirmed_count = (
        select(func.count())
        .select_from(Candidate)
        .where(Candidate.trip_id == Trip.id, Candidate.status == CandidateStatus.CONFIRMED)
        .correlate(Trip)
        .scalar_subquery()
    )
    statement = select(Trip, _CANDIDATE_COUNT, confirmed_count, _UNRESOLVED_COUNT).where(
        Trip.id == trip_id
    )
    trip, candidates, confirmed, unresolved = db.execute(statement).one()
    return trip, candidates, confirmed, unresolved


def list_trip_members(db: Session, trip_id: UUID) -> Sequence[TripMember]:
    statement = (
        select(TripMember)
        .where(TripMember.trip_id == trip_id)
        .order_by(TripMember.joined_at, TripMember.user_id)
    )
    return db.scalars(statement).all()


def get_trip_by_invite_hash(
    db: Session, token_hash: str, *, for_update: bool = False
) -> Trip | None:
    statement = select(Trip).where(Trip.invite_token_hash == token_hash)
    if for_update:
        statement = statement.with_for_update()
    return db.scalar(statement)


def get_member(db: Session, trip_id: UUID, user_id: UUID) -> TripMember | None:
    return db.get(TripMember, (trip_id, user_id))


def nickname_taken(db: Session, trip_id: UUID, nickname: str) -> bool:
    statement = select(TripMember.user_id).where(
        TripMember.trip_id == trip_id, TripMember.nickname == nickname
    )
    return db.scalar(statement) is not None
