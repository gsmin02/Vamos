"""공유 항목 저장. 외부 호출 없이 DB에만 저장한다(api.md 7.10, NFR-002)."""

from uuid import UUID

from sqlalchemy.orm import Session

from vamos.core.permissions import require_trip_member
from vamos.repositories import share_repo
from vamos.repositories.models import SharedItem, SourceType, utc_now
from vamos.resolver import source_parser


def create_share(
    db: Session,
    trip_id: UUID,
    user_id: UUID,
    *,
    client_request_id: UUID,
    url: str | None,
    text: str | None,
) -> SharedItem:
    """공유 항목을 RECEIVED로 저장한다."""
    require_trip_member(db, trip_id, user_id)

    source_url = url if url is not None else _first_url(text)
    now = utc_now()
    share = SharedItem(
        trip_id=trip_id,
        shared_by=user_id,
        client_request_id=client_request_id,
        source_url=source_url,
        normalized_url=None if source_url is None else source_parser.normalize_url(source_url),
        source_type=_source_type(source_url),
        shared_text=text,
        created_at=now,
        updated_at=now,
    )
    share_repo.add_share(db, share)
    db.commit()
    return share


def _first_url(text: str | None) -> str | None:
    return None if text is None else source_parser.find_first_url(text)


def _source_type(source_url: str | None) -> SourceType:
    """링크가 없으면 OTHER다(api.md 4장 SourceType)."""
    if source_url is None:
        return SourceType.OTHER
    return SourceType(source_parser.detect_source_type(source_url))
