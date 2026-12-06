"""초대 링크 재발급과 닉네임 참여."""

import hashlib
import secrets
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.config import Settings
from vamos.repositories.models import Trip, utc_now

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
