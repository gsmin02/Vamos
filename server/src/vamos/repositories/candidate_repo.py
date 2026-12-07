"""장소와 후보 저장·조회."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.repositories.models import Candidate, Place, Provider, SharedItem, ShareStatus


def find_place(db: Session, provider: Provider, provider_place_id: str) -> Place | None:
    """UNIQUE(provider, provider_place_id)와 같은 키로 찾는다."""
    statement = select(Place).where(
        Place.provider == provider, Place.provider_place_id == provider_place_id
    )
    return db.scalars(statement).one_or_none()


def add_place(db: Session, place: Place) -> None:
    db.add(place)
    db.flush()


def find_candidate_for_update(db: Session, trip_id: UUID, place_id: UUID) -> Candidate | None:
    """UNIQUE(trip_id, place_id)와 같은 키로 찾아 잠근다.

    같은 후보에 출처를 더하는 요청을 트랜잭션이 끝날 때까지 기다리게 한다(D45).
    """
    statement = (
        select(Candidate)
        .where(Candidate.trip_id == trip_id, Candidate.place_id == place_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.scalars(statement).one_or_none()


def add_candidate(db: Session, candidate: Candidate) -> None:
    db.add(candidate)
    db.flush()


def count_confirmed_sources(db: Session, candidate_id: UUID) -> int:
    """후보에 연결된 CONFIRMED 공유 항목 수(출처 수)."""
    statement = select(func.count()).where(
        SharedItem.candidate_id == candidate_id, SharedItem.status == ShareStatus.CONFIRMED
    )
    return db.execute(statement).scalar_one()
