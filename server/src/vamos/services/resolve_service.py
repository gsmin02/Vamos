"""공유 항목의 기본 해석(api.md 7.13).

외부 호출(링크 메타데이터 조회, 장소 검색) 중에는 DB 트랜잭션을 열어 두지 않는다. 권한과 항목을
먼저 읽고 트랜잭션을 끝낸 뒤 외부 호출을 하고, 결과는 항목 행을 잠근 뒤 저장한다.
"""

import re
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from time import monotonic, sleep
from typing import Literal
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from vamos.adapters.cache import (
    CachedLinkMetadata,
    LinkMetadataCache,
    log_external_call,
    record_external_call,
)
from vamos.adapters.place_search import (
    MAX_RESULTS,
    PlaceSearchError,
    PlaceSearchProvider,
    PlaceSuggestion,
    SearchRegion,
)
from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.core.regions import REGIONS
from vamos.repositories import share_repo
from vamos.repositories.models import FailReason, SharedItem, ShareStatus, SourceType, Trip
from vamos.resolver.clue_extractor import Clue, collect_clues, extract_map_share, select_clues
from vamos.resolver.link_fetcher import (
    FakeLinkMetadataFetcher,
    LinkFetchError,
    LinkMetadataFetcher,
    SafeLinkFetcher,
)
from vamos.resolver.source_parser import normalize_url

MAX_QUERY_LENGTH = 100  # 검색어는 1~100자다(D23).
RESOLVE_BUDGET_SECONDS = 5.0  # 기본 해석의 시간 예산(NFR-001)

ResolveMode = Literal["rule", "ai"]

_RESOLVABLE = frozenset(
    {ShareStatus.RECEIVED, ShareStatus.NEEDS_INPUT, ShareStatus.NEEDS_CONFIRMATION}
)
_MAX_SAVE_RETRIES = 3

# 장소 검색을 기다리는 시간을 예산으로 끊기 위한 스레드. 링크 조회의 동시 실행 상한과 같다.
_SEARCH_WORKERS = 16
_SEARCH_POOL = ThreadPoolExecutor(max_workers=_SEARCH_WORKERS)
# 스레드가 모두 쓰이고 있으면 대기열에서 예산을 다 쓰지 않고 바로 실패하게 자리를 센다.
_SEARCH_SLOTS = threading.BoundedSemaphore(_SEARCH_WORKERS)

_PLACE_ID = re.compile("[0-9]+")
_PLACE_PATH = re.compile("/(?:m/)?([0-9]+)/?")  # place.map.kakao.com/{id}, /m/{id}
_LINK_MAP_PATH = re.compile("/link/map/([0-9]+)/?")  # map.kakao.com/link/map/{id}


@dataclass(frozen=True)
class Resolution:
    """해석·재검색 결과(api.md 6.10 ResolveResult)."""

    share_id: UUID
    status: ShareStatus
    source_type: SourceType
    query: str | None
    clues: list[dict[str, str | None]]  # 저장한 단서(api.md 6.8 Clue)
    suggestions: list[PlaceSuggestion]
    fail_reason: FailReason | None


@dataclass(frozen=True)
class _ShareInput:
    """외부 호출에 쓰는 공유 항목의 값. 트랜잭션을 끝낸 뒤에도 쓸 수 있게 미리 읽는다."""

    source_type: SourceType
    source_url: str | None
    normalized_url: str | None
    shared_text: str | None
    region: SearchRegion
    stored_clues: list[Clue]

    @property
    def place_id(self) -> str | None:
        """카카오맵 링크의 장소 ID. 다른 출처는 None이다."""
        if self.source_url is None or self.source_type != SourceType.KAKAO_MAP:
            return None
        return _kakao_place_id(self.source_url)


@dataclass(frozen=True)
class _Outcome:
    query: str | None
    clues: list[Clue] | None  # None이면 저장된 단서를 그대로 둔다(재검색).
    suggestions: list[PlaceSuggestion]
    meta_title: str | None = None
    fail_reason: FailReason | None = None


def resolve_share(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    *,
    place_search: PlaceSearchProvider,
    link_fetcher: LinkMetadataFetcher,
    link_cache: LinkMetadataCache | None = None,
    mode: ResolveMode = "rule",
    clock: Callable[[], float] = monotonic,
    budget_seconds: float = RESOLVE_BUDGET_SECONDS,
) -> Resolution:
    """출처 판별 → 지도 앱 텍스트 해석 → 메타데이터 조회 → 단서 추출 → 지역 범위 검색.

    전체 해석이 시간 예산을 넘기면 결과를 버리고 NEEDS_INPUT(EXTERNAL_TIMEOUT)이다(NFR-001).
    AI 재해석(mode=ai)은 LLM(X-01)이 없으므로 항목을 바꾸지 않고 422 AI_NO_RESULT다(D25).
    """
    deadline = clock() + budget_seconds
    share_input = _read_share(db, share_id, user_id)
    if mode == "ai":
        raise APIError(ErrorCode.AI_NO_RESULT)
    budgeted_search = _BudgetedPlaceSearch(place_search, clock, deadline)
    outcome = _resolve(
        share_input,
        budgeted_search,
        link_fetcher,
        link_cache,
        budget_expired=lambda: clock() >= deadline,
    )
    if clock() > deadline:
        outcome = replace(outcome, suggestions=[], fail_reason=FailReason.EXTERNAL_TIMEOUT)
    # 순위를 매긴 뒤 자른다(api.md 6.10).
    outcome = replace(outcome, suggestions=outcome.suggestions[:MAX_RESULTS])
    return _save(db, share_id, share_input.source_type, outcome)


def search_share(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    query: str,
    *,
    place_search: PlaceSearchProvider,
) -> Resolution:
    """고친 검색어로 여행 지역을 다시 검색한다. 저장된 단서는 바꾸지 않는다(api.md 7.14)."""
    share_input = _read_share(db, share_id, user_id)
    try:
        suggestions = place_search.search(query, share_input.region)
    except PlaceSearchError:
        # 재검색의 외부 장애는 항목을 바꾸지 않고 503으로 알린다(api.md 8.1).
        raise APIError(ErrorCode.EXTERNAL_UNAVAILABLE) from None
    outcome = _Outcome(
        query,
        None,
        _rank(suggestions, place_id=share_input.place_id)[:MAX_RESULTS],
        fail_reason=None if suggestions else FailReason.NO_RESULT,
    )
    return _save(db, share_id, share_input.source_type, outcome)


class _BudgetedPlaceSearch:
    """남은 예산 안에서만 장소 검색을 기다린다. 예산이 끝나면 검색 실패로 본다.

    실행 중인 검색은 취소할 수 없으므로 별도 스레드에서 돌리고 기다리기만 멈춘다. Kakao Local
    요청은 단계마다 1초 제한이 있어 스레드가 오래 남지 않는다(D33).
    """

    def __init__(
        self, provider: PlaceSearchProvider, clock: Callable[[], float], deadline: float
    ) -> None:
        self._provider = provider
        self._clock = clock
        self._deadline = deadline

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            raise PlaceSearchError("Resolve time budget exceeded")
        slots = _SEARCH_SLOTS
        if not slots.acquire(blocking=False):
            raise PlaceSearchError("Place search pool is full")
        try:
            future = _SEARCH_POOL.submit(self._search_and_release, slots, query, region)
        except BaseException:
            slots.release()
            raise
        try:
            return future.result(timeout=remaining)
        except TimeoutError:
            if future.cancel():
                slots.release()  # 실행되지 않은 작업은 자리를 직접 돌려준다.
            raise PlaceSearchError("Resolve time budget exceeded") from None

    def _search_and_release(
        self, slots: threading.BoundedSemaphore, query: str, region: SearchRegion
    ) -> list[PlaceSuggestion]:
        try:
            return self._provider.search(query, region)
        finally:
            slots.release()


def _read_share(db: Session, share_id: UUID, user_id: UUID) -> _ShareInput:
    """권한을 확인하고 해석에 쓸 값을 읽는다. 행은 잠그지 않고 읽기 트랜잭션을 끝낸다."""
    share = db.get(SharedItem, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, share.trip_id, user_id)
    trip = db.get(Trip, share.trip_id)
    if trip is None:
        raise APIError(ErrorCode.NOT_FOUND)
    _require_unresolved(share)
    share_input = _ShareInput(
        source_type=share.source_type,
        source_url=share.source_url,
        normalized_url=share.normalized_url,
        shared_text=share.shared_text,
        region=_search_region(trip),
        stored_clues=[_stored_clue(clue) for clue in share.clues or []],
    )
    db.rollback()
    return share_input


def _stored_clue(clue: dict[str, str | None]) -> Clue:
    """저장된 단서(api.md 6.8 Clue). 상호는 항상 있다."""
    return Clue(str(clue["name"]), clue.get("branch"), clue.get("region"))


def _require_unresolved(share: SharedItem) -> None:
    """확정·버린 항목은 해석·재검색할 수 없다(api.md 8.1)."""
    if share.status not in _RESOLVABLE:
        raise APIError(ErrorCode.INVALID_STATE)


def _search_region(trip: Trip) -> SearchRegion:
    """목록의 지역은 사각 범위로, 직접 입력한 지역은 이름으로 검색한다(D36, D38)."""
    region = REGIONS.get(trip.region_code or "")
    return region if region is not None else SearchRegion(trip.region_name)


def _resolve(
    share_input: _ShareInput,
    place_search: PlaceSearchProvider,
    link_fetcher: LinkMetadataFetcher,
    link_cache: LinkMetadataCache | None,
    budget_expired: Callable[[], bool],
) -> _Outcome:
    text = share_input.shared_text
    url = share_input.source_url
    is_screenshot = share_input.source_type == SourceType.SCREENSHOT
    if is_screenshot and not url and not text and share_input.stored_clues:
        # 글자 인식(X-02)이 남긴 단서는 원본 이미지 없이 다시 만들 수 없어 그대로 쓴다(D27).
        return _search_clues(share_input.stored_clues, share_input.region, place_search)
    if url is None and text is not None and len(text) <= MAX_QUERY_LENGTH:
        # 직접 입력한 장소명은 그대로 검색어다(FR-002, D23).
        return _search([text], [], share_input.region, place_search)

    place_id = share_input.place_id
    map_share = extract_map_share(text) if text and url else None
    if map_share is not None:
        # 지도 앱 공유는 장소명으로 찾고, 공유한 주소와 같은 결과를 앞에 둔다(설계서 10.2, D34).
        clues = [Clue(map_share.name)]
        outcome = _search_clues(clues, share_input.region, place_search)
        ranked = _rank(outcome.suggestions, place_id=place_id, address=map_share.address)
        return replace(outcome, suggestions=ranked)

    meta_title = None
    metadata_unavailable = False
    text_clues = collect_clues([text] if text else [])
    metadata = None
    if url is not None and budget_expired():
        # 항목을 읽는 동안 예산을 다 썼으면 링크를 조회하지 않고 텍스트의 단서만 저장한다.
        metadata_unavailable = True
    elif url is not None:
        try:
            metadata = _link_metadata(
                url, share_input.normalized_url, place_id, link_fetcher, link_cache
            )
        except LinkFetchError:
            # 차단·시간 초과여도 공유 텍스트의 단서로 이어 간다(설계서 15장 API 오류).
            metadata_unavailable = True
    if metadata is None:
        clues = select_clues(text_clues)
    else:
        meta_title = metadata.meta_title
        place_id = metadata.kakao_place_id
        clues = select_clues(text_clues, metadata.clues)
    if not clues:
        reason = FailReason.METADATA_UNAVAILABLE if metadata_unavailable else FailReason.NO_CLUE
        return _Outcome(None, [], [], meta_title, reason)
    outcome = _search_clues(clues, share_input.region, place_search)
    ranked = _rank(outcome.suggestions, place_id=place_id)
    return replace(outcome, suggestions=ranked, meta_title=meta_title)


def _link_metadata(
    url: str,
    normalized_url: str | None,
    place_id: str | None,
    fetcher: LinkMetadataFetcher,
    cache: LinkMetadataCache | None,
) -> CachedLinkMetadata:
    if isinstance(fetcher, SafeLinkFetcher):
        provider = "http"
    elif isinstance(fetcher, FakeLinkMetadataFetcher):
        provider = "fake"
    else:
        provider = "other"
    key = normalized_url or normalize_url(url)
    if cache is not None and (cached := cache.get(key)) is not None:
        log_external_call(provider, "link_metadata", "cache_hit")
        return cached
    with record_external_call(provider, "link_metadata"):
        metadata = fetcher.fetch(url)
    clues = collect_clues(value for value in (metadata.title, metadata.description) if value)
    result = CachedLinkMetadata(metadata.title, clues, place_id)
    if cache is not None:
        cache.put(key, result)
    return result


def _kakao_place_id(url: str) -> str | None:
    """카카오맵 링크의 장소 ID. 장소 페이지 경로, 지도 링크 경로나 itemId 파라미터에서 읽는다.

    단축 링크(kko.to)는 리다이렉트를 따라가야 ID가 보이므로 읽지 않는다(D43).
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").removesuffix(".")
    is_place_page = host == "place.map.kakao.com" or host.endswith(".place.map.kakao.com")
    match = (_PLACE_PATH if is_place_page else _LINK_MAP_PATH).fullmatch(parts.path)
    if match:
        return match.group(1)
    item_ids = parse_qs(parts.query).get("itemId", [])
    return item_ids[0] if item_ids and _PLACE_ID.fullmatch(item_ids[0]) else None


def _search_clues(
    clues: list[Clue], region: SearchRegion, place_search: PlaceSearchProvider
) -> _Outcome:
    return _search([_clue_query(clue) for clue in clues], clues, region, place_search)


def _search(
    queries: list[str],
    clues: list[Clue],
    region: SearchRegion,
    place_search: PlaceSearchProvider,
) -> _Outcome:
    """검색어를 차례로 검색해 처음으로 결과가 나온 검색어와 결과를 돌려준다.

    모든 검색어에 결과가 없으면 첫 검색어와 NO_RESULT다. 장소 검색이 재시도 후에도 실패하면
    그 검색어와 EXTERNAL_TIMEOUT이다(api.md 4장 FailReason).
    """
    for query in queries:
        try:
            suggestions = place_search.search(query, region)
        except PlaceSearchError:
            return _Outcome(query, clues, [], fail_reason=FailReason.EXTERNAL_TIMEOUT)
        if suggestions:
            return _Outcome(query, clues, suggestions)
    return _Outcome(queries[0], clues, [], fail_reason=FailReason.NO_RESULT)


def _clue_query(clue: Clue) -> str:
    """상호와 지점을 이은 검색어. 지역은 검색어와 따로 적용한다(D23)."""
    query = f"{clue.name} {clue.branch}" if clue.branch else clue.name
    return query[:MAX_QUERY_LENGTH].rstrip()


def _rank(
    suggestions: list[PlaceSuggestion], *, place_id: str | None, address: str | None = None
) -> list[PlaceSuggestion]:
    """링크의 장소 ID가 같은 결과를 1순위로, 공유한 주소가 같은 결과를 그다음으로 둔다.

    나머지 순서는 검색 결과를 따른다(api.md 6.10, 설계서 10.2).
    """
    address_key = _compact(address)

    def priority(place: PlaceSuggestion) -> tuple[bool, bool]:
        same_id = place_id is not None and place.provider_place_id == place_id
        same_address = bool(address_key) and address_key in {
            _compact(place.address),
            _compact(place.road_address),
        }
        return not same_id, not same_address

    return sorted(suggestions, key=priority)


def _compact(address: str | None) -> str:
    return "".join((address or "").split())


def _save(db: Session, share_id: UUID, source_type: SourceType, outcome: _Outcome) -> Resolution:
    """결과를 저장한다. SQLite가 잠겨 있으면 되돌린 뒤 최대 3회 다시 시도한다(D41)."""
    retries = 0
    while True:
        try:
            return _save_once(db, share_id, source_type, outcome)
        except OperationalError as error:
            # 읽기 트랜잭션을 되돌려 먼저 쓰기를 시작한 요청이 커밋할 수 있게 한다.
            db.rollback()
            if retries == _MAX_SAVE_RETRIES or not _is_sqlite_busy(error):
                raise
            sleep(0.01 * 2**retries)
            retries += 1


def _is_sqlite_busy(error: OperationalError) -> bool:
    # 확장 오류 코드의 하위 8비트는 기본 결과 코드다.
    code = getattr(error.orig, "sqlite_errorcode", 0)
    return (code & 0xFF) == sqlite3.SQLITE_BUSY


def _save_once(
    db: Session, share_id: UUID, source_type: SourceType, outcome: _Outcome
) -> Resolution:
    """행을 잠근 뒤 최신 상태를 다시 본다. 외부 호출 중 확정·버린 항목은 덮어쓰지 않는다."""
    share = share_repo.get_share_for_update(db, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    _require_unresolved(share)
    status = ShareStatus.NEEDS_CONFIRMATION if outcome.suggestions else ShareStatus.NEEDS_INPUT
    share.status = status
    share.fail_reason = outcome.fail_reason
    if outcome.clues is not None:
        share.clues = [asdict(clue) for clue in outcome.clues]
    if outcome.meta_title is not None:
        share.meta_title = outcome.meta_title
    clues = list(share.clues or [])
    db.commit()
    return Resolution(
        share_id=share_id,
        status=status,
        source_type=source_type,
        query=outcome.query,
        clues=clues,
        suggestions=outcome.suggestions,
        fail_reason=outcome.fail_reason,
    )
