"""Q-01의 프로세스 내 24시간 캐시."""

import json
import logging
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Literal

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.place_search import PlaceSearchProvider, PlaceSuggestion, SearchRegion
from vamos.core.regions import REGIONS
from vamos.resolver.clue_extractor import ClueCandidates

_TTL_SECONDS = 86_400
_MAX_ENTRIES = 1024
_REGION_CODES = {region: code for code, region in REGIONS.items()}
_logger = logging.getLogger("uvicorn.error.external_api")

type CallKind = Literal["link_metadata", "place_search"]
type CallOutcome = Literal["success", "failure", "cache_hit"]


def log_external_call(provider: str, kind: CallKind, outcome: CallOutcome) -> None:
    _logger.info(
        "%s",
        json.dumps({"provider": provider, "kind": kind, "outcome": outcome}, separators=(",", ":")),
    )


@contextmanager
def record_external_call(provider: str, kind: CallKind) -> Iterator[None]:
    """호출 결과를 한 줄로 기록한다. 예외 메시지는 로그에 넘기지 않는다."""
    try:
        yield
    except Exception:
        log_external_call(provider, kind, "failure")
        raise
    else:
        log_external_call(provider, kind, "success")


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

    def __init__(self, provider: PlaceSearchProvider, cache: PlaceSearchCache | None) -> None:
        self._provider = provider
        self._cache = cache
        self._provider_name = "fake" if isinstance(provider, FakePlaceSearchProvider) else "other"

    @property
    def allows_place_persistence(self) -> bool:
        return getattr(self._provider, "allows_place_persistence", False) is True

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        cache = self._cache
        if cache is None:
            with record_external_call(self._provider_name, "place_search"):
                return self._provider.search(query, region)

        # 지역 목록 밖의 직접 입력 지역은 이름과 검색 범위로 구분한다(D36, D38).
        key = (
            self._provider,
            _REGION_CODES.get(region) or region,
            " ".join(query.casefold().split()),
        )
        cached = cache.get(key)
        if cached is not None:
            log_external_call(self._provider_name, "place_search", "cache_hit")
            return list(cached)
        with record_external_call(self._provider_name, "place_search"):
            results = self._provider.search(query, region)
        cache.put(key, tuple(results))
        return results
