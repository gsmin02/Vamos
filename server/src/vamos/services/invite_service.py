"""초대 링크 재발급과 닉네임 참여."""

import hashlib
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from time import sleep
from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from vamos.core.config import Settings
from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_host
from vamos.repositories import trip_repo
from vamos.repositories.models import Role, Trip, TripMember, utc_now

INVITE_TTL = timedelta(days=30)
_SQLITE_WRITE_ATTEMPTS = 7


def _retry_sqlite_busy[T](db: Session, operation: Callable[[], T]) -> T:
    # SQLite에서 읽기 트랜잭션을 쓰기로 승격하지 못하면 이전 조회 결과까지 버려야 한다.
    for attempt in range(_SQLITE_WRITE_ATTEMPTS - 1):
        try:
            return operation()
        except OperationalError as exc:
            error = exc.orig
            # 확장 오류 코드(SQLITE_BUSY_SNAPSHOT 등)에도 같은 기본 코드가 들어 있다.
            if not isinstance(error, sqlite3.OperationalError) or (
                error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY
            ):
                raise
            db.rollback()
            sleep(0.01 * 2**attempt)
    return operation()


def hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite_url(token: str) -> str:
    """`PUBLIC_BASE_URL` 뒤에 `/i/{token}`을 붙인 초대 링크(api.md 6.3)."""
    return f"{Settings().public_base_url.rstrip('/')}/i/{token}"


def reissue_invite(db: Session, trip_id: UUID, user_id: UUID) -> tuple[str, datetime]:
    """새 토큰으로 바꾸고 만료 시각을 새로 정한다. 이전 토큰의 해시는 남지 않아 무효가 된다."""
    return _retry_sqlite_busy(db, lambda: _reissue_invite(db, trip_id, user_id))


def _reissue_invite(db: Session, trip_id: UUID, user_id: UUID) -> tuple[str, datetime]:
    require_trip_host(db, trip_id, user_id)
    trip = db.get_one(Trip, trip_id, with_for_update=True)
    token = secrets.token_urlsafe(32)
    expires_at = utc_now() + INVITE_TTL
    trip.invite_token_hash = hash_invite_token(token)
    trip.invite_expires_at = expires_at
    db.commit()
    return token, expires_at


def find_invited_trip(db: Session, token: str, *, for_update: bool = False) -> Trip | None:
    """유효한 초대 토큰의 여행방. 만료·재발급·없는 토큰이면 None이다."""
    trip = trip_repo.get_trip_by_invite_hash(db, hash_invite_token(token), for_update=for_update)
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
    return _retry_sqlite_busy(db, lambda: _join_trip(db, token, user_id, nickname))


def _join_trip(
    db: Session, token: str, user_id: UUID, nickname: str
) -> tuple[UUID, TripMember, bool]:
    # PostgreSQL은 재발급도 같은 여행방 행을 잠그므로 커밋 전까지 판정이 바뀌지 않는다.
    trip = find_invited_trip(db, token, for_update=True)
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
    except IntegrityError as exc:
        db.rollback()
        constraint = _member_unique_constraint(exc)
        if constraint is None:
            raise
        # 롤백으로 잠금도 풀렸으므로 멤버십을 다시 판정하기 전에 토큰을 확인한다.
        if find_invited_trip(db, token, for_update=True) is None:
            raise APIError(ErrorCode.INVITE_EXPIRED) from None
        member = trip_repo.get_member(db, trip_id, user_id)
        if member is not None:
            return trip_id, member, False
        if constraint == "uq_trip_members_trip_id_nickname":
            raise APIError(ErrorCode.NICKNAME_TAKEN, field="nickname") from None
        raise
    return trip_id, member, True


def _member_unique_constraint(exc: IntegrityError) -> str | None:
    error = exc.orig
    if isinstance(error, UniqueViolation):
        name = error.diag.constraint_name
        if name in ("pk_trip_members", "uq_trip_members_trip_id_nickname"):
            return name
    if isinstance(error, sqlite3.IntegrityError):
        match error.sqlite_errorcode, str(error):
            case sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY, (
                "UNIQUE constraint failed: trip_members.trip_id, trip_members.user_id"
            ):
                return "pk_trip_members"
            case sqlite3.SQLITE_CONSTRAINT_UNIQUE, (
                "UNIQUE constraint failed: trip_members.trip_id, trip_members.nickname"
            ):
                return "uq_trip_members_trip_id_nickname"
    return None
