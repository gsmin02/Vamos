"""공유 항목 저장. 외부 호출 없이 DB에만 저장한다(api.md 7.10, NFR-002)."""

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.repositories import share_repo
from vamos.repositories.models import SharedItem, ShareStatus, SourceType, utc_now
from vamos.resolver import source_parser


@dataclass(frozen=True)
class SaveResult:
    share: SharedItem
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
    text = text or None
    if url is None and text is None:
        raise APIError(ErrorCode.INVALID_INPUT, field="text")
    require_trip_member(db, trip_id, user_id)

    source_url = url if url is not None else source_parser.find_first_url(text or "")
    normalized_url = None if source_url is None else source_parser.normalize_url(source_url)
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
    try:
        share_repo.add_share(db, share)
        db.commit()
    except IntegrityError:
        # 같은 요청 ID나 같은 링크를 다른 요청이 먼저 저장했다. 유니크 제약이 막은 항목을
        # 다시 찾아 돌려준다. 찾지 못하면 다른 제약 위반이므로 그대로 올린다.
        db.rollback()
        existing = _find_existing(db, trip_id, client_request_id, normalized_url)
        if existing is None:
            raise
        return existing
    return SaveResult(share, created=True, duplicate=False)


def _find_existing(
    db: Session, trip_id: UUID, client_request_id: UUID, normalized_url: str | None
) -> SaveResult | None:
    resent = share_repo.find_by_client_request_id(db, trip_id, client_request_id)
    if resent is not None:
        return SaveResult(resent, created=False, duplicate=False)
    if normalized_url is None:
        return None
    same_link = share_repo.find_kept_by_link(db, trip_id, normalized_url)
    if same_link is not None:
        return SaveResult(same_link, created=False, duplicate=True)
    return None


def list_shares(
    db: Session, trip_id: UUID, user_id: UUID, statuses: Collection[ShareStatus] | None
) -> list[tuple[SharedItem, str]]:
    """상태 필터가 없으면 버린 항목을 뺀 전체다(api.md 7.11)."""
    require_trip_member(db, trip_id, user_id)
    if not statuses:
        statuses = [status for status in ShareStatus if status != ShareStatus.DISCARDED]
    return share_repo.list_shares(db, trip_id, statuses)


def discard_share(db: Session, share_id: UUID, user_id: UUID) -> SharedItem:
    """공유 항목을 버린다. 이미 버린 항목은 그대로 돌려준다(api.md 7.12, 8.1).

    확정된 항목은 후보와 연결되어 있어 버릴 수 없다(409 INVALID_STATE).
    """
    share = share_repo.get_share_for_update(db, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, share.trip_id, user_id)
    if share.status == ShareStatus.CONFIRMED:
        raise APIError(ErrorCode.INVALID_STATE)
    if share.status != ShareStatus.DISCARDED:
        share.status = ShareStatus.DISCARDED
        db.commit()
    return share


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
