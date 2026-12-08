"""기본 해석과 재검색(S-06) 테스트. 외부 호출은 fake 장소 검색과 가짜 링크 조회로 바꾼다."""

import sqlite3
import threading
from collections.abc import Callable, Sequence
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, delete
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from vamos.adapters.fake_place_search import FAKE_PLACES, FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.adapters.place_search import PlaceSearchError, PlaceSuggestion, SearchRegion
from vamos.api import shares
from vamos.core import permissions
from vamos.core.regions import REGIONS
from vamos.repositories import share_repo
from vamos.repositories.models import (
    Candidate,
    Place,
    Provider,
    Role,
    SharedItem,
    ShareStatus,
    SourceType,
    Trip,
    TripMember,
)
from vamos.resolver.link_fetcher import (
    FetchFailure,
    LinkFetchError,
    LinkMetadata,
    SafeLinkFetcher,
)
from vamos.services import resolve_service

NAVER_BLOG = "https://blog.naver.com/vamos/1"
WEB_LINK = "https://travel.example.com/vamos/1"  # 메타데이터를 조회하는 일반 웹 링크
INSTAGRAM = "https://www.instagram.com/p/XXXXXXXX/"
BUSAN = REGIONS["BUSAN"]


class RecordingPlaceSearch:
    """fake 장소 검색을 감싸 검색어와 지역을 기록한다."""

    allows_place_persistence = False

    def __init__(self, places: Sequence[PlaceSuggestion] = FAKE_PLACES) -> None:
        self._provider = FakePlaceSearchProvider(places)
        self.calls: list[tuple[str, SearchRegion]] = []

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self.calls.append((query, region))
        return self._provider.search(query, region)


class StubLinkFetcher:
    """정해 둔 메타데이터를 돌려주고 조회한 링크를 기록한다."""

    def __init__(self, metadata: LinkMetadata | None = None) -> None:
        self.metadata = metadata or LinkMetadata(title=None)
        self.error: LinkFetchError | None = None
        self.calls: list[str] = []

    def fetch(self, url: str) -> LinkMetadata:
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        return self.metadata


@pytest.fixture
def place_search(app: FastAPI) -> RecordingPlaceSearch:
    provider = RecordingPlaceSearch()
    app.dependency_overrides[shares.get_place_search] = lambda: provider
    return provider


@pytest.fixture
def link_fetcher(app: FastAPI) -> StubLinkFetcher:
    fetcher = StubLinkFetcher()
    app.dependency_overrides[shares.get_link_fetcher] = lambda: fetcher
    return fetcher


def _place(
    place_id: str,
    name: str,
    road_address: str | None = "부산 해운대구 바모스로 11",
    lat: float = 35.1587,
    lng: float = 129.1604,
) -> PlaceSuggestion:
    return PlaceSuggestion(
        provider_place_id=place_id,
        name=name,
        address=None,
        road_address=road_address,
        lat=lat,
        lng=lng,
        category_group_code="CE7",
        place_url=f"https://place.map.kakao.com/{place_id}",
    )


def _use_places(app: FastAPI, places: Sequence[PlaceSuggestion]) -> RecordingPlaceSearch:
    provider = RecordingPlaceSearch(places)
    app.dependency_overrides[shares.get_place_search] = lambda: provider
    return provider


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


def _share(client: TestClient, trip_id: str, headers: dict[str, str], **fields: Any) -> str:
    body = {"client_request_id": str(uuid4()), **fields}
    response = client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=headers)
    assert response.status_code == 201
    return str(response.json()["share_id"])


def _resolve(
    client: TestClient, share_id: str, headers: dict[str, str], **params: str
) -> httpx2.Response:
    return client.post(f"/v1/shares/{share_id}/resolve", params=params, headers=headers)


def _error(response: httpx2.Response) -> tuple[int, str, str | None]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


def _suggestion(place: PlaceSuggestion) -> dict[str, Any]:
    return place.model_dump(mode="json")


def _stored(db_session: Session, share_id: str) -> SharedItem:
    db_session.expire_all()
    share = db_session.get(SharedItem, UUID(share_id))
    assert share is not None
    return share


def _add_member(client: TestClient, db_session: Session, trip_id: str) -> dict[str, str]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname="일행", role=Role.MEMBER)
    )
    db_session.commit()
    return headers


# 1. 기본 해석


def test_resolve_searches_clue_in_trip_region(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 해운대점 {NAVER_BLOG}")

    response = _resolve(client, share_id, auth_headers)

    assert response.status_code == 200
    clue = {"name": "바모스커피", "branch": "해운대점", "region": None}
    assert response.json() == {
        "share_id": share_id,
        "status": "NEEDS_CONFIRMATION",
        "source_type": "NAVER_BLOG",
        "query": "바모스커피 해운대점",
        "clues": [clue],
        "suggestions": [_suggestion(FAKE_PLACES[0])],
        "fail_reason": None,
    }
    assert link_fetcher.calls == []  # 네이버 블로그는 링크를 조회하지 않는다(D51).
    assert place_search.calls == [("바모스커피 해운대점", BUSAN)]
    share = _stored(db_session, share_id)
    assert (share.status, share.clues, share.fail_reason) == (
        ShareStatus.NEEDS_CONFIRMATION,
        [clue],
        None,
    )


def test_resolve_reads_clues_from_link_metadata(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    link_fetcher.metadata = LinkMetadata(title="여행 기록", description="📍바모스 전망대")
    share_id = _share(client, trip_id, auth_headers, url=WEB_LINK)

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["query"]) == ("NEEDS_CONFIRMATION", "바모스 전망대")
    assert body["suggestions"] == [_suggestion(FAKE_PLACES[2])]
    share = _stored(db_session, share_id)
    assert share.meta_title == "여행 기록"
    listed = client.get(f"/v1/trips/{trip_id}/shares", headers=auth_headers).json()["shares"]
    assert listed[0]["meta_title"] == "여행 기록"
    assert listed[0]["clues"] == [{"name": "바모스 전망대", "branch": None, "region": None}]


@pytest.mark.parametrize("url", [INSTAGRAM, NAVER_BLOG, "https://m.blog.naver.com/vamos/1"])
@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        (
            {"text": "📍바모스커피 해운대점"},
            ("NEEDS_CONFIRMATION", "바모스커피 해운대점", None),
        ),
        ({}, ("NEEDS_INPUT", None, "NO_CLUE")),
    ],
    ids=["caption", "link_only"],
)
def test_instagram_and_naver_blog_links_use_only_shared_text(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    fields: dict[str, str],
    expected: tuple[str, str | None, str | None],
    url: str,
) -> None:
    """D51. 인스타그램·네이버 블로그 링크는 메타데이터를 조회하지 않고 공유 텍스트에서만 단서를
    찾는다."""
    link_fetcher.metadata = LinkMetadata(title="여행 기록", description="📍바모스 전망대")
    share_id = _share(client, trip_id, auth_headers, url=url, **fields)

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["query"], body["fail_reason"]) == expected
    assert link_fetcher.calls == []
    assert _stored(db_session, share_id).meta_title is None


def test_resolve_returns_at_most_five_suggestions(
    client: TestClient, app: FastAPI, auth_headers: dict[str, str], trip_id: str
) -> None:
    class ManyResults:
        allows_place_persistence = False

        def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
            return [_place(str(number), f"바모스커피 {number}호점") for number in range(7)]

    app.dependency_overrides[shares.get_place_search] = lambda: ManyResults()
    app.dependency_overrides[shares.get_link_fetcher] = lambda: StubLinkFetcher()
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")

    body = _resolve(client, share_id, auth_headers).json()

    assert [item["provider_place_id"] for item in body["suggestions"]] == list("01234")


@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_place_with_same_id_beyond_fifth_result_comes_first(
    client: TestClient, app: FastAPI, auth_headers: dict[str, str], trip_id: str, endpoint: str
) -> None:
    """결과를 순위대로 정렬한 뒤 5개로 자른다."""

    class ManyResults:
        allows_place_persistence = False

        def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
            return [_place(str(number), f"바모스커피 {number}호점") for number in range(7)]

    app.dependency_overrides[shares.get_place_search] = lambda: ManyResults()
    fetcher = StubLinkFetcher(LinkMetadata(title="바모스커피 해운대점"))
    app.dependency_overrides[shares.get_link_fetcher] = lambda: fetcher
    share_id = _share(client, trip_id, auth_headers, url="https://place.map.kakao.com/6")

    response = _call(endpoint, client, share_id, auth_headers)

    assert [item["provider_place_id"] for item in response.json()["suggestions"]] == list("60123")


def test_resolve_uses_region_name_for_trip_without_region_code(
    client: TestClient,
    auth_headers: dict[str, str],
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    trip = {"name": "남쪽 여행", "region_name": "바모스섬", "nickname": "서윤"}
    response = client.post("/v1/trips", json=trip, headers=auth_headers)
    trip_id = str(response.json()["trip"]["trip_id"])
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")

    _resolve(client, share_id, auth_headers)

    assert place_search.calls == [("바모스커피", SearchRegion("바모스섬"))]


def test_resolve_searches_place_name_of_map_share_without_fetching_link(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
) -> None:
    """지도 앱 공유는 장소명으로 검색하고 공유 주소와 같은 결과를 앞에 둔다(설계서 10.2)."""
    haeundae = _place("1", "바모스커피", road_address="부산 해운대구 바모스로 11")
    suyeong = _place("2", "바모스커피", road_address="부산 수영구 바모스로 44")
    place_search = _use_places(app, [haeundae, suyeong])
    text = "[네이버 지도]\n바모스커피\n부산 수영구  바모스로 44\nhttps://naver.me/abcd"
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert body["source_type"] == "NAVER_MAP"
    assert body["query"] == "바모스커피"
    assert body["clues"] == [{"name": "바모스커피", "branch": None, "region": None}]
    assert body["suggestions"] == [_suggestion(suyeong), _suggestion(haeundae)]
    assert place_search.calls == [("바모스커피", BUSAN)]
    assert link_fetcher.calls == []


def test_resolve_searches_next_clue_when_first_has_no_result(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    text = f"📍없는가게 #바모스국밥 {NAVER_BLOG}"
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert [query for query, _ in place_search.calls] == ["없는가게", "바모스국밥"]
    assert body["query"] == "바모스국밥"
    assert [clue["name"] for clue in body["clues"]] == ["없는가게", "바모스국밥"]
    assert body["suggestions"] == [_suggestion(FAKE_PLACES[1])]


THREE_CLUES = f"📍없는가게 #없는국밥 #없는분식 {NAVER_BLOG}"


def test_resolve_without_result_for_any_clue_returns_first_query(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
) -> None:
    place_search = _use_places(app, [])
    share_id = _share(client, trip_id, auth_headers, text=THREE_CLUES)

    body = _resolve(client, share_id, auth_headers).json()

    assert [query for query, _ in place_search.calls] == ["없는가게", "없는국밥", "없는분식"]
    assert (body["status"], body["query"], body["fail_reason"]) == (
        "NEEDS_INPUT",
        "없는가게",
        "NO_RESULT",
    )
    assert len(body["clues"]) == 3


def test_resolve_stops_at_clue_whose_search_fails(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
) -> None:
    class FailingSecondSearch(RecordingPlaceSearch):
        def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
            self.calls.append((query, region))
            if len(self.calls) == 2:
                raise PlaceSearchError("Kakao Local request failed")
            return []

    place_search = FailingSecondSearch()
    app.dependency_overrides[shares.get_place_search] = lambda: place_search
    share_id = _share(client, trip_id, auth_headers, text=THREE_CLUES)

    body = _resolve(client, share_id, auth_headers).json()

    assert [query for query, _ in place_search.calls] == ["없는가게", "없는국밥"]
    assert (body["status"], body["query"], body["fail_reason"]) == (
        "NEEDS_INPUT",
        "없는국밥",
        "EXTERNAL_TIMEOUT",
    )


def test_resolve_requires_membership(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    outsider_headers, _ = _register_device(client)

    assert _error(_resolve(client, share_id, outsider_headers)) == (403, "NOT_A_MEMBER", None)
    assert _error(_resolve(client, str(uuid4()), auth_headers)) == (404, "NOT_FOUND", None)
    assert _error(_resolve(client, share_id, {})) == (401, "UNAUTHORIZED", None)
    malformed = _resolve(client, "not-a-uuid", auth_headers)
    assert _error(malformed) == (422, "INVALID_INPUT", "share_id")
    assert place_search.calls == []
    assert link_fetcher.calls == []
    assert _stored(db_session, share_id).status == ShareStatus.RECEIVED


def test_member_resolves_share_of_other_member(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    member_headers = _add_member(client, db_session, trip_id)

    response = _resolve(client, share_id, member_headers)

    assert response.json()["status"] == "NEEDS_CONFIRMATION"


def test_resolve_checks_membership_before_locking_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    outsider_headers, _ = _register_device(client)
    locked: list[UUID] = []
    get_share_for_update: Callable[[Session, UUID], SharedItem | None] = (
        share_repo.get_share_for_update
    )

    def record_lock(db: Session, locked_id: UUID) -> SharedItem | None:
        locked.append(locked_id)
        return get_share_for_update(db, locked_id)

    monkeypatch.setattr(share_repo, "get_share_for_update", record_lock)

    assert _error(_resolve(client, share_id, outsider_headers)) == (403, "NOT_A_MEMBER", None)
    assert locked == []
    assert _resolve(client, share_id, auth_headers).status_code == 200
    assert locked == [UUID(share_id)]


# 2. 카카오맵 장소 ID


KAKAO_PLACES = [
    _place("11111111", "바모스커피 해운대점"),
    _place("22222222", "바모스커피 해운대점", road_address="부산 해운대구 바모스로 12"),
    _place("33333333", "바모스커피 해운대점", road_address="부산 해운대구 바모스로 13"),
]


def test_kakao_map_share_puts_place_with_same_id_first(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
) -> None:
    """TC-01. 공유 주소가 같은 결과보다 장소 ID가 같은 결과가 앞이다."""
    _use_places(app, KAKAO_PLACES)
    text = (
        "[카카오맵] 바모스커피 해운대점\n부산 해운대구 바모스로 11\n"
        "https://place.map.kakao.com/22222222"
    )
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert body["source_type"] == "KAKAO_MAP"
    assert body["query"] == "바모스커피 해운대점"
    assert [item["provider_place_id"] for item in body["suggestions"]] == [
        "22222222",
        "11111111",
        "33333333",
    ]


@pytest.mark.parametrize(
    "url",
    [
        "https://place.map.kakao.com/33333333",
        "https://m.place.map.kakao.com/33333333?service=search",
        "https://map.kakao.com/?itemId=33333333",
        "https://place.map.kakao.com/m/33333333",
        "https://place.map.kakao.com/?itemId=33333333",
        "https://map.kakao.com/link/map/33333333",
    ],
)
def test_kakao_map_link_puts_place_with_same_id_first(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
    url: str,
) -> None:
    _use_places(app, KAKAO_PLACES)
    link_fetcher.metadata = LinkMetadata(title="바모스커피 해운대점")
    share_id = _share(client, trip_id, auth_headers, url=url)

    body = _resolve(client, share_id, auth_headers).json()

    assert [item["provider_place_id"] for item in body["suggestions"]] == [
        "33333333",
        "11111111",
        "22222222",
    ]


def test_place_id_of_other_source_does_not_change_order(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
) -> None:
    _use_places(app, KAKAO_PLACES)
    link_fetcher.metadata = LinkMetadata(title="바모스커피 해운대점")
    share_id = _share(client, trip_id, auth_headers, url="https://example.com/33333333")

    body = _resolve(client, share_id, auth_headers).json()

    assert [item["provider_place_id"] for item in body["suggestions"]] == [
        "11111111",
        "22222222",
        "33333333",
    ]


# 3. 검색어 규칙

SENTENCE = "오늘 날씨가 정말 좋아서 산책했어요 "  # 단서가 없는 20자 문장


def test_place_name_without_link_is_query_as_is(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    """FR-002. 직접 입력한 장소명은 단서를 찾지 않고 그대로 검색한다."""
    share_id = _share(client, trip_id, auth_headers, text="  바모스커피 해운대점 ")

    body = _resolve(client, share_id, auth_headers).json()

    assert body["source_type"] == "OTHER"
    assert (body["query"], body["clues"]) == ("바모스커피 해운대점", [])
    assert body["suggestions"] == [_suggestion(FAKE_PLACES[0])]
    assert place_search.calls == [("바모스커피 해운대점", BUSAN)]
    assert link_fetcher.calls == []


def test_text_of_100_characters_without_link_is_query(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    text = SENTENCE * 4 + "바모스커피 해운대점 " + "가" * 9
    assert len(text) == 100
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert body["query"] == text
    assert place_search.calls == [(text, BUSAN)]


def test_text_of_101_characters_without_link_makes_query_from_clue(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    text = SENTENCE * 4 + "📍바모스커피 해운대점 " + "가" * 9
    assert len(text) == 101
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert body["query"] == "바모스커피 해운대점"
    assert body["clues"] == [{"name": "바모스커피", "branch": "해운대점", "region": None}]
    assert body["status"] == "NEEDS_CONFIRMATION"
    assert link_fetcher.calls == []


def test_text_of_101_characters_without_clue_needs_input(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    text = SENTENCE * 5 + "가"
    assert len(text.strip()) == 101
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert body == {
        "share_id": share_id,
        "status": "NEEDS_INPUT",
        "source_type": "OTHER",
        "query": None,
        "clues": [],
        "suggestions": [],
        "fail_reason": "NO_CLUE",
    }
    assert place_search.calls == []
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason) == (ShareStatus.NEEDS_INPUT, "NO_CLUE")


def test_query_from_long_clue_is_cut_to_100_characters(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍{'바' * 120} {NAVER_BLOG}")

    body = _resolve(client, share_id, auth_headers).json()

    assert body["query"] == "바" * 100
    assert place_search.calls == [("바" * 100, BUSAN)]


def test_query_cut_at_space_does_not_end_with_space(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    """99자 상호와 지점을 이으면 100번째 글자가 공백이다. 재검색 규칙처럼 끝 공백을 지운다."""
    share_id = _share(client, trip_id, auth_headers, text=f"📍{'바' * 99} 해운대점 {NAVER_BLOG}")

    body = _resolve(client, share_id, auth_headers).json()

    assert body["clues"] == [{"name": "바" * 99, "branch": "해운대점", "region": None}]
    assert body["query"] == "바" * 99
    assert place_search.calls == [("바" * 99, BUSAN)]


# 4. 메타데이터 없이 이어 가기


def _fail_metadata(app: FastAPI, link_fetcher: StubLinkFetcher, failure: str) -> None:
    """메타데이터 3초 초과, 또는 실제 조회기로 내부 주소 링크를 차단한다(TC-12, TC-18)."""
    if failure == "timeout":
        link_fetcher.error = LinkFetchError(FetchFailure.TIMEOUT)
    else:
        app.dependency_overrides[shares.get_link_fetcher] = lambda: SafeLinkFetcher()


METADATA_FAILURES = [
    ("timeout", WEB_LINK),
    ("internal", "http://127.0.0.1/admin"),
    ("internal", "http://169.254.169.254/latest/meta-data/"),
]


@pytest.mark.parametrize(("failure", "url"), METADATA_FAILURES)
def test_resolve_continues_with_text_clue_without_metadata(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    failure: str,
    url: str,
) -> None:
    _fail_metadata(app, link_fetcher, failure)
    share_id = _share(client, trip_id, auth_headers, url=url, text="📍바모스커피 해운대점")

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["query"]) == ("NEEDS_CONFIRMATION", "바모스커피 해운대점")
    assert body["suggestions"] == [_suggestion(FAKE_PLACES[0])]


def test_map_share_text_finds_place_when_metadata_times_out(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    """TC-12. 지도 앱 공유 텍스트에 상호가 있으면 메타데이터 없이 결과를 준다."""
    link_fetcher.error = LinkFetchError(FetchFailure.TIMEOUT)
    text = "[네이버 지도]\n바모스커피 해운대점\nhttps://naver.me/abcd"
    share_id = _share(client, trip_id, auth_headers, text=text)

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["query"]) == ("NEEDS_CONFIRMATION", "바모스커피 해운대점")
    assert body["suggestions"] == [_suggestion(FAKE_PLACES[0])]
    assert link_fetcher.calls == []  # 지도 앱 공유는 메타데이터를 조회하지 않는다.


@pytest.mark.parametrize(("failure", "url"), METADATA_FAILURES)
def test_resolve_without_metadata_and_text_clue_needs_input(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    failure: str,
    url: str,
) -> None:
    """TC-12, TC-18. 공유 항목은 남고 NEEDS_INPUT(METADATA_UNAVAILABLE)이다."""
    _fail_metadata(app, link_fetcher, failure)
    share_id = _share(client, trip_id, auth_headers, url=url, text="여기 가 보자")

    response = _resolve(client, share_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "share_id": share_id,
        "status": "NEEDS_INPUT",
        "source_type": "OTHER",
        "query": None,
        "clues": [],
        "suggestions": [],
        "fail_reason": "METADATA_UNAVAILABLE",
    }
    assert place_search.calls == []
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason, share.source_url) == (
        ShareStatus.NEEDS_INPUT,
        "METADATA_UNAVAILABLE",
        url,
    )


# 5. 장소를 찾지 못한 해석


def test_resolve_with_metadata_but_without_clue_needs_input(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    link_fetcher.metadata = LinkMetadata(title="Instagram", description="오늘의 기록")
    share_id = _share(client, trip_id, auth_headers, url=NAVER_BLOG)

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["fail_reason"], body["query"]) == (
        "NEEDS_INPUT",
        "NO_CLUE",
        None,
    )
    assert place_search.calls == []


@pytest.mark.parametrize(
    ("fields", "query", "clues"),
    [
        ({"text": "없는가게 본점"}, "없는가게 본점", []),
        (
            {"text": f"📍없는가게 본점 {NAVER_BLOG}"},
            "없는가게 본점",
            [{"name": "없는가게", "branch": "본점", "region": None}],
        ),
    ],
)
def test_resolve_without_result_needs_input(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    fields: dict[str, str],
    query: str,
    clues: list[dict[str, str | None]],
) -> None:
    share_id = _share(client, trip_id, auth_headers, **fields)

    body = _resolve(client, share_id, auth_headers).json()

    assert body == {
        "share_id": share_id,
        "status": "NEEDS_INPUT",
        "source_type": "OTHER" if not clues else "NAVER_BLOG",
        "query": query,
        "clues": clues,
        "suggestions": [],
        "fail_reason": "NO_RESULT",
    }
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason, share.clues) == (
        ShareStatus.NEEDS_INPUT,
        "NO_RESULT",
        clues,
    )


def _kakao_failure(failure: str) -> Callable[[httpx2.Request], httpx2.Response]:
    def respond(request: httpx2.Request) -> httpx2.Response:
        if failure == "timeout":
            raise httpx2.ReadTimeout("timed out", request=request)
        return httpx2.Response(429 if failure == "429" else 503)

    return respond


@pytest.mark.parametrize("failure", ["429", "timeout", "503"])
def test_place_search_failure_needs_input_and_keeps_share(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    link_fetcher: StubLinkFetcher,
    failure: str,
) -> None:
    """TC-13. Kakao Local이 재시도 후에도 실패하면 NEEDS_INPUT(EXTERNAL_TIMEOUT)이다."""
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 해운대점 {NAVER_BLOG}")
    transport = httpx2.MockTransport(_kakao_failure(failure))
    with httpx2.Client(transport=transport) as kakao_client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), kakao_client)
        app.dependency_overrides[shares.get_place_search] = lambda: provider
        response = _resolve(client, share_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "share_id": share_id,
        "status": "NEEDS_INPUT",
        "source_type": "NAVER_BLOG",
        "query": "바모스커피 해운대점",
        "clues": [{"name": "바모스커피", "branch": "해운대점", "region": None}],
        "suggestions": [],
        "fail_reason": "EXTERNAL_TIMEOUT",
    }
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason) == (ShareStatus.NEEDS_INPUT, "EXTERNAL_TIMEOUT")


def test_resolve_screenshot_searches_stored_clues(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    """X-02가 단서만 남긴 스크린샷은 저장된 단서로 검색하고 단서를 지우지 않는다(D27)."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    clue = {"name": "바모스커피", "branch": "해운대점", "region": None}
    share = _stored(db_session, share_id)
    share.source_type = SourceType.SCREENSHOT
    share.shared_text = None
    share.status = ShareStatus.NEEDS_INPUT
    share.clues = [clue]
    db_session.commit()

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["query"], body["clues"]) == (
        "NEEDS_CONFIRMATION",
        "바모스커피 해운대점",
        [clue],
    )
    assert place_search.calls == [("바모스커피 해운대점", BUSAN)]
    assert link_fetcher.calls == []
    assert _stored(db_session, share_id).clues == [clue]


def test_resolve_again_replaces_previous_result(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    link_fetcher: StubLinkFetcher,
) -> None:
    """NEEDS_INPUT에서 다시 해석해 찾으면 NEEDS_CONFIRMATION이 되고 fail_reason이 지워진다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    _use_places(app, [])
    assert _resolve(client, share_id, auth_headers).json()["fail_reason"] == "NO_RESULT"

    _use_places(app, FAKE_PLACES)
    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["fail_reason"]) == ("NEEDS_CONFIRMATION", None)
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason) == (ShareStatus.NEEDS_CONFIRMATION, None)


# 6. 해석 시간 예산


class FakeClock:
    """테스트가 직접 시간을 넘기는 단조 시계."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class SlowPlaceSearch(RecordingPlaceSearch):
    """검색할 때마다 시계를 정해 둔 초만큼 넘긴다."""

    def __init__(self, clock: FakeClock, seconds: float) -> None:
        super().__init__()
        self._clock = clock
        self._seconds = seconds

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self._clock.now += self._seconds
        return super().search(query, region)


@pytest.fixture
def clock(app: FastAPI) -> FakeClock:
    fake = FakeClock()
    app.dependency_overrides[shares.get_resolve_clock] = lambda: fake
    return fake


@pytest.mark.parametrize(
    ("seconds", "status"), [(5.0, "NEEDS_CONFIRMATION"), (5.01, "NEEDS_INPUT")]
)
def test_resolve_over_five_seconds_needs_input(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    link_fetcher: StubLinkFetcher,
    clock: FakeClock,
    seconds: float,
    status: str,
) -> None:
    """NFR-001. 결과를 얻어도 예산을 넘기면 결과를 버리고 NEEDS_INPUT(EXTERNAL_TIMEOUT)이다."""
    app.dependency_overrides[shares.get_place_search] = lambda: SlowPlaceSearch(clock, seconds)
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 해운대점 {NAVER_BLOG}")

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["query"]) == (status, "바모스커피 해운대점")
    if status == "NEEDS_INPUT":
        assert (body["suggestions"], body["fail_reason"]) == ([], "EXTERNAL_TIMEOUT")
        share = _stored(db_session, share_id)
        assert (share.status, share.fail_reason) == (ShareStatus.NEEDS_INPUT, "EXTERNAL_TIMEOUT")


def test_resolve_does_not_search_after_metadata_used_budget(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    clock: FakeClock,
) -> None:
    class SlowFetcher(StubLinkFetcher):
        def fetch(self, url: str) -> LinkMetadata:
            clock.now += 5.0
            return super().fetch(url)

    fetcher = SlowFetcher(LinkMetadata(title="📍바모스커피 해운대점"))
    app.dependency_overrides[shares.get_link_fetcher] = lambda: fetcher
    share_id = _share(client, trip_id, auth_headers, url=WEB_LINK)

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["fail_reason"]) == ("NEEDS_INPUT", "EXTERNAL_TIMEOUT")
    assert body["clues"] == [{"name": "바모스커피", "branch": "해운대점", "region": None}]
    assert place_search.calls == []


def test_resolve_does_not_fetch_link_after_reading_share_used_budget(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    clock: FakeClock,
) -> None:
    """DB 읽기가 예산을 다 쓰면 링크를 조회하지 않고 EXTERNAL_TIMEOUT이다."""
    share_id = _share(client, trip_id, auth_headers, url=NAVER_BLOG, text="📍바모스커피 해운대점")
    require_trip_member = permissions.require_trip_member

    def slow_membership_check(db: Session, trip: UUID, user: UUID) -> Any:
        clock.now += 5.01
        return require_trip_member(db, trip, user)

    monkeypatch.setattr(resolve_service, "require_trip_member", slow_membership_check)

    body = _resolve(client, share_id, auth_headers).json()

    assert (body["status"], body["fail_reason"]) == ("NEEDS_INPUT", "EXTERNAL_TIMEOUT")
    assert body["clues"] == [{"name": "바모스커피", "branch": "해운대점", "region": None}]
    assert (link_fetcher.calls, place_search.calls) == ([], [])


def test_resolve_stops_waiting_for_place_search_at_budget(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    """응답하지 않는 장소 검색을 예산이 끝날 때 끊는다. 실제 5초를 기다리지 않게 예산을 줄인다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    user_id = _stored(db_session, share_id).shared_by
    db_session.rollback()
    release = threading.Event()

    class HangingPlaceSearch:
        allows_place_persistence = False

        def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
            release.wait(timeout=10)
            return list(FAKE_PLACES[:1])

    started = monotonic()
    try:
        resolution = resolve_service.resolve_share(
            db_session,
            UUID(share_id),
            user_id,
            place_search=HangingPlaceSearch(),
            link_fetcher=StubLinkFetcher(),
            budget_seconds=0.1,
        )
    finally:
        release.set()

    assert monotonic() - started < 2
    assert (resolution.status, resolution.fail_reason) == (
        ShareStatus.NEEDS_INPUT,
        "EXTERNAL_TIMEOUT",
    )
    assert _stored(db_session, share_id).fail_reason == "EXTERNAL_TIMEOUT"


def test_resolve_does_not_wait_when_search_pool_is_full(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """검색 스레드가 모두 쓰이고 있으면 예산만큼 기다리지 않고 바로 EXTERNAL_TIMEOUT이다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    user_id = _stored(db_session, share_id).shared_by
    db_session.rollback()
    full = threading.BoundedSemaphore(1)
    full.acquire()
    pool = app.state.search_pool
    monkeypatch.setattr(pool, "slots", full)
    provider = RecordingPlaceSearch()

    started = monotonic()
    resolution = resolve_service.resolve_share(
        db_session,
        UUID(share_id),
        user_id,
        place_search=provider,
        link_fetcher=StubLinkFetcher(),
        budget_seconds=5.0,
        search_pool=pool,
    )

    assert monotonic() - started < 1
    assert (resolution.status, resolution.fail_reason) == (
        ShareStatus.NEEDS_INPUT,
        "EXTERNAL_TIMEOUT",
    )
    assert provider.calls == []


def test_search_slot_is_released_after_search(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    """검색이 끝나면 스레드 자리를 돌려줘 다음 해석이 검색할 수 있다."""
    monkeypatch.setattr(app.state.search_pool, "slots", threading.BoundedSemaphore(1))
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")

    for _ in range(2):
        assert _resolve(client, share_id, auth_headers).json()["status"] == "NEEDS_CONFIRMATION"

    assert len(place_search.calls) == 2


# 7. LLM이 없을 때의 AI 재해석


def _snapshot(db_session: Session, share_id: str) -> tuple[Any, ...]:
    share = _stored(db_session, share_id)
    return share.status, share.clues, share.fail_reason, share.meta_title, share.updated_at


@pytest.mark.parametrize(
    "text", [f"📍바모스커피 해운대점 {NAVER_BLOG}", f"📍없는가게 {NAVER_BLOG}"]
)
def test_ai_mode_without_llm_keeps_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    text: str,
) -> None:
    """FR-007, D25. 규칙 기반 결과의 상태·단서·fail_reason을 그대로 둔다."""
    share_id = _share(client, trip_id, auth_headers, text=text)
    assert _resolve(client, share_id, auth_headers, mode="rule").status_code == 200
    before = _snapshot(db_session, share_id)
    place_search.calls.clear()
    link_fetcher.calls.clear()

    response = _resolve(client, share_id, auth_headers, mode="ai")

    assert _error(response) == (422, "AI_NO_RESULT", None)
    assert response.json()["error"]["message"] == "AI도 찾지 못했어요. 직접 검색해 주세요."
    assert _snapshot(db_session, share_id) == before
    assert (place_search.calls, link_fetcher.calls) == ([], [])


def test_ai_mode_checks_membership_first(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")
    outsider_headers, _ = _register_device(client)

    response = _resolve(client, share_id, outsider_headers, mode="ai")

    assert _error(response) == (403, "NOT_A_MEMBER", None)


@pytest.mark.parametrize("mode", ["AI", "llm", ""])
def test_resolve_rejects_unknown_mode(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    mode: str,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")

    response = _resolve(client, share_id, auth_headers, mode=mode)

    assert _error(response) == (422, "INVALID_INPUT", "mode")
    assert place_search.calls == []


# 8. 재검색


def _search(
    client: TestClient, share_id: str, headers: dict[str, str], body: Any
) -> httpx2.Response:
    return client.post(f"/v1/shares/{share_id}/search", json=body, headers=headers)


def test_search_with_edited_query(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍없는가게 본점 {NAVER_BLOG}")
    resolved = _resolve(client, share_id, auth_headers).json()
    assert resolved["fail_reason"] == "NO_RESULT"
    place_search.calls.clear()
    link_fetcher.calls.clear()

    response = _search(client, share_id, auth_headers, {"query": " 바모스국밥 "})

    assert response.status_code == 200
    assert response.json() == {
        "share_id": share_id,
        "status": "NEEDS_CONFIRMATION",
        "source_type": "NAVER_BLOG",
        "query": "바모스국밥",
        "clues": resolved["clues"],
        "suggestions": [_suggestion(FAKE_PLACES[1])],
        "fail_reason": None,
    }
    assert place_search.calls == [("바모스국밥", BUSAN)]
    assert link_fetcher.calls == []
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason, share.clues) == (
        ShareStatus.NEEDS_CONFIRMATION,
        None,
        resolved["clues"],
    )


def test_search_without_result_needs_input(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    assert _resolve(client, share_id, auth_headers).json()["status"] == "NEEDS_CONFIRMATION"

    body = _search(client, share_id, auth_headers, {"query": "없는가게"}).json()

    assert body == {
        "share_id": share_id,
        "status": "NEEDS_INPUT",
        "source_type": "OTHER",
        "query": "없는가게",
        "clues": [],
        "suggestions": [],
        "fail_reason": "NO_RESULT",
    }
    share = _stored(db_session, share_id)
    assert (share.status, share.fail_reason) == (ShareStatus.NEEDS_INPUT, "NO_RESULT")


def test_search_received_share_before_resolve(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=NAVER_BLOG)

    body = _search(client, share_id, auth_headers, {"query": "바모스 전망대"}).json()

    assert (body["status"], body["clues"]) == ("NEEDS_CONFIRMATION", [])
    assert body["suggestions"] == [_suggestion(FAKE_PLACES[2])]


def test_search_puts_place_of_kakao_map_link_first(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    link_fetcher: StubLinkFetcher,
) -> None:
    _use_places(app, KAKAO_PLACES)
    share_id = _share(client, trip_id, auth_headers, url="https://place.map.kakao.com/33333333")

    body = _search(client, share_id, auth_headers, {"query": "바모스커피"}).json()

    assert body["suggestions"][0]["provider_place_id"] == "33333333"


@pytest.mark.parametrize("query", ["가", "가" * 100])
def test_search_accepts_query_of_1_to_100_characters(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    query: str,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")

    response = _search(client, share_id, auth_headers, {"query": query})

    assert response.status_code == 200
    assert place_search.calls == [(query, BUSAN)]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"query": None},
        {"query": ""},
        {"query": "   "},
        {"query": "가" * 101},
        {"query": 1},
        {"query": "바모스\x00커피"},
    ],
)
def test_search_rejects_invalid_query(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    body: dict[str, Any],
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")

    response = _search(client, share_id, auth_headers, body)

    assert _error(response) == (422, "INVALID_INPUT", "query")
    assert place_search.calls == []
    assert _stored(db_session, share_id).status == ShareStatus.RECEIVED


def test_search_requires_membership(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")
    outsider_headers, _ = _register_device(client)
    body = {"query": "바모스커피"}

    assert _error(_search(client, share_id, outsider_headers, body)) == (
        403,
        "NOT_A_MEMBER",
        None,
    )
    assert _error(_search(client, str(uuid4()), auth_headers, body)) == (404, "NOT_FOUND", None)
    assert _error(_search(client, share_id, {}, body)) == (401, "UNAUTHORIZED", None)
    assert place_search.calls == []
    assert _stored(db_session, share_id).status == ShareStatus.RECEIVED


# 9. 재검색 외부 장애, 확정·버린 항목, 동시 요청


def _confirm(db_session: Session, trip_id: str, share_id: str) -> UUID:
    """S-07의 확정을 흉내 낸다. 후보를 만들고 공유 항목을 CONFIRMED로 바꾼다."""
    trip = db_session.get(Trip, UUID(trip_id))
    assert trip is not None
    place = Place(
        provider=Provider.KAKAO, provider_place_id="fake-1", name="바모스커피", lat=35.1, lng=129.1
    )
    db_session.add(place)
    db_session.flush()
    candidate = Candidate(
        trip_id=trip.id, place_id=place.id, added_by=trip.host_user_id, categories=["CAFE"]
    )
    db_session.add(candidate)
    db_session.flush()
    candidate_id = candidate.id
    share = db_session.get(SharedItem, UUID(share_id))
    assert share is not None
    share.status = ShareStatus.CONFIRMED
    share.candidate_id = candidate_id
    db_session.commit()
    return candidate_id


def _discard(client: TestClient, share_id: str, headers: dict[str, str]) -> None:
    response = client.post(f"/v1/shares/{share_id}/discard", headers=headers)
    assert response.status_code == 200


def _call(
    endpoint: str, client: TestClient, share_id: str, headers: dict[str, str]
) -> httpx2.Response:
    if endpoint == "resolve":
        return _resolve(client, share_id, headers)
    if endpoint == "resolve_ai":
        return _resolve(client, share_id, headers, mode="ai")
    return _search(client, share_id, headers, {"query": "바모스커피"})


@pytest.mark.parametrize("endpoint", ["resolve", "resolve_ai", "search"])
@pytest.mark.parametrize("status", [ShareStatus.CONFIRMED, ShareStatus.DISCARDED])
def test_confirmed_or_discarded_share_is_invalid_state(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
    status: ShareStatus,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    if status == ShareStatus.CONFIRMED:
        _confirm(db_session, trip_id, share_id)
    else:
        _discard(client, share_id, auth_headers)
    before = _snapshot(db_session, share_id)

    response = _call(endpoint, client, share_id, auth_headers)

    assert _error(response) == (409, "INVALID_STATE", None)
    assert _snapshot(db_session, share_id) == before
    assert (place_search.calls, link_fetcher.calls) == ([], [])


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("no_token_and_unknown_mode", (401, "UNAUTHORIZED", None)),
        ("outsider_and_unknown_mode", (422, "INVALID_INPUT", "mode")),
        ("outsider_and_empty_search", (422, "INVALID_INPUT", "query")),
        ("missing_share_and_ai_mode", (404, "NOT_FOUND", None)),
        ("outsider_and_confirmed_share", (403, "NOT_A_MEMBER", None)),
        ("confirmed_share_and_ai_mode", (409, "INVALID_STATE", None)),
    ],
)
def test_overlapping_errors_follow_check_order(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    case: str,
    expected: tuple[int, str, str | None],
) -> None:
    """인증 → 형식 → 항목 → 멤버 → 상태 → mode=ai 순서로 검사해 앞 단계의 오류를 준다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")
    outsider_headers, _ = _register_device(client)
    if "confirmed" in case:
        _confirm(db_session, trip_id, share_id)
    requests: dict[str, Callable[[], httpx2.Response]] = {
        "no_token_and_unknown_mode": lambda: _resolve(client, share_id, {}, mode="llm"),
        "outsider_and_unknown_mode": lambda: _resolve(
            client, share_id, outsider_headers, mode="llm"
        ),
        "outsider_and_empty_search": lambda: _search(client, share_id, outsider_headers, {}),
        "missing_share_and_ai_mode": lambda: _resolve(
            client, str(uuid4()), auth_headers, mode="ai"
        ),
        "outsider_and_confirmed_share": lambda: _resolve(client, share_id, outsider_headers),
        "confirmed_share_and_ai_mode": lambda: _resolve(client, share_id, auth_headers, mode="ai"),
    }

    assert _error(requests[case]()) == expected
    assert (place_search.calls, link_fetcher.calls) == ([], [])


@pytest.mark.parametrize("failure", ["error", "429"])
def test_search_failure_is_unavailable_and_keeps_share(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    link_fetcher: StubLinkFetcher,
    place_search: RecordingPlaceSearch,
    failure: str,
) -> None:
    """12.4. 재검색의 외부 장애는 503이고 상태·단서·fail_reason을 바꾸지 않는다."""
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 해운대점 {NAVER_BLOG}")
    assert _resolve(client, share_id, auth_headers).json()["status"] == "NEEDS_CONFIRMATION"
    before = _snapshot(db_session, share_id)

    class FailingPlaceSearch:
        allows_place_persistence = False

        def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
            raise PlaceSearchError("Kakao Local request failed")

    with httpx2.Client(transport=httpx2.MockTransport(_kakao_failure("429"))) as kakao_client:
        provider = (
            FailingPlaceSearch()
            if failure == "error"
            else KakaoLocalPlaceSearchProvider(SecretStr("test-key"), kakao_client)
        )
        app.dependency_overrides[shares.get_place_search] = lambda: provider
        response = _search(client, share_id, auth_headers, {"query": "바모스국밥"})

    assert _error(response) == (503, "EXTERNAL_UNAVAILABLE", None)
    assert _snapshot(db_session, share_id) == before


class DuringSearch(RecordingPlaceSearch):
    """검색하는 동안 다른 요청이 같은 항목을 처리하게 한다."""

    def __init__(self, action: Callable[[], None]) -> None:
        super().__init__()
        self._action = action

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self._action()
        return super().search(query, region)


@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_share_discarded_during_external_call_is_not_overwritten(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
) -> None:
    """외부 호출 중에는 행을 잠그지 않아 버리기가 기다리지 않고, 저장 전 상태를 다시 본다."""
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    member_headers = _add_member(client, db_session, trip_id)
    provider = DuringSearch(lambda: _discard(client, share_id, member_headers))
    app.dependency_overrides[shares.get_place_search] = lambda: provider

    response = _call(endpoint, client, share_id, auth_headers)

    assert _error(response) == (409, "INVALID_STATE", None)
    share = _stored(db_session, share_id)
    assert (share.status, share.clues, share.fail_reason) == (ShareStatus.DISCARDED, None, None)


@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_share_confirmed_during_external_call_is_not_overwritten(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    db_engine: Engine,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    candidate_ids: list[UUID] = []

    def confirm_in_other_session() -> None:
        with Session(db_engine) as other:
            candidate_ids.append(_confirm(other, trip_id, share_id))

    provider = DuringSearch(confirm_in_other_session)
    app.dependency_overrides[shares.get_place_search] = lambda: provider

    response = _call(endpoint, client, share_id, auth_headers)

    assert _error(response) == (409, "INVALID_STATE", None)
    share = _stored(db_session, share_id)
    assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, candidate_ids[0])


def test_search_checks_membership_before_locking_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="바모스커피")
    outsider_headers, _ = _register_device(client)
    locked: list[UUID] = []
    get_share_for_update = share_repo.get_share_for_update

    def record_lock(db: Session, locked_id: UUID) -> SharedItem | None:
        locked.append(locked_id)
        return get_share_for_update(db, locked_id)

    monkeypatch.setattr(share_repo, "get_share_for_update", record_lock)
    body = {"query": "바모스커피"}

    assert _error(_search(client, share_id, outsider_headers, body))[1] == "NOT_A_MEMBER"
    assert locked == []
    assert _search(client, share_id, auth_headers, body).status_code == 200
    assert locked == [UUID(share_id)]


def _sqlite_busy() -> OperationalError:
    error = sqlite3.OperationalError("database is locked")
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
    return OperationalError("SELECT", {}, error)


@pytest.mark.parametrize(("busy_count", "status_code"), [(3, 200), (4, 500)])
@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_save_retries_when_sqlite_is_busy(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
    busy_count: int,
    status_code: int,
) -> None:
    """D41과 같게 SQLITE_BUSY는 되돌린 뒤 최대 3회 다시 시도한다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    get_share_for_update = share_repo.get_share_for_update
    attempts = 0

    def busy_then_lock(db: Session, locked_id: UUID) -> SharedItem | None:
        nonlocal attempts
        attempts += 1
        if attempts <= busy_count:
            raise _sqlite_busy()
        return get_share_for_update(db, locked_id)

    monkeypatch.setattr(share_repo, "get_share_for_update", busy_then_lock)

    response = _call(endpoint, client, share_id, auth_headers)

    assert response.status_code == status_code
    assert attempts == 4
    expected = ShareStatus.NEEDS_CONFIRMATION if status_code == 200 else ShareStatus.RECEIVED
    assert _stored(db_session, share_id).status == expected


def _fail_commit(monkeypatch: pytest.MonkeyPatch, error: OperationalError, count: int) -> list[str]:
    """저장 단계의 커밋을 count번 실패시키고 잠금·커밋·되돌리기 순서를 기록한다."""
    events: list[str] = []
    get_share_for_update = share_repo.get_share_for_update

    def lock_with_failing_commit(db: Session, locked_id: UUID) -> SharedItem | None:
        if "commit" not in vars(db):
            commit, rollback = db.commit, db.rollback

            def failing_commit() -> None:
                if events.count("fail") < count:
                    events.append("fail")
                    raise error
                events.append("commit")
                commit()

            def record_rollback() -> None:
                events.append("rollback")
                rollback()

            monkeypatch.setattr(db, "commit", failing_commit)
            monkeypatch.setattr(db, "rollback", record_rollback)
        events.append("lock")
        return get_share_for_update(db, locked_id)

    monkeypatch.setattr(share_repo, "get_share_for_update", lock_with_failing_commit)
    return events


@pytest.mark.parametrize(("busy_count", "status_code"), [(3, 200), (4, 500)])
@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_save_rolls_back_and_retries_when_commit_is_busy(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
    busy_count: int,
    status_code: int,
) -> None:
    """실제 SQLITE_BUSY는 커밋의 UPDATE에서 난다. 되돌린 뒤 행을 다시 잠가 저장한다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    events = _fail_commit(monkeypatch, _sqlite_busy(), busy_count)

    response = _call(endpoint, client, share_id, auth_headers)

    assert response.status_code == status_code
    retried = ["lock", "fail", "rollback"] * busy_count
    if status_code == 200:
        assert events == [*retried, "lock", "commit"]
    else:
        assert events[: len(retried)] == retried
        assert "commit" not in events
    expected = ShareStatus.NEEDS_CONFIRMATION if status_code == 200 else ShareStatus.RECEIVED
    assert _stored(db_session, share_id).status == expected


@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_save_does_not_retry_other_operational_error(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
) -> None:
    """SQLITE_BUSY가 아닌 DB 오류는 다시 시도하지 않고 500이다."""
    share_id = _share(client, trip_id, auth_headers, text="바모스커피 해운대점")
    io_error = sqlite3.OperationalError("disk I/O error")
    io_error.sqlite_errorcode = sqlite3.SQLITE_IOERR
    events = _fail_commit(monkeypatch, OperationalError("UPDATE", {}, io_error), 1)

    response = _call(endpoint, client, share_id, auth_headers)

    assert response.status_code == 500
    assert events[:3] == ["lock", "fail", "rollback"]
    assert events.count("lock") == 1
    assert _stored(db_session, share_id).status == ShareStatus.RECEIVED


def test_skipped_metadata_at_exact_deadline_is_external_timeout(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    clock: FakeClock,
    link_fetcher: StubLinkFetcher,
    place_search: RecordingPlaceSearch,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=NAVER_BLOG)
    read_share = resolve_service._read_share

    def read_until_deadline(
        db: Session, share_id: UUID, user_id: UUID
    ) -> resolve_service._ShareInput:
        share = read_share(db, share_id, user_id)
        clock.now += resolve_service.RESOLVE_BUDGET_SECONDS
        return share

    monkeypatch.setattr(resolve_service, "_read_share", read_until_deadline)
    response = _resolve(client, share_id, auth_headers)
    assert response.json()["fail_reason"] == "EXTERNAL_TIMEOUT"
    assert _stored(db_session, share_id).fail_reason == "EXTERNAL_TIMEOUT"
    assert not link_fetcher.calls
    assert not place_search.calls


@pytest.mark.parametrize("endpoint", ["resolve", "search"])
def test_membership_removed_during_external_call_prevents_save(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    db_engine: Engine,
    link_fetcher: StubLinkFetcher,
    endpoint: str,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text=f"📍바모스커피 {NAVER_BLOG}")
    member_headers = _add_member(client, db_session, trip_id)

    def remove_member() -> None:
        with Session(db_engine) as other:
            other.execute(
                delete(TripMember).where(
                    TripMember.trip_id == UUID(trip_id), TripMember.role == Role.MEMBER
                )
            )
            other.commit()

    app.dependency_overrides[shares.get_place_search] = lambda: DuringSearch(remove_member)
    assert _error(_call(endpoint, client, share_id, member_headers)) == (403, "NOT_A_MEMBER", None)
    share = _stored(db_session, share_id)
    assert (share.status, share.clues, share.fail_reason) == (ShareStatus.RECEIVED, None, None)
