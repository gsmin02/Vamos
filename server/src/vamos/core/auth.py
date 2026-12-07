"""기기 토큰 발급과 인증."""

import hashlib
import re
import secrets
from typing import Annotated, cast
from uuid import UUID

from fastapi import Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from vamos.core.errors import APIError, ErrorCode, error_response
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


def route_path(scope: Scope) -> str:
    """앱 마운트 경로(`root_path`)를 뺀 라우팅 경로. ASGI 명세의 `path`는 `root_path`를 포함한다."""
    path: str = scope["path"]
    root_path: str = scope.get("root_path", "")
    if not root_path or not path.startswith(root_path):
        return path
    rest = path[len(root_path) :]
    return rest if rest == "" or rest.startswith("/") else path


class DeviceAuthMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = route_path(scope)
            is_api = path == "/v1" or path.startswith("/v1/")
            is_registration = path == "/v1/devices" and scope["method"] == "POST"
            if is_api and not is_registration:
                request = Request(scope)
                user_id = await authenticate_device(request)
                if user_id is None:
                    response = error_response(
                        APIError(ErrorCode.UNAUTHORIZED, headers={"WWW-Authenticate": "Bearer"})
                    )
                    await response(scope, receive, send)
                    return
                request.state.user_id = user_id

        await self.app(scope, receive, send)


def get_current_user_id(request: Request) -> UUID:
    """기기 인증을 통과한 /v1 라우터에서 사용할 사용자 ID."""
    return cast(UUID, request.state.user_id)


CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
