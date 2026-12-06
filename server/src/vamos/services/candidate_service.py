"""장소 확정과 중복 통합(api.md 7.15, D45).

외부 호출(장소 검색) 중에는 DB 트랜잭션을 열어 두지 않는다. 권한과 상태를 먼저 읽고 트랜잭션을
끝낸 뒤 장소를 검색하고, 결과는 공유 항목 행을 잠근 뒤 저장한다(D43과 같은 절차).
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.adapters.place_search import Category, PlaceSearchProvider, PlaceSuggestion, SearchRegion
from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.core.regions import REGIONS
from vamos.repositories import candidate_repo, share_repo
from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Place,
    Provider,
    SharedItem,
    ShareStatus,
    Trip,
)


@dataclass(frozen=True)
class ConfirmResult:
    candidate_id: UUID
    merged: bool  # 기존 후보에 출처를 더했으면 True(200), 새 후보면 False(201)
    source_count: int


def confirm_share(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    *,
    provider_place_id: str,
    query: str,
    categories: list[Category],
    reason: str | None,
    place_search: PlaceSearchProvider,
) -> ConfirmResult:
    """검색어로 여행 지역을 다시 검색해 고른 장소를 찾고 후보를 만든다(D14)."""
    region = _read_region(db, share_id, user_id)
    suggestions = place_search.search(query, region)
    suggestion = next(
        place for place in suggestions if place.provider_place_id == provider_place_id
    )
    return _save(db, share_id, user_id, suggestion, categories, reason)


def _read_region(db: Session, share_id: UUID, user_id: UUID) -> SearchRegion:
    """권한을 확인하고 검색할 지역을 읽는다. 행은 잠그지 않고 읽기 트랜잭션을 끝낸다."""
    share = db.get(SharedItem, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, share.trip_id, user_id)
    region = _search_region(db.get_one(Trip, share.trip_id))
    db.rollback()
    return region


def _search_region(trip: Trip) -> SearchRegion:
    """목록의 지역은 사각 범위로, 직접 입력한 지역은 이름으로 검색한다(D36, D38)."""
    region = REGIONS.get(trip.region_code or "")
    return region if region is not None else SearchRegion(trip.region_name)


def _save(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    suggestion: PlaceSuggestion,
    categories: list[Category],
    reason: str | None,
) -> ConfirmResult:
    share = share_repo.get_share_for_update(db, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, share.trip_id, user_id)
    place = _find_or_add_place(db, suggestion)
    candidate = Candidate(
        trip_id=share.trip_id,
        place_id=place.id,
        added_by=user_id,
        categories=list(categories),
        reason=reason,
        status=CandidateStatus.ACTIVE,
    )
    candidate_repo.add_candidate(db, candidate)
    candidate_id = candidate.id
    share.status = ShareStatus.CONFIRMED
    share.candidate_id = candidate_id
    share.fail_reason = None
    source_count = candidate_repo.count_confirmed_sources(db, candidate_id)
    db.commit()
    return ConfirmResult(candidate_id, merged=False, source_count=source_count)


def _find_or_add_place(db: Session, suggestion: PlaceSuggestion) -> Place:
    """같은 장소의 Place가 있으면 그 행을 쓴다(D45)."""
    provider = Provider(suggestion.provider)
    place = candidate_repo.find_place(db, provider, suggestion.provider_place_id)
    if place is not None:
        return place
    place = Place(
        provider=provider,
        provider_place_id=suggestion.provider_place_id,
        name=suggestion.name,
        address=suggestion.address,
        road_address=suggestion.road_address,
        lat=suggestion.lat,
        lng=suggestion.lng,
        category_group_code=suggestion.category_group_code,
        place_url=suggestion.place_url,
    )
    candidate_repo.add_place(db, place)
    return place
