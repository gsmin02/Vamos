"""공유 항목 저장·조회."""

import hashlib
from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.repositories.models import SharedItem, ShareStatus, TripMember


def add_share(db: Session, share: SharedItem) -> None:
    db.add(share)
    db.flush()


def get_share_trip_id(db: Session, share_id: UUID) -> UUID | None:
    return db.scalar(select(SharedItem.trip_id).where(SharedItem.id == share_id))


def get_share_for_update(db: Session, share_id: UUID) -> SharedItem | None:
    """상태를 바꿀 공유 항목. 트랜잭션이 끝날 때까지 다른 상태 변경을 기다리게 한다."""
    return db.get(SharedItem, share_id, with_for_update=True, populate_existing=True)


def get_sharer_nickname(db: Session, share: SharedItem) -> str:
    """공유한 사람의 여행방 닉네임."""
    statement = select(TripMember.nickname).where(
        TripMember.trip_id == share.trip_id, TripMember.user_id == share.shared_by
    )
    return db.execute(statement).scalar_one()


def find_by_client_request_id(
    db: Session, trip_id: UUID, client_request_id: UUID
) -> SharedItem | None:
    statement = select(SharedItem).where(
        SharedItem.trip_id == trip_id, SharedItem.client_request_id == client_request_id
    )
    return db.scalars(statement).one_or_none()


def find_kept_by_link(db: Session, trip_id: UUID, normalized_url: str) -> SharedItem | None:
    """정규화 링크가 같고 버리지 않은 항목. 부분 유니크 인덱스와 같은 키로 찾는다(D22, D29)."""
    url_hash = hashlib.sha256(normalized_url.encode()).hexdigest()
    statement = select(SharedItem).where(
        SharedItem.trip_id == trip_id,
        SharedItem.normalized_url_hash == url_hash,
        SharedItem.status != ShareStatus.DISCARDED,
    )
    return db.scalars(statement).one_or_none()


def list_shares(
    db: Session, trip_id: UUID, statuses: Collection[ShareStatus]
) -> list[tuple[SharedItem, str]]:
    """여행방의 공유 항목과 공유한 사람의 닉네임. 최근 생성순이다."""
    statement = (
        select(SharedItem, TripMember.nickname)
        .join(
            TripMember,
            (TripMember.trip_id == SharedItem.trip_id)
            & (TripMember.user_id == SharedItem.shared_by),
        )
        .where(SharedItem.trip_id == trip_id, SharedItem.status.in_(statuses))
        .order_by(SharedItem.created_at.desc(), SharedItem.id.desc())
    )
    return [(share, nickname) for share, nickname in db.execute(statement)]
