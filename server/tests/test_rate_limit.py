"""Q-01의 사용자별 호출 제한과 외부 호출 경로를 검증한다."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, fields
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.adapters.cache import CachedLinkMetadata, TTLCache
from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.adapters.place_search import PlaceSearchError, PlaceSuggestion, SearchRegion
from vamos.api import shares
from vamos.core.errors import APIError, ErrorCode
from vamos.core.rate_limit import RateLimiter
from vamos.repositories.models import Place, SharedItem
from vamos.resolver.clue_extractor import Clue, select_clues
from vamos.resolver.link_fetcher import FetchFailure, LinkFetchError, LinkMetadata

QUERY = "바모스커피 해운대점"
CONFIRM_BODY = {"query": QUERY, "provider": "KAKAO", "provider_place_id": "fake-1"}
LINK = "https://place.map.kakao.com/123"
DESCRIPTION = "📍바모스커피 해운대점 / 개인적인 여행 후기"
TTL_SECONDS = 86_400


class FakeClock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class CountingPlaceSearch:
    allows_place_persistence = True

    def __init__(self) -> None:
        self.calls = 0
        self._fake = FakePlaceSearchProvider()
        self.fail_next = False

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self.calls += 1
        if self.fail_next:
            self.fail_next = False
            raise PlaceSearchError("검색 실패")
        return self._fake.search(query, region)


class CacheablePlaceSearch(CountingPlaceSearch):
    cacheable = True


class StubLinkFetcher:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_next = False

    def fetch(self, url: str) -> LinkMetadata:
        self.calls.append(url)
        if self.fail_next:
            self.fail_next = False
            raise LinkFetchError(FetchFailure.TIMEOUT)
        return LinkMetadata("여행 후기", DESCRIPTION)


def _share(client: TestClient, trip_id: str, headers: dict[str, str], **fields: str) -> str:
    response = client.post(
        f"/v1/trips/{trip_id}/shares",
        headers=headers,
        json={"client_request_id": str(uuid4()), **fields},
    )
    assert response.status_code == 201
    return str(response.json()["share_id"])


def _trip(client: TestClient, headers: dict[str, str], region_code: str = "BUSAN") -> str:
    response = client.post(
        "/v1/trips",
        headers=headers,
        json={
            "name": "테스트 여행",
            "nickname": "서윤",
            "region_code": region_code,
            "region_name": {"BUSAN": "부산", "SEOUL": "서울"}[region_code],
        },
    )
    assert response.status_code == 201
    return str(response.json()["trip"]["trip_id"])


def _snapshot(db: Session, share_id: str) -> tuple[object, ...]:
    db.expire_all()
    share = db.get_one(SharedItem, UUID(share_id))
    fields = tuple(getattr(share, column.name) for column in SharedItem.__table__.columns)
    db.rollback()
    return fields


def test_resolve_search_confirm_share_one_quota(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
) -> None:
    clock = FakeClock()
    app.state.rate_limiter = RateLimiter(clock=clock)
    provider = CountingPlaceSearch()
    app.state.place_search_provider = provider
    assert client.post(f"/v1/shares/{uuid4()}/resolve").status_code == 401

    for index in range(7):
        share_id = _share(client, trip_id, auth_headers, text=QUERY)
        url = f"/v1/shares/{share_id}"
        assert client.post(f"{url}/resolve", headers=auth_headers).status_code == 200
        search = client.post(f"{url}/search", headers=auth_headers, json={"query": QUERY})
        assert search.status_code == 200
        if index < 6:
            confirm = client.post(f"{url}/confirm", headers=auth_headers, json=CONFIRM_BODY)
            assert confirm.status_code == (201 if index == 0 else 200)

    before = _snapshot(db_session, share_id)
    assert provider.calls == 20
    for endpoint, body in (
        ("confirm", CONFIRM_BODY),
        ("resolve", None),
        ("search", {"query": QUERY}),
    ):
        blocked = client.post(f"{url}/{endpoint}", headers=auth_headers, json=body)
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert blocked.headers["Retry-After"] == "60"
    assert _snapshot(db_session, share_id) == before
    assert provider.calls == 20
    assert client.post(f"{url}/resolve").status_code == 401

    device = client.post("/v1/devices")
    assert device.status_code == 201
    other_headers = {"Authorization": f"Bearer {device.json()['device_token']}"}
    other_id = _share(client, _trip(client, other_headers), other_headers, text=QUERY)
    assert client.post(f"/v1/shares/{other_id}/resolve", headers=other_headers).status_code == 200

    clock.now = 59.5
    blocked = client.post(f"{url}/confirm", headers=auth_headers, json=CONFIRM_BODY)
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "1"
    clock.now = 60
    assert client.post(f"{url}/confirm", headers=auth_headers, json=CONFIRM_BODY).status_code == 200


def test_invalid_and_missing_share_requests_consume_quota(
    app: FastAPI, client: TestClient, auth_headers: dict[str, str]
) -> None:
    app.state.rate_limiter = RateLimiter(clock=FakeClock())
    url = f"/v1/shares/{uuid4()}"
    invalid_requests: tuple[tuple[str, dict[str, str] | None], ...] = (
        (f"{url}/search", {}),
        ("/v1/shares/invalid-uuid/resolve", None),
        (f"{url}/resolve?mode=bogus", None),
    )
    for path, body in invalid_requests:
        assert client.post(path, headers=auth_headers, json=body).status_code == 422
    for _ in range(17):
        assert client.post(f"{url}/resolve", headers=auth_headers).status_code == 404

    for path, body in invalid_requests:
        response = client.post(path, headers=auth_headers, json=body)
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "RATE_LIMITED"
        assert response.headers["Retry-After"] == "60"


def test_rate_limiter_does_not_overadmit_concurrent_requests() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    user_id = uuid4()
    limiter.consume(user_id)
    clock.now = 1

    def try_request(_: int) -> bool:
        try:
            limiter.consume(user_id)
        except APIError as error:
            assert error.code == ErrorCode.RATE_LIMITED
            return False
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(try_request, range(40))) == 19
    clock.now = 60
    assert try_request(0)
    assert not try_request(0)


def test_link_cache_reuses_normalized_url_without_storing_description(
    app: FastAPI, client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    clock = FakeClock()
    cache = TTLCache[str, CachedLinkMetadata](clock=clock)
    app.state.link_metadata_cache = cache
    fetcher = StubLinkFetcher()
    app.dependency_overrides[shares.get_link_fetcher] = lambda: fetcher
    first_url = f"{LINK}?utm_source=first"
    second_url = f"{LINK}?utm_source=second"
    first = _share(client, trip_id, auth_headers, url=first_url, text="📍없는가게")
    second = _share(client, _trip(client, auth_headers), auth_headers, url=second_url)

    def resolve(share_id: str) -> httpx2.Response:
        return client.post(f"/v1/shares/{share_id}/resolve", headers=auth_headers)

    fetcher.fail_next = True
    assert resolve(second).json()["fail_reason"] == "METADATA_UNAVAILABLE"
    miss = resolve(first)
    assert miss.status_code == 200
    assert miss.json()["query"] == QUERY
    clock.now = TTL_SECONDS - 1
    hit = resolve(second)
    assert hit.status_code == 200
    assert hit.json()["clues"] == [{"name": "바모스커피", "branch": "해운대점", "region": None}]
    assert fetcher.calls == [second_url, first_url]
    cached = cache.get(LINK)
    assert cached is not None
    assert {field.name for field in fields(cached)} == {"meta_title", "clues", "kakao_place_id"}
    assert (cached.meta_title, cached.kakao_place_id) == ("여행 후기", "123")
    assert select_clues(cached.clues) == [Clue("바모스커피", "해운대점")]
    assert DESCRIPTION not in str(asdict(cached))
    assert "개인적인 여행 후기" not in str(asdict(cached))
    clock.now = TTL_SECONDS
    assert resolve(second).json() == hit.json()
    assert fetcher.calls == [second_url, first_url, second_url]


def test_place_search_cache_shares_results_between_endpoints(
    app: FastAPI, client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    clock = FakeClock()
    app.state.place_search_cache = TTLCache(clock=clock)
    provider = CacheablePlaceSearch()
    app.state.place_search_provider = provider
    share_id = _share(client, trip_id, auth_headers, text=QUERY)
    url = f"/v1/shares/{share_id}"
    provider.fail_next = True
    assert (
        client.post(f"{url}/search", headers=auth_headers, json={"query": QUERY}).status_code == 503
    )
    assert (
        client.post(f"{url}/resolve", headers=auth_headers).json()["status"] == "NEEDS_CONFIRMATION"
    )

    clock.now = TTL_SECONDS - 1
    variant = QUERY.replace(" ", "  ")
    hit = client.post(f"{url}/search", headers=auth_headers, json={"query": variant})
    assert hit.json()["status"] == "NEEDS_CONFIRMATION"
    assert provider.calls == 2

    other_trip = _trip(client, auth_headers, "SEOUL")
    other_share = _share(client, other_trip, auth_headers, text=QUERY)
    other = client.post(f"/v1/shares/{other_share}/resolve", headers=auth_headers)
    assert other.json()["suggestions"] == []
    assert provider.calls == 3
    assert client.post(f"{url}/confirm", headers=auth_headers, json=CONFIRM_BODY).status_code == 201
    assert provider.calls == 3

    clock.now = TTL_SECONDS
    renewed_share = _share(client, trip_id, auth_headers, text=QUERY)
    assert (
        client.post(f"/v1/shares/{renewed_share}/resolve", headers=auth_headers).status_code == 200
    )
    assert provider.calls == 4


def test_cache_evicts_least_recently_used_entry() -> None:
    cache = TTLCache[str, str](max_entries=2)
    cache.put("first", "1")
    cache.put("second", "2")
    assert cache.get("first") == "1"
    cache.put("third", "3")
    assert cache.get("second") is None
    assert cache.get("first") == "1"
    assert cache.get("third") == "3"


def test_link_cache_preserves_clue_priority_branch_and_per_share_region(
    app: FastAPI, client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    fetcher = StubLinkFetcher()
    app.dependency_overrides[shares.get_link_fetcher] = lambda: fetcher
    for target_trip, region in ((trip_id, "서울"), (_trip(client, auth_headers), "제주")):
        share_id = _share(
            client, target_trip, auth_headers, url=LINK, text=f"{region} #바모스국밥 #바모스커피"
        )
        response = client.post(f"/v1/shares/{share_id}/resolve", headers=auth_headers)
        assert response.status_code == 200
        result = response.json()
        assert result["query"] == QUERY
        assert result["clues"] == [
            {"name": "바모스커피", "branch": "해운대점", "region": region},
            {"name": "바모스국밥", "branch": None, "region": region},
        ]
    assert fetcher.calls == [LINK]


def test_kakao_queries_are_live_and_cannot_save_new_place(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
) -> None:
    requests: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(
            200, json={"documents": [{"id": "123", "place_name": QUERY, "x": 129.16, "y": 35.16}]}
        )

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as http_client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("mock-value"), http_client)
        app.state.place_search_provider = provider
        share_id = _share(client, trip_id, auth_headers, text=QUERY)
        url = f"/v1/shares/{share_id}"
        assert (
            client.post(f"{url}/resolve", headers=auth_headers).json()["status"]
            == "NEEDS_CONFIRMATION"
        )
        assert (
            client.post(f"{url}/search", headers=auth_headers, json={"query": QUERY}).status_code
            == 200
        )
        before = _snapshot(db_session, share_id)
        confirmation = client.post(
            f"{url}/confirm",
            headers=auth_headers,
            json={**CONFIRM_BODY, "provider_place_id": "123"},
        )

    assert len(requests) == 3
    assert confirmation.status_code == 503
    assert confirmation.json()["error"]["code"] == "EXTERNAL_UNAVAILABLE"
    assert db_session.scalar(select(func.count()).select_from(Place)) == 0
    assert _snapshot(db_session, share_id) == before


def _call_events(caplog: pytest.LogCaptureFixture) -> list[dict[str, str]]:
    return [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "uvicorn.error.external_api"
    ]


def test_call_log_contains_only_provider_kind_and_outcome(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="uvicorn.error.external_api")
    fetcher = StubLinkFetcher()
    fetcher.fail_next = True
    provider = CacheablePlaceSearch()
    provider.fail_next = True
    app.dependency_overrides[shares.get_link_fetcher] = lambda: fetcher
    app.state.place_search_provider = provider
    raw_url = "https://example.test/private/link?token=private-marker"
    shared_text = "개인용 공유 문장 원문"
    share_id = _share(client, trip_id, auth_headers, url=raw_url, text=shared_text)
    url = f"/v1/shares/{share_id}"
    for _ in range(3):
        assert client.post(f"{url}/resolve", headers=auth_headers).status_code == 200
    assert (
        client.post(f"{url}/search", headers=auth_headers, json={"query": QUERY}).status_code == 200
    )

    assert _call_events(caplog) == [
        {"provider": "other", "kind": "link_metadata", "outcome": "failure"},
        {"provider": "other", "kind": "link_metadata", "outcome": "success"},
        {"provider": "other", "kind": "place_search", "outcome": "failure"},
        {"provider": "other", "kind": "link_metadata", "outcome": "cache_hit"},
        {"provider": "other", "kind": "place_search", "outcome": "success"},
        {"provider": "other", "kind": "place_search", "outcome": "cache_hit"},
    ]
    for private_value in (raw_url, "private-marker", shared_text, QUERY, DESCRIPTION):
        assert private_value not in caplog.text


def test_kakao_call_log_counts_retry_and_invalid_response(caplog: pytest.LogCaptureFixture) -> None:
    key = "mock-private-key"
    query = "private-query"
    responses = iter(
        (
            httpx2.Response(429),
            httpx2.Response(200, json={"documents": []}),
            httpx2.Response(200, json={"invalid": query}),
        )
    )
    with (
        caplog.at_level(logging.INFO),
        httpx2.Client(transport=httpx2.MockTransport(lambda _: next(responses))) as client,
    ):
        provider = KakaoLocalPlaceSearchProvider(SecretStr(key), client)
        region = SearchRegion("부산")
        assert provider.search(query, region) == []
        with pytest.raises(PlaceSearchError, match="Invalid Kakao Local search response"):
            provider.search(query, region)

    assert _call_events(caplog) == [
        {"provider": "kakao_local", "kind": "place_search", "outcome": "failure"},
        {"provider": "kakao_local", "kind": "place_search", "outcome": "success"},
        {"provider": "kakao_local", "kind": "place_search", "outcome": "failure"},
    ]
    assert query not in caplog.text
    assert key not in caplog.text
