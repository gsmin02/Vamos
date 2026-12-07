import logging
import threading
from pathlib import Path
from urllib.parse import unquote_plus

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from vamos.adapters import place_search_lifespan
from vamos.adapters.fake_place_search import FAKE_PLACES, FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.adapters.place_search import (
    PlaceSearchError,
    PlaceSearchProvider,
    PlaceSuggestion,
    Rect,
    SearchRegion,
)
from vamos.main import create_app

BUSAN_RECT = Rect(min_lng=128.75, min_lat=34.88, max_lng=129.35, max_lat=35.40)
BUSAN = SearchRegion(name="부산", rect=BUSAN_RECT)
BUSAN_BY_NAME = SearchRegion(name="부산")


def _place(place_id: str, name: str, address: str, lat: float, lng: float) -> PlaceSuggestion:
    return PlaceSuggestion(
        provider_place_id=place_id,
        name=name,
        address=address,
        road_address=None,
        lat=lat,
        lng=lng,
        category_group_code="CE7",
        place_url=None,
    )


HAEUNDAE_CAFE = _place("1", "바모스커피 해운대점", "부산 해운대구 우동 1", 35.16, 129.16)
SEOMYEON_CAFE = _place("2", "바모스커피 서면점", "부산 부산진구 부전동 2", 35.157, 129.059)
HAEUNDAE_GUKBAP = _place("3", "바모스국밥 해운대점", "부산 해운대구 중동 3", 35.163, 129.163)
JEJU_CAFE = _place("4", "바모스커피 제주점", "제주특별자치도 제주시 일도이동 4", 33.5, 126.53)


def test_fake_finds_places_containing_every_query_word_in_list_order() -> None:
    provider: PlaceSearchProvider = FakePlaceSearchProvider(
        [HAEUNDAE_CAFE, HAEUNDAE_GUKBAP, SEOMYEON_CAFE]
    )

    assert provider.search("바모스커피", BUSAN) == [HAEUNDAE_CAFE, SEOMYEON_CAFE]
    assert provider.search("바모스커피 해운대", BUSAN) == [HAEUNDAE_CAFE]
    assert provider.search("해운대구 국밥", BUSAN) == [HAEUNDAE_GUKBAP]


def test_fake_keeps_only_places_inside_region_rect() -> None:
    provider = FakePlaceSearchProvider([JEJU_CAFE, HAEUNDAE_CAFE])

    assert provider.search("바모스커피", BUSAN) == [HAEUNDAE_CAFE]


def test_fake_matches_region_name_when_region_has_no_rect() -> None:
    provider = FakePlaceSearchProvider([JEJU_CAFE, SEOMYEON_CAFE])

    assert provider.search("바모스커피", BUSAN_BY_NAME) == [SEOMYEON_CAFE]


def test_fake_returns_at_most_five_places() -> None:
    places = [
        _place(str(number), f"바모스커피 {number}호점", "부산 해운대구 우동", 35.16, 129.16)
        for number in range(1, 7)
    ]
    provider = FakePlaceSearchProvider(places)

    assert provider.search("바모스커피", BUSAN) == places[:5]


def test_fake_returns_empty_list_without_match() -> None:
    provider = FakePlaceSearchProvider([HAEUNDAE_CAFE])

    assert provider.search("없는 가게", BUSAN) == []


def test_default_fake_finds_sample_place_in_busan() -> None:
    results = FakePlaceSearchProvider().search("바모스커피 해운대점", BUSAN)

    assert [place.name for place in results] == ["바모스커피 해운대점"]


def test_default_fake_places_have_unique_ids() -> None:
    place_ids = [place.provider_place_id for place in FAKE_PLACES]

    assert len(place_ids) == len(set(place_ids))


KAKAO_DOCUMENT = {
    "id": "12345678",
    "place_name": "바모스커피 해운대점",
    "address_name": "부산 해운대구 우동 1",
    "road_address_name": "",
    "y": "35.16",
    "x": "129.16",
    "category_group_code": "CE7",
    "place_url": "https://place.map.kakao.com/12345678",
}


@pytest.mark.parametrize("status", [200, 403])
def test_kakao_request_log_omits_private_values(
    status: int, caplog: pytest.LogCaptureFixture
) -> None:
    query = "비공개 검색어"
    key = "private-test-key"

    def respond(request: httpx2.Request) -> httpx2.Response:
        assert request.url.params["query"] == query
        assert request.url.params["rect"] == "128.75,34.88,129.35,35.4"
        assert request.headers["Authorization"] == f"KakaoAK {key}"
        return httpx2.Response(status, json={"documents": []})

    with (
        caplog.at_level(logging.INFO, logger="httpx2"),
        httpx2.Client(transport=httpx2.MockTransport(respond)) as client,
    ):
        provider = KakaoLocalPlaceSearchProvider(SecretStr(key), client)
        if status == 200:
            assert provider.search(query, BUSAN) == []
        else:
            with pytest.raises(PlaceSearchError, match="Kakao Local request failed"):
                provider.search(query, BUSAN)

    log = unquote_plus(caplog.text)
    assert "GET https://dapi.kakao.com/v2/local/search/keyword.json " in log
    assert f" {status} " in log
    assert query not in log
    assert "128.75,34.88,129.35,35.4" not in log
    assert key not in log


def test_kakao_request_log_omits_query_from_string_url(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("httpx2")
    endpoint = "https://dapi.kakao.com/v2/local/search/keyword.json"
    with httpx2.Client() as client, caplog.at_level(logging.INFO, logger="httpx2"):
        KakaoLocalPlaceSearchProvider(SecretStr("test-key"), client)
        logger.info("HTTP Request: %s %s", "GET", f"{endpoint}?query=private")
    assert f"GET {endpoint}" in caplog.text
    assert "query=private" not in caplog.text


def test_kakao_queries_rect_and_keeps_at_most_five_results() -> None:
    def respond(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "GET"
        assert request.url.scheme == "https"
        assert request.url.host == "dapi.kakao.com"
        assert request.url.path == "/v2/local/search/keyword.json"
        assert request.headers["Authorization"] == "KakaoAK test-key"
        assert dict(request.url.params) == {
            "query": "바모스커피",
            "size": "5",
            "rect": "128.75,34.88,129.35,35.4",
        }
        documents = [KAKAO_DOCUMENT | {"id": str(number)} for number in range(1, 7)]
        return httpx2.Response(200, json={"documents": documents})

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as client:
        provider: PlaceSearchProvider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), client)
        results = provider.search("바모스커피", BUSAN)

    assert [place.provider_place_id for place in results] == ["1", "2", "3", "4", "5"]
    assert results[0] == PlaceSuggestion(
        provider_place_id="1",
        name="바모스커피 해운대점",
        address="부산 해운대구 우동 1",
        road_address=None,
        lat=35.16,
        lng=129.16,
        category_group_code="CE7",
        place_url="https://place.map.kakao.com/12345678",
    )
    assert results[0].model_dump()["category_hint"] == ["CAFE"]


def test_kakao_adds_region_name_without_rect_and_returns_empty_results() -> None:
    def respond(request: httpx2.Request) -> httpx2.Response:
        assert dict(request.url.params) == {"query": "부산 바모스커피", "size": "5"}
        return httpx2.Response(200, json={"documents": []})

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), client)
        assert provider.search("바모스커피", BUSAN_BY_NAME) == []


@pytest.mark.parametrize("body", [b"invalid JSON", b'{"documents":[{}]}'])
def test_kakao_rejects_invalid_response(body: bytes) -> None:
    def respond(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=body)

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), client)
        with pytest.raises(PlaceSearchError, match="Invalid Kakao Local search response"):
            provider.search("바모스커피", BUSAN)


@pytest.mark.parametrize("failure", [None, 429, 500, 503])
@pytest.mark.parametrize("recovers", [False, True])
def test_kakao_retries_transient_failure_once(failure: int | None, recovers: bool) -> None:
    requests: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if recovers and len(requests) == 2:
            return httpx2.Response(200, json={"documents": [KAKAO_DOCUMENT]})
        if failure is None:
            raise httpx2.ReadTimeout("simulated timeout", request=request)
        return httpx2.Response(failure)

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), client)
        if recovers:
            assert len(provider.search("바모스커피", BUSAN)) == 1
        else:
            with pytest.raises(PlaceSearchError, match="Kakao Local request failed"):
                provider.search("바모스커피", BUSAN)

    assert len(requests) == 2
    assert requests[0].url == requests[1].url


@pytest.mark.parametrize("status", [302, 400, 401, 403])
def test_kakao_does_not_retry_other_statuses_or_follow_redirects(status: int) -> None:
    requests: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(status, headers={"Location": "https://example.org/"})

    with httpx2.Client(transport=httpx2.MockTransport(respond), follow_redirects=True) as client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), client)
        with pytest.raises(PlaceSearchError) as raised:
            provider.search("private query", BUSAN)

    assert len(requests) == 1
    assert "private" not in str(raised.value)
    assert "test-key" not in str(raised.value)
    assert raised.value.__context__ is None


@pytest.mark.parametrize(
    ("group_code", "expected"),
    [
        ("FD6", "FOOD"),
        ("CE7", "CAFE"),
        ("AT4", "SIGHT"),
        ("CT1", "CULTURE"),
        ("MT1", "SHOP"),
        ("AD5", "STAY"),
        ("PK6", "ETC"),
        ("", "ETC"),
        (None, "ETC"),
    ],
)
def test_place_suggestion_recommends_category(group_code: str | None, expected: str) -> None:
    suggestion = HAEUNDAE_CAFE.model_copy(update={"category_group_code": group_code})

    assert suggestion.category_hint == [expected]


@pytest.fixture
def place_search_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLACE_SEARCH_PROVIDER", raising=False)
    monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    return monkeypatch


def test_app_starts_with_fake_provider_by_default(place_search_env: pytest.MonkeyPatch) -> None:
    app = create_app()
    with TestClient(app):
        assert isinstance(app.state.place_search_provider, FakePlaceSearchProvider)


def test_app_starts_with_kakao_when_configured(place_search_env: pytest.MonkeyPatch) -> None:
    place_search_env.setenv("PLACE_SEARCH_PROVIDER", "kakao")
    place_search_env.setenv("KAKAO_REST_API_KEY", "test-key")
    app = create_app()
    with TestClient(app):
        assert isinstance(app.state.place_search_provider, KakaoLocalPlaceSearchProvider)


def test_app_opens_and_closes_one_kakao_client(
    place_search_env: pytest.MonkeyPatch,
) -> None:
    client = httpx2.Client()
    timeouts: list[float] = []

    def make_client(*, timeout: float) -> httpx2.Client:
        timeouts.append(timeout)
        return client

    place_search_env.setenv("PLACE_SEARCH_PROVIDER", "kakao")
    place_search_env.setenv("KAKAO_REST_API_KEY", "test-key")
    place_search_env.setattr(place_search_lifespan, "Client", make_client)

    with TestClient(create_app()) as api:
        assert api.get("/health").status_code == 200
        assert not client.is_closed
        assert timeouts == [1.0]

    assert client.is_closed


@pytest.mark.parametrize("key", [None, "", "  "])
def test_app_fails_startup_without_kakao_key(
    place_search_env: pytest.MonkeyPatch, key: str | None
) -> None:
    place_search_env.setenv("PLACE_SEARCH_PROVIDER", "kakao")
    if key is not None:
        place_search_env.setenv("KAKAO_REST_API_KEY", key)

    app = create_app()
    with pytest.raises(RuntimeError, match="KAKAO_REST_API_KEY is required"), TestClient(app):
        pass


def test_app_owns_named_search_pool_and_can_restart(app: FastAPI) -> None:
    with TestClient(app) as first:
        pool = app.state.search_pool
        auth = first.post("/v1/devices").json()
        headers = {"Authorization": f"Bearer {auth['device_token']}"}
        trip = first.post(
            "/v1/trips",
            headers=headers,
            json={
                "name": "부산 여행",
                "region_code": "BUSAN",
                "region_name": "부산",
                "nickname": "서윤",
            },
        ).json()["trip"]
        worker_names: list[str] = []

        class RecordThread(FakePlaceSearchProvider):
            def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
                worker_names.append(threading.current_thread().name)
                return super().search(query, region)

        app.state.place_search_provider = RecordThread()
        share_id = first.post(
            f"/v1/trips/{trip['trip_id']}/shares",
            headers=headers,
            json={
                "client_request_id": "f382fd68-9ca1-4f94-8fbb-48fd37871b9a",
                "text": "바모스커피",
            },
        ).json()["share_id"]
        assert first.post(f"/v1/shares/{share_id}/resolve", headers=headers).status_code == 200
        assert len(worker_names) == 1
        assert worker_names[0].startswith("vamos-place-search")
    with pytest.raises(RuntimeError, match="shutdown"):
        pool.submit(threading.current_thread)

    with TestClient(app) as second:
        assert app.state.search_pool is not pool
        assert second.post(f"/v1/shares/{share_id}/resolve", headers=headers).status_code == 200
