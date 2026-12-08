"""의사 표시 저장과 집계(api.md 7.19)."""

import re
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.repositories import candidate_repo, vote_repo
from vamos.repositories.db import retry_sqlite_busy
from vamos.repositories.models import CandidateStatus, Choice, HardReason, Vote
from vamos.services.candidate_service import VoteCounts, count_votes

_MAX_MEMO_LENGTH = 100
_UNSTORABLE_MEMO_CHARACTERS = re.compile("[\x00\ud800-\udfff]")


def _validate_vote(choice: Choice, hard_reason: HardReason | None, memo: str | None) -> str | None:
    """의사에 맞는 사유와 메모인지 확인하고 저장할 메모를 돌려준다.

    앞뒤 공백을 지워 빈 메모는 의사와 관계없이 '값 없음'이다(api.md 1장, D41).
    """
    memo = (memo.strip() or None) if memo is not None else None
    if choice != Choice.HARD:
        if hard_reason is not None:
            raise APIError(ErrorCode.INVALID_INPUT, field="hard_reason")
        if memo is not None:
            raise APIError(ErrorCode.INVALID_INPUT, field="memo")
        return None

    if hard_reason is None:
        raise APIError(ErrorCode.HARD_REASON_REQUIRED, field="hard_reason")
    if memo is not None and (
        _UNSTORABLE_MEMO_CHARACTERS.search(memo) or len(memo) > _MAX_MEMO_LENGTH
    ):
        raise APIError(ErrorCode.INVALID_INPUT, field="memo")
    return memo


def save_vote[Result](
    db: Session,
    candidate_id: UUID,
    user_id: UUID,
    *,
    choice: Choice,
    hard_reason: HardReason | None,
    memo: str | None,
    build_response: Callable[[Vote, VoteCounts], Result],
) -> Result:
    """후보를 잠그고 의사를 저장한 트랜잭션에서 응답을 조립한다."""
    memo = _validate_vote(choice, hard_reason, memo)

    def save() -> Result:
        # SQLite가 잠겨 있으면 트랜잭션을 되돌린 뒤 후보 상태부터 다시 읽는다.
        candidate = candidate_repo.get_candidate_for_update(db, candidate_id)
        if candidate is None:
            raise APIError(ErrorCode.NOT_FOUND)
        require_trip_member(db, candidate.trip_id, user_id)
        if candidate.status != CandidateStatus.ACTIVE:
            raise APIError(ErrorCode.CANDIDATE_LOCKED)
        vote = vote_repo.upsert_vote(
            db, candidate_id, user_id, choice=choice, hard_reason=hard_reason, memo=memo
        )
        member_votes = vote_repo.list_member_choices(db, candidate.trip_id, candidate_id)
        counts = count_votes(
            (member_vote for member_vote in member_votes if member_vote is not None),
            len(member_votes),
        )
        response = build_response(vote, counts)
        db.commit()
        return response

    return retry_sqlite_busy(db, save)
