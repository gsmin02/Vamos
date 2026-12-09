"""후보 의견 API(Should)."""

import re
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import AfterValidator, BaseModel, StringConstraints
from sqlalchemy.orm import Session

from vamos.api.shares import UserRef
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.services import comment_service
from vamos.services.comment_service import CommentView

router = APIRouter(prefix="/v1", tags=["comments"])


# PostgreSQL 문자열은 NUL을 담지 못하고, 짝 없는 서로게이트는 UTF-8로 바꿀 수 없다.
_UNSTORABLE_CHARACTERS = re.compile("[\x00\ud800-\udfff]")


def _reject_unstorable(body: str) -> str:
    if _UNSTORABLE_CHARACTERS.search(body):
        raise ValueError("body has a character that cannot be stored")
    return body


# 앞뒤 공백을 지운 뒤 1~300자(유니코드 코드 포인트)다. 안쪽 줄바꿈은 받는다.
CommentBody = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=300),
    AfterValidator(_reject_unstorable),
]


class CommentCreate(BaseModel):
    body: CommentBody


class CommentOut(BaseModel):
    comment_id: UUID
    candidate_id: UUID
    author: UserRef
    body: str
    created_at: datetime


class CommentList(BaseModel):
    comments: list[CommentOut]


def _comment(view: CommentView) -> CommentOut:
    return CommentOut(
        comment_id=view.comment_id,
        candidate_id=view.candidate_id,
        author=UserRef(user_id=view.user_id, nickname=view.nickname),
        body=view.body,
        created_at=view.created_at,
    )


@router.post("/candidates/{candidate_id}/comments", status_code=status.HTTP_201_CREATED)
def create_comment(
    candidate_id: UUID,
    request: CommentCreate,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
) -> CommentOut:
    return _comment(comment_service.create_comment(db, candidate_id, user_id, request.body))


@router.get("/candidates/{candidate_id}/comments")
def list_comments(
    candidate_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> CommentList:
    """작성순이다(api.md 7.24)."""
    views = comment_service.list_comments(db, candidate_id, user_id)
    return CommentList(comments=[_comment(view) for view in views])
