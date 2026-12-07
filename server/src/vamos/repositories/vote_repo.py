"""후보 의사 저장과 집계용 조회."""

import sqlite3
from collections.abc import Sequence
from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from vamos.repositories.models import Choice, HardReason, TripMember, Vote


def _is_vote_key_conflict(error: IntegrityError) -> bool:
    original = error.orig
    if isinstance(original, UniqueViolation):
        return original.diag.constraint_name == "pk_votes"
    return (
        isinstance(original, sqlite3.IntegrityError)
        and original.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY
        and str(original) == "UNIQUE constraint failed: votes.candidate_id, votes.user_id"
    )


def upsert_vote(
    db: Session,
    candidate_id: UUID,
    user_id: UUID,
    *,
    choice: Choice,
    hard_reason: HardReason | None,
    memo: str | None,
) -> Vote:
    """후보와 사용자 키로 의사를 저장한다. 후보는 호출자가 먼저 잠근다."""
    key = (candidate_id, user_id)
    vote = db.get(Vote, key)
    if vote is None:
        try:
            with db.begin_nested():
                vote = Vote(
                    candidate_id=candidate_id,
                    user_id=user_id,
                    choice=choice,
                    hard_reason=hard_reason,
                    memo=memo,
                )
                db.add(vote)
                db.flush()
            return vote
        except IntegrityError as error:
            if not _is_vote_key_conflict(error):
                raise
            vote = db.get(Vote, key)
            if vote is None:
                raise

    vote.choice = choice
    vote.hard_reason = hard_reason
    vote.memo = memo
    # 같은 값을 보내도 SQLite에서 쓰기를 시도해 오래된 읽기 트랜잭션이면 재시도한다.
    flag_modified(vote, "choice")
    db.flush()
    return vote


def list_member_choices(db: Session, trip_id: UUID, candidate_id: UUID) -> Sequence[Vote | None]:
    """현재 멤버마다 의사 하나를 읽는다. 미투표 멤버는 None이다."""
    statement = (
        select(Vote)
        .select_from(TripMember)
        .outerjoin(Vote, (Vote.user_id == TripMember.user_id) & (Vote.candidate_id == candidate_id))
        .where(TripMember.trip_id == trip_id)
    )
    return db.scalars(statement).all()
