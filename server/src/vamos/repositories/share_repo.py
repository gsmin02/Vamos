"""공유 항목 저장·조회."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.repositories.models import SharedItem, TripMember


def add_share(db: Session, share: SharedItem) -> None:
    db.add(share)
    db.flush()


def get_sharer_nickname(db: Session, share: SharedItem) -> str:
    """공유한 사람의 여행방 닉네임."""
    statement = select(TripMember.nickname).where(
        TripMember.trip_id == share.trip_id, TripMember.user_id == share.shared_by
    )
    return db.execute(statement).scalar_one()
