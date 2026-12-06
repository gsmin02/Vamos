"""공유 항목의 기본 해석(api.md 7.13).

외부 호출(링크 메타데이터 조회, 장소 검색) 중에는 DB 트랜잭션을 열어 두지 않는다. 권한과 항목을
먼저 읽고 트랜잭션을 끝낸 뒤 외부 호출을 하고, 결과는 항목 행을 잠근 뒤 저장한다.
"""

from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from vamos.adapters.place_search import (
    MAX_RESULTS,
    PlaceSearchProvider,
    PlaceSuggestion,
    SearchRegion,
)
from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.core.regions import REGIONS
from vamos.repositories import share_repo
from vamos.repositories.models import FailReason, SharedItem, ShareStatus, SourceType, Trip
from vamos.resolver.clue_extractor import Clue, extract_clues, extract_map_share
from vamos.resolver.link_fetcher import LinkMetadataFetcher

MAX_QUERY_LENGTH = 100  # 검색어는 1~100자다(D23).


@dataclass(frozen=True)
class Resolution:
    """해석·재검색 결과(api.md 6.10 ResolveResult)."""

    share_id: UUID
    status: ShareStatus
    source_type: SourceType
    query: str | None
    clues: list[Clue]
    suggestions: list[PlaceSuggestion]
    fail_reason: FailReason | None


@dataclass(frozen=True)
class _ShareInput:
    """외부 호출에 쓰는 공유 항목의 값. 트랜잭션을 끝낸 뒤에도 쓸 수 있게 미리 읽는다."""

    source_type: SourceType
    source_url: str | None
    shared_text: str | None
    region: SearchRegion


@dataclass(frozen=True)
class _Outcome:
    query: str | None
    clues: list[Clue]
    suggestions: list[PlaceSuggestion]
    meta_title: str | None = None


def resolve_share(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    *,
    place_search: PlaceSearchProvider,
    link_fetcher: LinkMetadataFetcher,
) -> Resolution:
    """출처 판별 → 지도 앱 텍스트 해석 → 메타데이터 조회 → 단서 추출 → 지역 범위 검색."""
    share_input = _read_share(db, share_id, user_id)
    outcome = _resolve(share_input, place_search, link_fetcher)
    return _save(db, share_id, share_input.source_type, outcome)


def _read_share(db: Session, share_id: UUID, user_id: UUID) -> _ShareInput:
    """권한을 확인하고 해석에 쓸 값을 읽는다. 행은 잠그지 않고 읽기 트랜잭션을 끝낸다."""
    trip_id = share_repo.get_share_trip_id(db, share_id)
    if trip_id is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, trip_id, user_id)
    share = db.get(SharedItem, share_id)
    trip = db.get(Trip, trip_id)
    if share is None or trip is None:
        raise APIError(ErrorCode.NOT_FOUND)
    share_input = _ShareInput(
        source_type=share.source_type,
        source_url=share.source_url,
        shared_text=share.shared_text,
        region=_search_region(trip),
    )
    db.rollback()
    return share_input


def _search_region(trip: Trip) -> SearchRegion:
    """목록의 지역은 사각 범위로, 직접 입력한 지역은 이름으로 검색한다(D36, D38)."""
    region = REGIONS.get(trip.region_code or "")
    return region if region is not None else SearchRegion(trip.region_name)


def _resolve(
    share_input: _ShareInput,
    place_search: PlaceSearchProvider,
    link_fetcher: LinkMetadataFetcher,
) -> _Outcome:
    text = share_input.shared_text
    url = share_input.source_url
    map_share = extract_map_share(text) if text and url else None
    if map_share is not None:
        # 지도 앱 공유는 장소명으로 찾고, 공유한 주소와 같은 결과를 앞에 둔다(설계서 10.2, D34).
        clues = [Clue(map_share.name)]
        query, suggestions = _search_clues(clues, share_input.region, place_search)
        return _Outcome(query, clues, _rank(suggestions, address=map_share.address))

    meta_title = None
    texts = [text] if text else []
    if url is not None:
        metadata = link_fetcher.fetch(url)
        meta_title = metadata.title
        texts += [value for value in (metadata.title, metadata.description) if value]
    clues = extract_clues(texts)
    query, suggestions = _search_clues(clues, share_input.region, place_search)
    return _Outcome(query, clues, suggestions, meta_title)


def _search_clues(
    clues: list[Clue], region: SearchRegion, place_search: PlaceSearchProvider
) -> tuple[str | None, list[PlaceSuggestion]]:
    """단서를 우선순위대로 검색해 처음으로 결과가 나온 검색어와 결과를 돌려준다.

    모든 단서에 결과가 없으면 첫 단서의 검색어와 빈 목록이다.
    """
    queries = [_clue_query(clue) for clue in clues]
    for query in queries:
        suggestions = place_search.search(query, region)[:MAX_RESULTS]
        if suggestions:
            return query, suggestions
    return (queries[0] if queries else None), []


def _clue_query(clue: Clue) -> str:
    """상호와 지점을 이은 검색어. 지역은 검색어와 따로 적용한다(D23)."""
    query = f"{clue.name} {clue.branch}" if clue.branch else clue.name
    return query[:MAX_QUERY_LENGTH]


def _rank(suggestions: list[PlaceSuggestion], *, address: str | None) -> list[PlaceSuggestion]:
    """공유한 주소와 주소가 같은 결과를 앞에 둔다. 나머지 순서는 검색 결과를 따른다."""
    if address is None:
        return suggestions
    key = _compact(address)

    def same_address(place: PlaceSuggestion) -> bool:
        return key in {_compact(place.address), _compact(place.road_address)}

    return sorted(suggestions, key=lambda place: not same_address(place))


def _compact(address: str | None) -> str:
    return "".join((address or "").split())


def _save(db: Session, share_id: UUID, source_type: SourceType, outcome: _Outcome) -> Resolution:
    share = share_repo.get_share_for_update(db, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    status = ShareStatus.NEEDS_CONFIRMATION if outcome.suggestions else ShareStatus.NEEDS_INPUT
    share.status = status
    share.fail_reason = None
    share.clues = [asdict(clue) for clue in outcome.clues]
    if outcome.meta_title is not None:
        share.meta_title = outcome.meta_title
    db.commit()
    return Resolution(
        share_id=share_id,
        status=status,
        source_type=source_type,
        query=outcome.query,
        clues=outcome.clues,
        suggestions=outcome.suggestions,
        fail_reason=None,
    )
