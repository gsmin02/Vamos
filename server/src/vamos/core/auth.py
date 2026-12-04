"""기기 토큰 발급과 인증."""

import hashlib
import secrets
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.repositories.models import User


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def register_device(db: Session) -> tuple[UUID, str]:
    token = secrets.token_urlsafe(32)
    user = User(device_token_hash=_hash_token(token))
    db.add(user)
    db.flush()
    user_id = user.id
    db.commit()
    return user_id, token
