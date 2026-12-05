"""여행방과 멤버 저장·조회."""

from sqlalchemy.orm import Session

from vamos.repositories.models import Trip, TripMember


def add_trip_with_host(db: Session, trip: Trip, host: TripMember) -> None:
    db.add(trip)
    db.flush()
    host.trip_id = trip.id
    db.add(host)
