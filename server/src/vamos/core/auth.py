"""기기 토큰 발급과 인증."""

import hashlib
import re
import secrets
from uuid import UUID

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.repositories import db
from vamos.repositories.models import User

bearer = HTTPBearer(auto_error=False)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def register_device(session: Session) -> tuple[UUID, str]:
    token = secrets.token_urlsafe(32)
    user = User(device_token_hash=_hash_token(token))
    session.add(user)
    session.flush()
    user_id = user.id
    session.commit()
    return user_id, token


def _find_user_id(token: str) -> UUID | None:
    with Session(db.get_engine()) as session:
        return session.scalar(select(User.id).where(User.device_token_hash == _hash_token(token)))


async def authenticate_device(request: Request) -> UUID | None:
    if len(request.headers.getlist("Authorization")) != 1:
        return None
    credentials = await bearer(request)
    if credentials is None:
        return None
    token = credentials.credentials.lstrip(" ")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return await run_in_threadpool(_find_user_id, token)
