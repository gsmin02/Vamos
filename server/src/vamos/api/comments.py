"""후보 의견 API(Should)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vamos.api.shares import UserRef
from vamos.core.auth import CurrentUserId
from vamos.repositories.db import get_session
from vamos.services import comment_service
from vamos.services.comment_service import CommentView

router = APIRouter(prefix="/v1", tags=["comments"])


class CommentCreate(BaseModel):
    body: str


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
