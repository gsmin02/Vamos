"""후보 의견 저장·조회."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.repositories.models import Candidate, Comment, TripMember

_FORMER_MEMBER_NICKNAME = "탈퇴한 멤버"  # candidate_repo와 같은 표기다.


def add_comment(db: Session, comment: Comment) -> None:
    db.add(comment)
    db.flush()


def list_comments(db: Session, candidate_id: UUID) -> list[tuple[Comment, str]]:
    """후보의 의견과 작성자의 여행방 닉네임을 한 SQL 문으로 읽는다.

    작성순이고, 같은 시각이면 의견 ID 순이다. 작성자가 여행방에서 빠져도 의견은 남는다.
    """
    statement = (
        select(Comment, TripMember.nickname)
        .join(Candidate, Candidate.id == Comment.candidate_id)
        .outerjoin(
            TripMember,
            (TripMember.trip_id == Candidate.trip_id) & (TripMember.user_id == Comment.user_id),
        )
        .where(Comment.candidate_id == candidate_id)
        .order_by(Comment.created_at, Comment.id)
    )
    return [
        (comment, nickname or _FORMER_MEMBER_NICKNAME)
        for comment, nickname in db.execute(statement)
    ]
