"""후보 의견 작성과 목록(api.md 7.24)."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.repositories import comment_repo
from vamos.repositories.db import retry_sqlite_busy
from vamos.repositories.models import Candidate, Comment, TripMember


@dataclass(frozen=True)
class CommentView:
    comment_id: UUID
    candidate_id: UUID
    user_id: UUID
    nickname: str
    body: str
    created_at: datetime


def _view(comment: Comment, nickname: str) -> CommentView:
    return CommentView(
        comment_id=comment.id,
        candidate_id=comment.candidate_id,
        user_id=comment.user_id,
        nickname=nickname,
        body=comment.body,
        created_at=comment.created_at,
    )


def _require_member(db: Session, candidate_id: UUID, user_id: UUID) -> TripMember:
    """후보가 없으면 404, 후보의 여행방 멤버가 아니면 403이다. 확정 후보에도 의견을 남긴다."""
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise APIError(ErrorCode.NOT_FOUND)
    return require_trip_member(db, candidate.trip_id, user_id)


def create_comment(db: Session, candidate_id: UUID, user_id: UUID, body: str) -> CommentView:
    def save() -> CommentView:
        member = _require_member(db, candidate_id, user_id)
        comment = Comment(candidate_id=candidate_id, user_id=user_id, body=body)
        comment_repo.add_comment(db, comment)
        view = _view(comment, member.nickname)
        db.commit()
        return view

    return retry_sqlite_busy(db, save)


def list_comments(db: Session, candidate_id: UUID, user_id: UUID) -> list[CommentView]:
    _require_member(db, candidate_id, user_id)
    return [
        _view(comment, nickname)
        for comment, nickname in comment_repo.list_comments(db, candidate_id)
    ]
