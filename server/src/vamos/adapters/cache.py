"""Q-01의 프로세스 내 24시간 캐시."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from time import monotonic

from vamos.adapters.place_search import PlaceSearchProvider, PlaceSuggestion, SearchRegion
from vamos.core.regions import REGIONS
from vamos.resolver.clue_extractor import ClueCandidates

_TTL_SECONDS = 86_400
_MAX_ENTRIES = 1024
_REGION_CODES = {region: code for code, region in REGIONS.items()}


class TTLCache[K, V]:
    """만료된 항목은 조회에서 제거하고, 용량을 넘으면 가장 덜 최근에 쓴 항목을 버린다."""

    def __init__(self, clock: Callable[[], float] = monotonic, max_entries: int = _MAX_ENTRIES):
        self._clock = clock
        self._max_entries = max_entries
        self._lock = Lock()
        self._entries: OrderedDict[K, tuple[float, V]] = OrderedDict()

    def get(self, key: K) -> V | None:
        with self._lock:
            entry = self._entries.pop(key, None)
            if entry is None or self._clock() >= entry[0]:
                return None
            self._entries[key] = entry
            return entry[1]

    def put(self, key: K, value: V) -> None:
        with self._lock:
            self._entries[key] = (self._clock() + _TTL_SECONDS, value)
            self._entries.move_to_end(key)
            if len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)


@dataclass(frozen=True)
class CachedLinkMetadata:
    meta_title: str | None
    clues: ClueCandidates
    kakao_place_id: str | None


type LinkMetadataCache = TTLCache[str, CachedLinkMetadata]
type PlaceSearchCache = TTLCache[
    tuple[PlaceSearchProvider, str | SearchRegion, str], tuple[PlaceSuggestion, ...]
]


class CachedPlaceSearch:
    """캐시를 허용한 제공자의 성공 결과를 해석·재검색·확정에서 함께 쓴다."""

    def __init__(self, provider: PlaceSearchProvider, cache: PlaceSearchCache) -> None:
        self._provider = provider
        self._cache = cache

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        # 지역 목록 밖의 직접 입력 지역은 이름과 검색 범위로 구분한다(D36, D38).
        key = (
            self._provider,
            _REGION_CODES.get(region) or region,
            " ".join(query.casefold().split()),
        )
        cached = self._cache.get(key)
        if cached is not None:
            return list(cached)
        results = self._provider.search(query, region)
        self._cache.put(key, tuple(results))
        return results
