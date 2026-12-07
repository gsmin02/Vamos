"""장소와 후보 저장·조회."""

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Place,
    Provider,
    SharedItem,
    ShareStatus,
    TripMember,
    User,
    Vote,
)

_FORMER_MEMBER_NICKNAME = "탈퇴한 멤버"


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


def get_candidate_for_update(db: Session, candidate_id: UUID) -> Candidate | None:
    """후보의 최신 행을 읽고 트랜잭션이 끝날 때까지 잠근다(PostgreSQL)."""
    statement = (
        select(Candidate)
        .where(Candidate.id == candidate_id)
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


def list_trip_candidates(db: Session, trip_id: UUID) -> Sequence[Candidate]:
    """여행방의 모든 후보(ACTIVE와 CONFIRMED)."""
    return db.scalars(select(Candidate).where(Candidate.trip_id == trip_id)).all()


def list_confirmed_candidates(db: Session, trip_id: UUID) -> Sequence[Candidate]:
    """여행방의 확정 후보. 확정한 순이고, 같으면 등록한 순 → 후보 ID 순이다."""
    statement = (
        select(Candidate)
        .where(Candidate.trip_id == trip_id, Candidate.status == CandidateStatus.CONFIRMED)
        .order_by(Candidate.confirmed_at, Candidate.created_at, Candidate.id)
    )
    return db.scalars(statement).all()


def list_confirmed_shares(db: Session, candidate_ids: Collection[UUID]) -> Sequence[SharedItem]:
    """후보들로 확정된 공유 항목(출처). 공유한 사람이 여행방에서 빠져도 남는다. 등록순이다."""
    statement = (
        select(SharedItem)
        .where(
            SharedItem.candidate_id.in_(candidate_ids),
            SharedItem.status == ShareStatus.CONFIRMED,
        )
        .order_by(SharedItem.created_at, SharedItem.id)
    )
    return db.scalars(statement).all()


def get_places(db: Session, place_ids: Collection[UUID]) -> dict[UUID, Place]:
    statement = select(Place).where(Place.id.in_(place_ids))
    return {place.id: place for place in db.scalars(statement)}


def get_nicknames(db: Session, trip_id: UUID, user_ids: Collection[UUID]) -> dict[UUID, str]:
    """사용자들의 여행방 닉네임. 멤버십이 사라져도 사용자를 포함한다."""
    statement = (
        select(User.id, TripMember.nickname)
        .outerjoin(TripMember, (TripMember.trip_id == trip_id) & (TripMember.user_id == User.id))
        .where(User.id.in_(user_ids))
    )
    return {
        user_id: nickname or _FORMER_MEMBER_NICKNAME for user_id, nickname in db.execute(statement)
    }


def count_members(db: Session, trip_id: UUID) -> int:
    statement = select(func.count()).where(TripMember.trip_id == trip_id)
    return db.execute(statement).scalar_one()


def count_sources(db: Session, candidate_ids: Collection[UUID]) -> dict[UUID, int]:
    """후보별 CONFIRMED 공유 항목 수. 출처가 없는 후보는 빠진다."""
    statement = (
        select(SharedItem.candidate_id, func.count())
        .where(
            SharedItem.candidate_id.in_(candidate_ids),
            SharedItem.status == ShareStatus.CONFIRMED,
        )
        .group_by(SharedItem.candidate_id)
    )
    rows = db.execute(statement)
    return {candidate_id: count for candidate_id, count in rows if candidate_id is not None}


def list_member_votes(
    db: Session, trip_id: UUID, candidate_ids: Collection[UUID]
) -> Sequence[Vote]:
    """후보들에 남긴 의사 중 지금 여행방 멤버의 것만 고른다."""
    statement = (
        select(Vote)
        .join(TripMember, (TripMember.trip_id == trip_id) & (TripMember.user_id == Vote.user_id))
        .where(Vote.candidate_id.in_(candidate_ids))
    )
    return db.scalars(statement).all()


def list_members_with_votes(
    db: Session, trip_id: UUID, candidate_ids: Collection[UUID]
) -> list[tuple[UUID, Vote | None]]:
    """지금 여행방 멤버와 그 멤버가 후보들에 남긴 의사를 한 SQL 문으로 읽는다.

    한 SQL 문이라 READ COMMITTED에서도 멤버 목록과 의사가 같은 스냅샷에서 나온다. 의사가 없는
    멤버는 (사용자 ID, None) 한 줄이고, 의사가 여럿이면 의사마다 한 줄이다. 후보가 없어도 멤버를
    모두 읽는다.
    """
    statement = (
        select(TripMember.user_id, Vote)
        .select_from(TripMember)
        .outerjoin(
            Vote, (Vote.user_id == TripMember.user_id) & Vote.candidate_id.in_(candidate_ids)
        )
        .where(TripMember.trip_id == trip_id)
    )
    return [(user_id, vote) for user_id, vote in db.execute(statement)]


def list_sources(db: Session, candidate_id: UUID) -> list[tuple[SharedItem, str]]:
    """후보로 확정된 공유 항목과 공유한 사람의 닉네임. 등록순이다."""
    statement = (
        select(SharedItem, TripMember.nickname)
        .outerjoin(
            TripMember,
            (TripMember.trip_id == SharedItem.trip_id)
            & (TripMember.user_id == SharedItem.shared_by),
        )
        .where(SharedItem.candidate_id == candidate_id, SharedItem.status == ShareStatus.CONFIRMED)
        .order_by(SharedItem.created_at, SharedItem.id)
    )
    return [
        (share, nickname or _FORMER_MEMBER_NICKNAME) for share, nickname in db.execute(statement)
    ]
