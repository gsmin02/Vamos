"""초대 링크 재발급과 닉네임 참여."""

import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vamos.core.config import Settings
from vamos.core.errors import APIError, ErrorCode
from vamos.repositories import trip_repo
from vamos.repositories.models import Role, Trip, TripMember, utc_now

INVITE_TTL = timedelta(days=30)


def hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite_url(token: str) -> str:
    """`PUBLIC_BASE_URL` 뒤에 `/i/{token}`을 붙인 초대 링크(api.md 6.3)."""
    return f"{Settings().public_base_url.rstrip('/')}/i/{token}"


def reissue_invite(db: Session, trip_id: UUID) -> tuple[str, datetime]:
    """새 토큰으로 바꾸고 만료 시각을 새로 정한다. 이전 토큰의 해시는 남지 않아 무효가 된다."""
    trip = db.get_one(Trip, trip_id)
    token = secrets.token_urlsafe(32)
    expires_at = utc_now() + INVITE_TTL
    trip.invite_token_hash = hash_invite_token(token)
    trip.invite_expires_at = expires_at
    db.commit()
    return token, expires_at


def find_invited_trip(db: Session, token: str) -> Trip | None:
    """유효한 초대 토큰의 여행방. 만료·재발급·없는 토큰이면 None이다."""
    trip = trip_repo.get_trip_by_invite_hash(db, hash_invite_token(token))
    # 재발급으로 바뀐 토큰과 없는 토큰은 해시가 맞는 여행방이 없다. 만료 시각부터는 만료다.
    if trip is None or trip.invite_expires_at <= utc_now():
        return None
    return trip


def join_trip(
    db: Session, token: str, user_id: UUID, nickname: str
) -> tuple[UUID, TripMember, bool]:
    """초대 토큰의 여행방에 일행으로 참여한다. 이미 멤버면 닉네임을 바꾸지 않고 그대로 돌려준다.

    반환값은 (여행방 ID, 멤버, 새로 참여했는지)다.
    """
    trip = find_invited_trip(db, token)
    if trip is None:
        raise APIError(ErrorCode.INVITE_EXPIRED)
    trip_id = trip.id
    member = trip_repo.get_member(db, trip_id, user_id)
    if member is not None:
        return trip_id, member, False
    if trip_repo.nickname_taken(db, trip_id, nickname):
        raise APIError(ErrorCode.NICKNAME_TAKEN, field="nickname")

    member = TripMember(
        trip_id=trip_id, user_id=user_id, nickname=nickname, role=Role.MEMBER, joined_at=utc_now()
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        # 같은 기기나 같은 닉네임의 참여가 동시에 먼저 저장됐다. DB 제약이 둘 다 막는다.
        db.rollback()
        member = trip_repo.get_member(db, trip_id, user_id)
        if member is None:
            raise APIError(ErrorCode.NICKNAME_TAKEN, field="nickname") from None
        return trip_id, member, False
    return trip_id, member, True
