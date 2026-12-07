"""공유 항목 저장. 외부 호출 없이 DB에만 저장한다(api.md 7.10, NFR-002)."""

import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from time import sleep
from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.repositories import share_repo
from vamos.repositories.db import is_sqlite_busy, retry_sqlite_busy
from vamos.repositories.models import SharedItem, ShareStatus, SourceType, utc_now
from vamos.resolver import source_parser

_MAX_SAVE_RETRIES = 3
_REQUEST_KEY = ("uq_shared_items_trip_id_client_request_id", "client_request_id")
_LINK_INDEX = ("uq_shared_items_trip_id_normalized_url_hash", "normalized_url_hash")


@dataclass(frozen=True)
class SaveResult:
    share: SharedItem
    nickname: str
    created: bool  # 새로 만들었으면 True(201), 기존 항목이면 False(200)
    duplicate: bool  # 같은 링크의 기존 항목이면 True


def create_share(
    db: Session,
    trip_id: UUID,
    user_id: UUID,
    *,
    client_request_id: UUID,
    url: str | None,
    text: str | None,
) -> SaveResult:
    """공유 항목을 RECEIVED로 저장한다.

    공백만 있는 url과 text는 값이 없는 것으로 본다. 입력을 먼저 검사하고 권한을 확인한다.
    기존 항목은 D22의 순서로 찾는다. 같은 여행방에 같은 client_request_id로 만든 항목이 있으면
    응답을 받지 못한 앱의 재전송이므로 그 항목을 돌려준다. 다음으로 정규화 링크가 같고 버리지
    않은 항목이 있으면 그 항목을 duplicate로 돌려준다.
    """
    url = _validate_url(url)
    text = (text.strip() or None) if text is not None else None
    if url is None and text is None:
        raise APIError(ErrorCode.INVALID_INPUT, field="text")
    source_url = url if url is not None else source_parser.find_first_url(text or "")
    normalized_url = None if source_url is None else source_parser.normalize_url(source_url)

    retries = 0
    while True:
        try:
            require_trip_member(db, trip_id, user_id)
            existing = _find_existing(db, trip_id, client_request_id, normalized_url)
            if existing is not None:
                return existing

            now = utc_now()
            share = SharedItem(
                trip_id=trip_id,
                shared_by=user_id,
                client_request_id=client_request_id,
                source_url=source_url,
                normalized_url=normalized_url,
                source_type=_source_type(source_url),
                shared_text=text,
                created_at=now,
                updated_at=now,
            )
            share_repo.add_share(db, share)
            nickname = share_repo.get_sharer_nickname(db, share)
            _commit_share(db, share)
            return SaveResult(share, nickname, created=True, duplicate=False)
        except OperationalError as error:
            # 읽기 트랜잭션을 되돌려 먼저 쓰기를 시작한 요청이 커밋할 수 있게 한다.
            db.rollback()
            if retries == _MAX_SAVE_RETRIES or not is_sqlite_busy(error):
                raise
            sleep(0.01 * 2**retries)
        except IntegrityError as error:
            db.rollback()
            link_conflict = _violates(error, _LINK_INDEX)
            if not link_conflict and not _violates(error, _REQUEST_KEY):
                raise
            existing = _find_existing(db, trip_id, client_request_id, normalized_url)
            if existing is not None:
                return existing
            # PostgreSQL에서 충돌을 낸 활성 링크가 재조회 전에 버려질 수 있다.
            if not (
                retries < _MAX_SAVE_RETRIES
                and link_conflict
                and isinstance(error.orig, UniqueViolation)
            ):
                raise
            db.rollback()
        retries += 1


def _violates(error: IntegrityError, key: tuple[str, str]) -> bool:
    constraint, column = key
    original = error.orig
    if isinstance(original, UniqueViolation):
        return original.diag.constraint_name == constraint
    return (
        isinstance(original, sqlite3.IntegrityError)
        and original.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE
        and str(original)
        == f"UNIQUE constraint failed: shared_items.trip_id, shared_items.{column}"
    )


def _commit_share(db: Session, share: SharedItem) -> None:
    # 커밋 뒤 응답에서 만료된 ORM 필드를 다시 조회하지 않도록 세션에서 분리한다.
    db.expunge(share)
    db.commit()


def _find_existing(
    db: Session, trip_id: UUID, client_request_id: UUID, normalized_url: str | None
) -> SaveResult | None:
    resent = share_repo.find_by_client_request_id(db, trip_id, client_request_id)
    if resent is not None:
        nickname = share_repo.get_sharer_nickname(db, resent)
        return SaveResult(resent, nickname, created=False, duplicate=False)
    if normalized_url is None:
        return None
    same_link = share_repo.find_kept_by_link(db, trip_id, normalized_url)
    if same_link is not None:
        nickname = share_repo.get_sharer_nickname(db, same_link)
        return SaveResult(same_link, nickname, created=False, duplicate=True)
    return None


def list_shares(
    db: Session, trip_id: UUID, user_id: UUID, statuses: Collection[ShareStatus] | None
) -> list[tuple[SharedItem, str]]:
    """상태 필터가 없으면 버린 항목을 뺀 전체다(api.md 7.11)."""
    require_trip_member(db, trip_id, user_id)
    if not statuses:
        statuses = [status for status in ShareStatus if status != ShareStatus.DISCARDED]
    return share_repo.list_shares(db, trip_id, statuses)


def discard_share(db: Session, share_id: UUID, user_id: UUID) -> tuple[SharedItem, str]:
    """공유 항목을 버린다. 이미 버린 항목은 그대로 돌려준다(api.md 7.12, 8.1).

    확정된 항목은 후보와 연결되어 있어 버릴 수 없다(409 INVALID_STATE).
    """
    return retry_sqlite_busy(db, lambda: _discard_once(db, share_id, user_id))


def _discard_once(db: Session, share_id: UUID, user_id: UUID) -> tuple[SharedItem, str]:
    trip_id = share_repo.get_share_trip_id(db, share_id)
    if trip_id is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, trip_id, user_id)

    share = share_repo.get_share_for_update(db, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    if share.status == ShareStatus.CONFIRMED:
        raise APIError(ErrorCode.INVALID_STATE)
    nickname = share_repo.get_sharer_nickname(db, share)
    if share.status != ShareStatus.DISCARDED:
        share.status = ShareStatus.DISCARDED
        db.flush()
        _commit_share(db, share)
    return share, nickname


def _validate_url(url: str | None) -> str | None:
    """앞뒤 공백을 지운 링크. http/https 절대 주소가 아니거나 2048자를 넘으면 400이다."""
    if url is None or not url.strip():
        return None
    try:
        return source_parser.validate_url(url)
    except source_parser.InvalidUrlError:
        raise APIError(ErrorCode.INVALID_URL, field="url") from None


def _source_type(source_url: str | None) -> SourceType:
    """링크가 없으면 OTHER다(api.md 4장 SourceType)."""
    if source_url is None:
        return SourceType.OTHER
    return SourceType(source_parser.detect_source_type(source_url))
