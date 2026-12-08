"""장소 확정과 중복 통합(S-07) 테스트. 외부 호출은 fake 장소 검색으로 바꾼다."""

import sqlite3
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from vamos.adapters.cache import CachedPlaceSearch
from vamos.adapters.fake_place_search import FAKE_PLACES, FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.adapters.place_search import PlaceSearchError, PlaceSuggestion, SearchRegion
from vamos.api import shares
from vamos.core.regions import REGIONS
from vamos.repositories import candidate_repo, share_repo
from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Place,
    Provider,
    Role,
    SharedItem,
    ShareStatus,
    Trip,
    TripMember,
)
from vamos.services import candidate_service

BUSAN = REGIONS["BUSAN"]
COFFEE = FAKE_PLACES[0]  # 바모스커피 해운대점(fake-1, CE7)
COFFEE_QUERY = "바모스커피 해운대점"


class RecordingPlaceSearch:
    """fake 장소 검색을 감싸 검색어와 지역을 기록한다."""

    allows_place_persistence = True

    def __init__(self, places: Sequence[PlaceSuggestion] = FAKE_PLACES) -> None:
        self._provider = FakePlaceSearchProvider(places)
        self.calls: list[tuple[str, SearchRegion]] = []

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self.calls.append((query, region))
        return self._provider.search(query, region)


@pytest.fixture
def place_search(app: FastAPI) -> RecordingPlaceSearch:
    return _use_places(app, FAKE_PLACES)


def _use_places(app: FastAPI, places: Sequence[PlaceSuggestion]) -> RecordingPlaceSearch:
    provider = RecordingPlaceSearch(places)
    app.dependency_overrides[shares.get_place_search] = lambda: provider
    return provider


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


def _add_member(
    client: TestClient, db_session: Session, trip_id: str, nickname: str = "일행"
) -> tuple[dict[str, str], UUID]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname=nickname, role=Role.MEMBER)
    )
    db_session.commit()
    return headers, user_id


def _host_id(db_session: Session, trip_id: str) -> UUID:
    trip = db_session.get(Trip, UUID(trip_id))
    assert trip is not None
    return trip.host_user_id


def _share(client: TestClient, trip_id: str, headers: dict[str, str], text: str) -> str:
    body = {"client_request_id": str(uuid4()), "text": text}
    response = client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=headers)
    assert response.status_code == 201
    return str(response.json()["share_id"])


def _resolved_share(
    client: TestClient, trip_id: str, headers: dict[str, str], text: str = COFFEE_QUERY
) -> str:
    """해석을 마쳐 NEEDS_CONFIRMATION인 공유 항목."""
    share_id = _share(client, trip_id, headers, text)
    response = client.post(f"/v1/shares/{share_id}/resolve", headers=headers)
    assert response.json()["status"] == "NEEDS_CONFIRMATION"
    return share_id


def _confirm(
    client: TestClient, share_id: str, headers: dict[str, str], **fields: Any
) -> httpx2.Response:
    body = {"provider": "KAKAO", "provider_place_id": "fake-1", "query": COFFEE_QUERY, **fields}
    return client.post(f"/v1/shares/{share_id}/confirm", json=body, headers=headers)


def _error(response: httpx2.Response) -> tuple[int, str, str | None]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


def _stored(db_session: Session, share_id: str) -> SharedItem:
    db_session.expire_all()
    share = db_session.get(SharedItem, UUID(share_id))
    assert share is not None
    return share


def _candidates(db_session: Session) -> list[Candidate]:
    db_session.expire_all()
    return list(db_session.scalars(select(Candidate)))


def _place_count(db_session: Session) -> int:
    return db_session.scalar(select(func.count()).select_from(Place)) or 0


def _place_fields(place: Place) -> dict[str, Any]:
    return {
        "provider": place.provider,
        "provider_place_id": place.provider_place_id,
        "name": place.name,
        "address": place.address,
        "road_address": place.road_address,
        "lat": place.lat,
        "lng": place.lng,
        "category_group_code": place.category_group_code,
        "place_url": place.place_url,
    }


# 1. 장소 확정


def test_confirm_saves_place_and_creates_candidate(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
) -> None:
    """FR-005, FR-011. 서버가 검색어로 장소를 다시 찾아 Place와 후보를 저장한다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    place_search.calls.clear()

    response = _confirm(
        client, share_id, auth_headers, categories=["CAFE", "SHOP"], reason=" 바다 보이는 루프탑 "
    )

    assert response.status_code == 201
    body = response.json()
    assert body == {"candidate_id": body["candidate_id"], "merged": False, "source_count": 1}
    assert place_search.calls == [(COFFEE_QUERY, BUSAN)]
    [candidate] = _candidates(db_session)
    assert candidate.id == UUID(body["candidate_id"])
    assert (candidate.trip_id, candidate.added_by) == (UUID(trip_id), _host_id(db_session, trip_id))
    assert (candidate.categories, candidate.reason, candidate.status) == (
        ["CAFE", "SHOP"],
        "바다 보이는 루프탑",
        CandidateStatus.ACTIVE,
    )
    place = db_session.get(Place, candidate.place_id)
    assert place is not None
    assert _place_fields(place) == {
        **COFFEE.model_dump(exclude={"provider", "category_hint"}),
        "provider": Provider.KAKAO,
    }
    share = _stored(db_session, share_id)
    assert (share.status, share.candidate_id, share.fail_reason) == (
        ShareStatus.CONFIRMED,
        candidate.id,
        None,
    )


def test_member_confirms_share_of_other_member(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
) -> None:
    """후보를 추가한 사람은 확정한 멤버다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    member_headers, member_id = _add_member(client, db_session, trip_id)

    response = _confirm(client, share_id, member_headers, categories=["CAFE"])

    assert response.status_code == 201
    [candidate] = _candidates(db_session)
    assert candidate.added_by == member_id


def test_same_place_in_other_trip_reuses_place(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    trip_payload: dict[str, str],
    db_session: Session,
    place_search: RecordingPlaceSearch,
) -> None:
    """Place는 UNIQUE(provider, provider_place_id)라 여행방이 달라도 한 행을 함께 쓴다."""
    other_trip = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    other_trip_id = other_trip.json()["trip"]["trip_id"]
    first = _resolved_share(client, trip_id, auth_headers)
    second = _resolved_share(client, other_trip_id, auth_headers)

    responses = [
        _confirm(client, share, auth_headers, categories=["CAFE"]) for share in (first, second)
    ]

    assert [response.status_code for response in responses] == [201, 201]
    assert [response.json()["merged"] for response in responses] == [False, False]
    candidates = _candidates(db_session)
    assert len(candidates) == 2
    assert len({candidate.place_id for candidate in candidates}) == 1
    assert _place_count(db_session) == 1


def test_place_name_of_100_characters_is_saved_resolved_and_confirmed(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
) -> None:
    """D23. 링크 없이 100자 장소명으로 저장 → 해석 → 확정이 끝까지 된다."""
    name = "바모스" + "가" * 97
    assert len(name) == 100
    place = COFFEE.model_copy(update={"provider_place_id": "fake-100", "name": name})
    _use_places(app, [place])
    share_id = _share(client, trip_id, auth_headers, f"  {name} ")
    resolved = client.post(f"/v1/shares/{share_id}/resolve", headers=auth_headers).json()
    assert (resolved["status"], resolved["query"]) == ("NEEDS_CONFIRMATION", name)

    response = _confirm(
        client,
        share_id,
        auth_headers,
        provider_place_id=resolved["suggestions"][0]["provider_place_id"],
        query=resolved["query"],
        categories=["CAFE"],
    )

    assert response.status_code == 201
    [candidate] = _candidates(db_session)
    saved = db_session.get(Place, candidate.place_id)
    assert saved is not None
    assert (saved.provider_place_id, saved.name) == ("fake-100", name)
    assert _stored(db_session, share_id).status == ShareStatus.CONFIRMED


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("no_token", (401, "UNAUTHORIZED", None)),
        ("missing_share", (404, "NOT_FOUND", None)),
        ("outsider", (403, "NOT_A_MEMBER", None)),
    ],
)
def test_confirm_requires_member(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    case: str,
    expected: tuple[int, str, str | None],
) -> None:
    share_id = _resolved_share(client, trip_id, auth_headers)
    place_search.calls.clear()
    outsider_headers, _ = _register_device(client)
    target, headers = {
        "no_token": (share_id, {}),
        "missing_share": (str(uuid4()), auth_headers),
        "outsider": (share_id, outsider_headers),
    }[case]

    response = _confirm(client, target, headers, categories=["CAFE"])

    assert _error(response) == expected
    assert place_search.calls == []
    assert _stored(db_session, share_id).status == ShareStatus.NEEDS_CONFIRMATION
    assert _candidates(db_session) == []


# 2. 같은 장소의 출처 병합과 동시 확정


def test_same_place_from_two_members_merges_into_one_candidate(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
) -> None:
    """TC-03. 두 사람이 같은 장소를 공유·확정하면 후보 1개, 출처 2개다.

    병합할 때는 요청의 범주와 이유를 쓰지 않고 기존 후보의 값을 그대로 둔다(api.md 7.15).
    """
    member_headers, _ = _add_member(client, db_session, trip_id)
    first = _resolved_share(client, trip_id, auth_headers)
    second = _resolved_share(client, trip_id, member_headers)

    created = _confirm(client, first, auth_headers, categories=["CAFE"], reason="바다 뷰")
    merged = _confirm(
        client, second, member_headers, categories=["FOOD", "SHOP"], reason="다른 이유"
    )

    assert created.status_code == 201
    candidate_id = created.json()["candidate_id"]
    assert merged.status_code == 200
    assert merged.json() == {"candidate_id": candidate_id, "merged": True, "source_count": 2}
    [candidate] = _candidates(db_session)
    assert (candidate.categories, candidate.reason, candidate.added_by) == (
        ["CAFE"],
        "바다 뷰",
        _host_id(db_session, trip_id),
    )
    for share_id in (first, second):
        share = _stored(db_session, share_id)
        assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, UUID(candidate_id))
    assert _place_count(db_session) == 1


@pytest.mark.parametrize("lookup", ["find_place", "find_candidate_for_update"])
def test_unique_conflict_on_save_merges_into_saved_row(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    lookup: str,
) -> None:
    """다른 요청이 조회와 저장 사이에 같은 장소의 행을 먼저 저장해 유니크 제약에 걸린 경우."""
    first = _resolved_share(client, trip_id, auth_headers)
    second = _resolved_share(client, trip_id, auth_headers)
    created = _confirm(client, first, auth_headers, categories=["CAFE"])
    original = getattr(candidate_repo, lookup)
    calls = 0

    def miss_first_lookup(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        return None if calls == 1 else original(*args)

    monkeypatch.setattr(candidate_repo, lookup, miss_first_lookup)

    merged = _confirm(client, second, auth_headers, categories=["FOOD"])

    assert calls == 2
    assert merged.status_code == 200
    candidate_id = created.json()["candidate_id"]
    assert merged.json() == {"candidate_id": candidate_id, "merged": True, "source_count": 2}
    [candidate] = _candidates(db_session)
    assert candidate.categories == ["CAFE"]
    assert _place_count(db_session) == 1
    share = _stored(db_session, second)
    assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, UUID(candidate_id))


@pytest.mark.parametrize("violation", ["primary_key", "other_unique_index"])
def test_other_unique_violation_is_not_merged(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    violation: str,
) -> None:
    """병합은 UNIQUE(provider, provider_place_id)와 UNIQUE(trip_id, place_id) 충돌만 한다(D45).

    다시 조회하면 같은 장소의 Place가 보여도, 다른 유니크 제약(PostgreSQL의 pk_places, SQLite의
    별도 유니크 인덱스 등)에 걸린 저장은 500이고 모두 되돌린다.
    """
    first = _resolved_share(client, trip_id, auth_headers)
    second = _resolved_share(client, trip_id, auth_headers)
    assert _confirm(client, first, auth_headers).status_code == 201
    [saved] = db_session.scalars(select(Place))
    saved_id = saved.id
    if violation == "other_unique_index":
        db_session.execute(text("CREATE UNIQUE INDEX uq_test_places_name ON places (name)"))
    db_session.commit()
    before = _snapshot(db_session, second)
    db_session.rollback()  # 읽기 트랜잭션을 끝내 SQLite에서 앱이 쓸 수 있게 한다.
    find_place = candidate_repo.find_place
    add_place = candidate_repo.add_place
    calls = 0

    def miss_first_lookup(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        return None if calls == 1 else find_place(*args)

    def add_conflicting_place(db: Session, place: Place) -> None:
        # 대상 유니크 키는 겹치지 않게 하고 다른 유니크 제약에만 걸리게 한다.
        place.provider_place_id = "other-place"
        if violation == "primary_key":
            place.id = saved_id
        add_place(db, place)

    monkeypatch.setattr(candidate_repo, "find_place", miss_first_lookup)
    monkeypatch.setattr(candidate_repo, "add_place", add_conflicting_place)

    response = _confirm(client, second, auth_headers)

    assert _error(response) == (500, "INTERNAL_ERROR", None)
    assert calls == 1
    assert _snapshot(db_session, second) == before
    assert (len(_candidates(db_session)), _place_count(db_session)) == (1, 1)


class BarrierPlaceSearch(RecordingPlaceSearch):
    """두 요청이 모두 공유 항목을 읽고 검색에 들어온 뒤에 결과를 돌려준다."""

    def __init__(self) -> None:
        super().__init__()
        self.barrier = threading.Barrier(2, timeout=10)

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self.barrier.wait()
        return super().search(query, region)


def test_concurrent_confirms_of_same_place_keep_one_candidate(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
) -> None:
    """서로 다른 공유 항목 두 개가 같은 장소를 동시에 확정한다.

    두 요청이 모두 Place를 찾지 못한 뒤 저장하게 해 유니크 충돌을 낸다.
    후보는 하나이고 출처는 둘이다.
    """
    member_headers, _ = _add_member(client, db_session, trip_id)
    requests = [
        (_resolved_share(client, trip_id, headers), headers)
        for headers in (auth_headers, member_headers)
    ]
    provider = BarrierPlaceSearch()
    app.dependency_overrides[shares.get_place_search] = lambda: provider
    looked_up = threading.Barrier(2, timeout=10)
    count_lock = threading.Lock()
    insert_calls = 0
    add_place = candidate_repo.add_place

    def add_after_both_looked_up(db: Session, place: Place) -> None:
        nonlocal insert_calls
        with count_lock:
            insert_calls += 1
            first_attempt = insert_calls <= 2
        if first_attempt:
            looked_up.wait()
        add_place(db, place)

    monkeypatch.setattr(candidate_repo, "add_place", add_after_both_looked_up)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(lambda request: _confirm(client, *request, categories=["CAFE"]), requests)
        )

    by_status = {response.status_code: response.json() for response in responses}
    assert sorted(by_status) == [200, 201]
    candidate_id = by_status[201]["candidate_id"]
    assert by_status[201] == {"candidate_id": candidate_id, "merged": False, "source_count": 1}
    assert by_status[200] == {"candidate_id": candidate_id, "merged": True, "source_count": 2}
    assert len(_candidates(db_session)) == 1
    assert _place_count(db_session) == 1
    for share_id, _ in requests:
        share = _stored(db_session, share_id)
        assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, UUID(candidate_id))


def test_concurrent_merges_into_existing_candidate_count_every_source(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
) -> None:
    """출처가 1개인 기존 후보에 두 요청이 동시에 병합한다.

    후보 행을 잠가 병합을 줄 세우므로 응답의 source_count는 2와 3이고 최종 출처는 3개다(D45).
    두 요청은 첫 쓰기 전(Place 조회)에서 서로를 기다려, 두 DB 모두에서 병합 트랜잭션이 겹친다.
    PostgreSQL에서는 출처를 세기 전에도 잠시 멈춰 후보 행 잠금으로 병합이 직렬화되는지 확인한다.
    SQLite에서는 이 멈춤을 두지 않는다. `db.flush()`가 공유 항목 UPDATE로 RESERVED 잠금을 먼저
    잡으므로, 그 뒤에 멈추면 다른 요청의 쓰기가 busy handler 없이 곧바로 SQLITE_BUSY를 받는다.
    0.3초 멈춤은 `retry_sqlite_busy`의 재시도 예산(약 70ms)을 넘겨 500을 낸다.
    """
    member_headers, _ = _add_member(client, db_session, trip_id)
    first = _resolved_share(client, trip_id, auth_headers)
    candidate_id = _confirm(client, first, auth_headers).json()["candidate_id"]
    requests = [
        (_resolved_share(client, trip_id, headers), headers)
        for headers in (auth_headers, member_headers)
    ]
    provider = BarrierPlaceSearch()
    app.dependency_overrides[shares.get_place_search] = lambda: provider
    both_reading = threading.Barrier(2, timeout=10)
    find_lock = threading.Lock()
    find_calls = 0
    find_place = candidate_repo.find_place
    count_sources = candidate_repo.count_confirmed_sources

    def find_after_both_reading(db: Session, source: Provider, place_id: str) -> Place | None:
        nonlocal find_calls
        with find_lock:
            find_calls += 1
            first_attempt = find_calls <= 2
        if first_attempt:
            both_reading.wait()
        return find_place(db, source, place_id)

    def count_after_pause(db: Session, counted_id: UUID) -> int:
        if db.get_bind().dialect.name == "postgresql":
            time.sleep(0.3)
        return count_sources(db, counted_id)

    monkeypatch.setattr(candidate_repo, "find_place", find_after_both_reading)
    monkeypatch.setattr(candidate_repo, "count_confirmed_sources", count_after_pause)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda request: _confirm(client, *request), requests))

    assert [response.status_code for response in responses] == [200, 200]
    bodies = [response.json() for response in responses]
    assert {body["candidate_id"] for body in bodies} == {candidate_id}
    assert sorted(body["source_count"] for body in bodies) == [2, 3]
    assert candidate_repo.count_confirmed_sources(db_session, UUID(candidate_id)) == 3


def _sqlite_busy() -> OperationalError:
    error = sqlite3.OperationalError("database is locked")
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
    return OperationalError("SELECT", {}, error)


@pytest.mark.parametrize(("busy_count", "status_code"), [(3, 201), (4, 500)])
@pytest.mark.parametrize("target", ["lock", "insert"])
def test_save_retries_when_sqlite_is_busy(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    place_search: RecordingPlaceSearch,
    target: str,
    busy_count: int,
    status_code: int,
) -> None:
    """D41과 같게 SQLITE_BUSY는 되돌린 뒤 공유 항목 잠금부터 최대 3회 다시 시도한다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    module, name = (
        (share_repo, "get_share_for_update")
        if target == "lock"
        else (
            candidate_repo,
            "add_place",
        )
    )
    original = getattr(module, name)
    attempts = 0

    def busy_then_call(*args: Any) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts <= busy_count:
            raise _sqlite_busy()
        return original(*args)

    monkeypatch.setattr(module, name, busy_then_call)

    response = _confirm(client, share_id, auth_headers, categories=["CAFE"])

    assert response.status_code == status_code
    assert attempts == 4
    confirmed = status_code == 201
    share = _stored(db_session, share_id)
    expected = ShareStatus.CONFIRMED if confirmed else ShareStatus.NEEDS_CONFIRMATION
    assert share.status == expected
    assert (len(_candidates(db_session)), _place_count(db_session)) == (
        (1, 1) if confirmed else (0, 0)
    )


# 3. 범주 기본값


@pytest.mark.parametrize("omit", [True, False], ids=["omitted", "null"])
@pytest.mark.parametrize(
    ("place", "expected"),
    [(FAKE_PLACES[1], ["FOOD"]), (FAKE_PLACES[6], ["ETC"]), (FAKE_PLACES[7], ["ETC"])],
    ids=["FD6", "PK6", "no_code"],
)
def test_categories_default_to_category_hint(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    omit: bool,
    place: PlaceSuggestion,
    expected: list[str],
) -> None:
    """FR-011, 13.3. 범주를 생략하거나 null로 보내면 고른 장소의 category_hint다."""
    share_id = _resolved_share(client, trip_id, auth_headers, text=place.name)
    fields: dict[str, Any] = {"provider_place_id": place.provider_place_id, "query": place.name}
    if not omit:
        fields["categories"] = None

    response = _confirm(client, share_id, auth_headers, **fields)

    assert response.status_code == 201
    [candidate] = _candidates(db_session)
    assert candidate.categories == expected == place.category_hint


# 4. 범주와 추천 이유 검사


@pytest.mark.parametrize(
    ("categories", "expected"),
    [
        (["SHOP", "CAFE", "FOOD"], ["SHOP", "CAFE", "FOOD"]),
        (["STAY"], ["STAY"]),
        ([" CULTURE ", "SIGHT"], ["CULTURE", "SIGHT"]),
    ],
)
def test_one_to_three_categories_are_saved_in_order(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    categories: list[str],
    expected: list[str],
) -> None:
    """TC-08. 범주 1~3개는 보낸 순서대로 저장한다. 값은 앞뒤 공백을 지운 뒤 검사한다."""
    share_id = _resolved_share(client, trip_id, auth_headers)

    response = _confirm(client, share_id, auth_headers, categories=categories)

    assert response.status_code == 201
    [candidate] = _candidates(db_session)
    assert candidate.categories == expected


@pytest.mark.parametrize(
    "categories",
    [
        [],
        ["FOOD", "CAFE", "SIGHT", "SHOP"],
        ["CAFE", "CAFE"],
        ["CAFE", " CAFE"],
        ["BAR"],
        ["cafe"],
        [""],
        [1],
        [None],
        [["CAFE"]],
    ],
)
def test_invalid_categories_are_rejected(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    categories: list[Any],
) -> None:
    """TC-08. 범주 0개·4개·중복·허용값 밖은 422 INVALID_CATEGORY이고 아무것도 바꾸지 않는다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    place_search.calls.clear()

    response = _confirm(client, share_id, auth_headers, categories=categories)

    assert _error(response) == (422, "INVALID_CATEGORY", "categories")
    assert place_search.calls == []
    assert _stored(db_session, share_id).status == ShareStatus.NEEDS_CONFIRMATION
    assert (_candidates(db_session), _place_count(db_session)) == ([], 0)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [("가" * 200, "가" * 200), (f"  {'가' * 200}  ", "가" * 200), ("   ", None), (None, None)],
)
def test_reason_up_to_200_characters_is_saved(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    reason: str | None,
    expected: str | None,
) -> None:
    """TC-09. 이유 200자는 저장한다. 공백만 있으면 값 없음(null)이다."""
    share_id = _resolved_share(client, trip_id, auth_headers)

    response = _confirm(client, share_id, auth_headers, reason=reason)

    assert response.status_code == 201
    [candidate] = _candidates(db_session)
    assert candidate.reason == expected


def test_place_id_of_40_and_query_of_100_characters_are_accepted(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
) -> None:
    place_id, query = "1" * 40, "바모스커피 " + "가" * 94
    assert len(query) == 100
    _use_places(app, [COFFEE.model_copy(update={"provider_place_id": place_id, "name": query})])
    share_id = _resolved_share(client, trip_id, auth_headers, text=query)

    response = _confirm(client, share_id, auth_headers, provider_place_id=place_id, query=query)

    assert response.status_code == 201


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"reason": "가" * 201}, "reason"),
        ({"reason": "바다\x00뷰"}, "reason"),
        ({"categories": "CAFE"}, "categories"),
        ({"categories": {"CAFE": True}}, "categories"),
        ({"provider": "GOOGLE"}, "provider"),
        ({"provider": None}, "provider"),
        ({"provider_place_id": ""}, "provider_place_id"),
        ({"provider_place_id": "   "}, "provider_place_id"),
        ({"provider_place_id": "1" * 41}, "provider_place_id"),
        ({"provider_place_id": "fake\x00-1"}, "provider_place_id"),
        ({"provider_place_id": 1}, "provider_place_id"),
        ({"query": ""}, "query"),
        ({"query": "   "}, "query"),
        ({"query": "가" * 101}, "query"),
        ({"query": "바모스\x00커피"}, "query"),
    ],
)
def test_invalid_input_is_rejected(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    fields: dict[str, Any],
    field: str,
) -> None:
    """TC-09. 이유 201자를 비롯한 형식·길이 오류는 422 INVALID_INPUT이고 아무것도 바꾸지 않는다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    place_search.calls.clear()

    response = _confirm(client, share_id, auth_headers, **fields)

    assert _error(response) == (422, "INVALID_INPUT", field)
    assert place_search.calls == []
    assert _stored(db_session, share_id).status == ShareStatus.NEEDS_CONFIRMATION
    assert _candidates(db_session) == []


@pytest.mark.parametrize(
    "missing", ["provider", "provider_place_id", "query"], ids=lambda field: f"no_{field}"
)
def test_required_field_is_needed(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    missing: str,
) -> None:
    share_id = _resolved_share(client, trip_id, auth_headers)
    body = {"provider": "KAKAO", "provider_place_id": "fake-1", "query": COFFEE_QUERY}
    del body[missing]

    response = client.post(f"/v1/shares/{share_id}/confirm", json=body, headers=auth_headers)

    assert _error(response) == (422, "INVALID_INPUT", missing)


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("no_token_and_invalid_category", (401, "UNAUTHORIZED", None)),
        ("outsider_and_invalid_category", (422, "INVALID_CATEGORY", "categories")),
        ("outsider_and_long_reason", (422, "INVALID_INPUT", "reason")),
        ("missing_share_and_invalid_category", (422, "INVALID_CATEGORY", "categories")),
        ("received_share_and_invalid_category", (422, "INVALID_CATEGORY", "categories")),
    ],
)
def test_input_errors_come_before_share_checks(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    case: str,
    expected: tuple[int, str, str | None],
) -> None:
    """인증(401) → 본문 형식(422) → 범주(422) → 항목(404) → 멤버(403) → 상태(409) 순서다(D45)."""
    share_id = _share(client, trip_id, auth_headers, COFFEE_QUERY)  # RECEIVED
    outsider_headers, _ = _register_device(client)
    invalid: dict[str, Any] = {"categories": ["BAR"]}
    requests: dict[str, tuple[str, dict[str, str], dict[str, Any]]] = {
        "no_token_and_invalid_category": (share_id, {}, invalid),
        "outsider_and_invalid_category": (share_id, outsider_headers, invalid),
        "outsider_and_long_reason": (share_id, outsider_headers, {"reason": "가" * 201}),
        "missing_share_and_invalid_category": (str(uuid4()), auth_headers, invalid),
        "received_share_and_invalid_category": (share_id, auth_headers, invalid),
    }
    target, headers, fields = requests[case]

    assert _error(_confirm(client, target, headers, **fields)) == expected
    assert place_search.calls == []


# 5. 검색 결과에 없는 장소, 외부 장애, 확인 대기가 아닌 항목


def _snapshot(db_session: Session, share_id: str) -> tuple[Any, ...]:
    share = _stored(db_session, share_id)
    return share.status, share.clues, share.fail_reason, share.candidate_id, share.updated_at


@pytest.mark.parametrize(
    ("place_id", "query"),
    [("fake-2", COFFEE_QUERY), ("fake-1", "없는가게"), ("fake-9", "바모스커피")],
    ids=["other_place", "no_result", "outside_region"],
)
def test_place_not_in_search_result_is_not_found(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    place_id: str,
    query: str,
) -> None:
    """FR-005. 다시 검색한 결과에 고른 장소가 없으면 422 PLACE_NOT_FOUND이고 항목을 유지한다.

    fake-9는 제주의 장소라 부산 여행방의 검색 범위 밖이다.
    """
    share_id = _resolved_share(client, trip_id, auth_headers)
    before = _snapshot(db_session, share_id)
    place_search.calls.clear()

    response = _confirm(client, share_id, auth_headers, provider_place_id=place_id, query=query)

    assert _error(response) == (422, "PLACE_NOT_FOUND", None)
    assert place_search.calls == [(query, BUSAN)]
    assert _snapshot(db_session, share_id) == before
    assert (_candidates(db_session), _place_count(db_session)) == ([], 0)


class FailingPlaceSearch:
    allows_place_persistence = False

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        raise PlaceSearchError("Kakao Local request failed")


@pytest.mark.parametrize("failure", ["error", "429"])
def test_place_search_failure_is_unavailable_and_keeps_share(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    failure: str,
) -> None:
    """장소 검색 장애는 503 EXTERNAL_UNAVAILABLE이고 항목을 NEEDS_CONFIRMATION으로 둔다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    before = _snapshot(db_session, share_id)

    def too_many_requests(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(429, request=request)

    with httpx2.Client(transport=httpx2.MockTransport(too_many_requests)) as kakao_client:
        provider = (
            FailingPlaceSearch()
            if failure == "error"
            else KakaoLocalPlaceSearchProvider(SecretStr("test-key"), kakao_client)
        )
        app.dependency_overrides[shares.get_place_search] = lambda: provider
        response = _confirm(client, share_id, auth_headers)

    assert _error(response) == (503, "EXTERNAL_UNAVAILABLE", None)
    assert _snapshot(db_session, share_id) == before
    assert (_candidates(db_session), _place_count(db_session)) == ([], 0)


KAKAO_DOCUMENT: dict[str, str | None] = {
    "id": COFFEE.provider_place_id,
    "place_name": "카카오 응답의 장소명",
    "address_name": "카카오 응답의 주소",
    "road_address_name": "카카오 응답의 도로명 주소",
    "x": "129.1",
    "y": "35.1",
    "category_group_code": "FD6",
    "place_url": COFFEE.place_url,
}


def _kakao_client(documents: Sequence[dict[str, str | None]]) -> httpx2.Client:
    """키워드 검색에 documents를 돌려주는 Kakao Local 흉내. 실제 API는 부르지 않는다."""

    def respond(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v2/local/search/keyword.json"
        return httpx2.Response(200, json={"documents": list(documents)}, request=request)

    return httpx2.Client(transport=httpx2.MockTransport(respond))


@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("place_saved", [False, True], ids=["new_place", "existing_place"])
def test_kakao_response_confirms_place(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    place_saved: bool,
    wrapped: bool,
) -> None:
    """D48. Kakao Local 응답으로 새 Place를 저장하고 확정한다.

    같은 장소의 Place가 이미 있으면 Kakao 응답의 필드로 덮어쓰지 않고 그 행을 쓴다(D45).
    """
    share_id = _resolved_share(client, trip_id, auth_headers)
    if place_saved:
        fields = COFFEE.model_dump(exclude={"provider", "category_hint"})
        db_session.add(Place(provider=Provider.KAKAO, **fields))
        db_session.commit()
    db_session.rollback()  # 읽기 트랜잭션을 끝내 SQLite에서 앱이 쓸 수 있게 한다.

    with _kakao_client([KAKAO_DOCUMENT]) as kakao_client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), kakao_client)
        search = CachedPlaceSearch(provider, None) if wrapped else provider
        app.dependency_overrides[shares.get_place_search] = lambda: search
        response = _confirm(client, share_id, auth_headers)

    assert response.status_code == 201
    db_session.expire_all()
    [place] = db_session.scalars(select(Place))
    [candidate] = _candidates(db_session)
    if place_saved:
        assert place.name == COFFEE.name
        assert candidate.categories == ["CAFE"]
    else:
        assert _place_fields(place) == {
            "provider": Provider.KAKAO,
            "provider_place_id": COFFEE.provider_place_id,
            "name": "카카오 응답의 장소명",
            "address": "카카오 응답의 주소",
            "road_address": "카카오 응답의 도로명 주소",
            "lat": 35.1,
            "lng": 129.1,
            "category_group_code": "FD6",
            "place_url": COFFEE.place_url,
        }
        assert candidate.categories == ["FOOD"]
    assert _stored(db_session, share_id).status == ShareStatus.CONFIRMED


def test_kakao_place_search_completes_share_to_candidate(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
) -> None:
    """D48. PLACE_SEARCH_PROVIDER=kakao에서도 해석 → 확정 → 후보 저장이 끝까지 된다."""
    share_id = _share(client, trip_id, auth_headers, COFFEE_QUERY)
    with _kakao_client([KAKAO_DOCUMENT]) as kakao_client:
        provider = KakaoLocalPlaceSearchProvider(SecretStr("test-key"), kakao_client)
        app.dependency_overrides[shares.get_place_search] = lambda: provider
        resolved = client.post(f"/v1/shares/{share_id}/resolve", headers=auth_headers)
        assert resolved.status_code == 200
        result = resolved.json()
        assert result["status"] == "NEEDS_CONFIRMATION"
        [suggestion] = result["suggestions"]
        response = _confirm(
            client,
            share_id,
            auth_headers,
            provider_place_id=suggestion["provider_place_id"],
            query=result["query"],
        )

    assert response.status_code == 201
    [candidate] = _candidates(db_session)
    assert response.json() == {
        "candidate_id": str(candidate.id),
        "merged": False,
        "source_count": 1,
    }
    share = _stored(db_session, share_id)
    assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, candidate.id)
    candidate_response = client.get(f"/v1/candidates/{candidate.id}", headers=auth_headers)
    assert candidate_response.status_code == 200
    assert candidate_response.json()["place"]["name"] == "카카오 응답의 장소명"


def _share_in_status(
    client: TestClient, trip_id: str, headers: dict[str, str], status: ShareStatus
) -> str:
    if status == ShareStatus.RECEIVED:
        return _share(client, trip_id, headers, COFFEE_QUERY)
    if status == ShareStatus.NEEDS_INPUT:
        share_id = _share(client, trip_id, headers, "없는가게")
        resolved = client.post(f"/v1/shares/{share_id}/resolve", headers=headers)
        assert resolved.json()["status"] == "NEEDS_INPUT"
        return share_id
    share_id = _resolved_share(client, trip_id, headers)
    if status == ShareStatus.CONFIRMED:
        assert _confirm(client, share_id, headers).status_code == 201
    else:
        assert client.post(f"/v1/shares/{share_id}/discard", headers=headers).status_code == 200
    return share_id


@pytest.mark.parametrize(
    "status",
    [
        ShareStatus.RECEIVED,
        ShareStatus.NEEDS_INPUT,
        ShareStatus.CONFIRMED,
        ShareStatus.DISCARDED,
    ],
)
def test_share_not_needing_confirmation_is_invalid_state(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
    status: ShareStatus,
) -> None:
    """10.4, api.md 8.1. NEEDS_CONFIRMATION이 아니면 검색하지 않고 409 INVALID_STATE다."""
    share_id = _share_in_status(client, trip_id, auth_headers, status)
    before = _snapshot(db_session, share_id)
    candidates = len(_candidates(db_session))
    place_search.calls.clear()

    response = _confirm(client, share_id, auth_headers, categories=["FOOD"], reason="다시")

    assert _error(response) == (409, "INVALID_STATE", None)
    assert place_search.calls == []
    assert _snapshot(db_session, share_id) == before
    assert len(_candidates(db_session)) == candidates


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("outsider_and_confirmed_share", (403, "NOT_A_MEMBER", None)),
        ("confirmed_share_and_unknown_place", (409, "INVALID_STATE", None)),
    ],
)
def test_share_errors_follow_check_order(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    place_search: RecordingPlaceSearch,
    case: str,
    expected: tuple[int, str, str | None],
) -> None:
    """항목(404) → 멤버(403) → 상태(409) → 장소 확인(503, 422) 순서다(D45)."""
    share_id = _share_in_status(client, trip_id, auth_headers, ShareStatus.CONFIRMED)
    outsider_headers, _ = _register_device(client)
    place_search.calls.clear()
    headers = outsider_headers if case.startswith("outsider") else auth_headers

    response = _confirm(client, share_id, headers, provider_place_id="fake-404")

    assert _error(response) == expected
    assert place_search.calls == []


class BlockingPlaceSearch(RecordingPlaceSearch):
    """첫 검색을 release가 설정될 때까지 붙잡는다. 그동안 다른 요청이 같은 항목을 처리한다.

    붙잡은 첫 검색은 outcome에 따라 결과를 돌려주거나(match), 빈 결과를 주거나(miss), 실패한다
    (unavailable). 다음 검색부터는 fake 결과를 그대로 돌려준다.
    """

    def __init__(self, outcome: str = "match") -> None:
        super().__init__()
        self.outcome = outcome
        self.searching = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()
        self._blocked = False

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        with self._lock:
            first, self._blocked = not self._blocked, True
        if not first:
            return super().search(query, region)
        self.searching.set()
        assert self.release.wait(timeout=10)
        if self.outcome == "unavailable":
            raise PlaceSearchError("Kakao Local request failed")
        return super().search(query, region) if self.outcome == "match" else []


@pytest.mark.parametrize("outcome", ["match", "miss", "unavailable"])
@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("discard", (409, "INVALID_STATE", None)),
        ("confirm", (409, "INVALID_STATE", None)),
        ("remove_member", (403, "NOT_A_MEMBER", None)),
    ],
)
def test_share_processed_during_place_search_is_not_overwritten(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    action: str,
    expected: tuple[int, str, str | None],
    outcome: str,
) -> None:
    """검색 중에는 행을 잠그지 않아 다른 요청이 기다리지 않고, 검색 뒤 행을 잠가 다시 본다.

    느린 검색 중에 다른 멤버가 같은 항목을 버리거나 먼저 확정하면 409, 확정하던 멤버가 여행방에서
    빠지면 403이고 앞선 결과를 덮어쓰지 않는다. 검색 결과가 없거나(422) 검색이 실패해도(503)
    403·409가 먼저다(D45).
    """
    share_id = _resolved_share(client, trip_id, auth_headers)
    member_headers, member_id = _add_member(client, db_session, trip_id)
    provider = BlockingPlaceSearch(outcome)
    app.dependency_overrides[shares.get_place_search] = lambda: provider

    with ThreadPoolExecutor(max_workers=1) as executor:
        slow = executor.submit(_confirm, client, share_id, member_headers, categories=["FOOD"])
        assert provider.searching.wait(timeout=10)
        if action == "discard":
            other = client.post(f"/v1/shares/{share_id}/discard", headers=auth_headers)
            assert other.status_code == 200
        elif action == "confirm":
            other = _confirm(client, share_id, auth_headers, categories=["CAFE"])
            assert other.status_code == 201
        else:
            db_session.execute(delete(TripMember).where(TripMember.user_id == member_id))
            db_session.commit()
        provider.release.set()
        response = slow.result(timeout=10)

    assert _error(response) == expected
    share = _stored(db_session, share_id)
    candidates = _candidates(db_session)
    if action == "confirm":
        [candidate] = candidates
        assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, candidate.id)
        assert candidate.categories == ["CAFE"]
        return
    status = ShareStatus.DISCARDED if action == "discard" else ShareStatus.NEEDS_CONFIRMATION
    assert (share.status, share.candidate_id, candidates) == (status, None, [])
    assert _place_count(db_session) == 0


def test_concurrent_confirms_of_same_share_confirm_once(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    place_search: RecordingPlaceSearch,
) -> None:
    """같은 공유 항목을 두 요청이 동시에 확정하면 하나만 201이고 다른 하나는 409다."""
    share_id = _resolved_share(client, trip_id, auth_headers)
    member_headers, _ = _add_member(client, db_session, trip_id)
    provider = BarrierPlaceSearch()
    app.dependency_overrides[shares.get_place_search] = lambda: provider

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda headers: _confirm(client, share_id, headers),
                [auth_headers, member_headers],
            )
        )

    assert sorted(response.status_code for response in responses) == [201, 409]
    created = next(response for response in responses if response.status_code == 201)
    assert created.json()["source_count"] == 1
    rejected = next(response for response in responses if response.status_code == 409)
    assert _error(rejected) == (409, "INVALID_STATE", None)
    [candidate] = _candidates(db_session)
    share = _stored(db_session, share_id)
    assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, candidate.id)
    assert _place_count(db_session) == 1


def test_unmarked_provider_cannot_add_place(
    app: FastAPI,
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
) -> None:
    share_id = _resolved_share(client, trip_id, auth_headers)

    class UnmarkedProvider:
        def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
            return [COFFEE]

    app.dependency_overrides[shares.get_place_search] = UnmarkedProvider
    assert _error(_confirm(client, share_id, auth_headers)) == (503, "EXTERNAL_UNAVAILABLE", None)
    assert _stored(db_session, share_id).status == ShareStatus.NEEDS_CONFIRMATION
    assert _place_count(db_session) == 0


@pytest.mark.parametrize(("autoflush", "reason"), [(False, None), (True, "  ")])
def test_direct_confirmation_flushes_sources_and_normalizes_reason(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    autoflush: bool,
    reason: str | None,
) -> None:
    share_id = UUID(_resolved_share(client, trip_id, auth_headers))
    user_id = _host_id(db_session, trip_id)
    db_session.autoflush = autoflush
    result = candidate_service.confirm_share(
        db_session,
        share_id,
        user_id,
        provider="KAKAO",
        provider_place_id=COFFEE.provider_place_id,
        query=COFFEE_QUERY,
        categories=None,
        reason=reason,
        place_search=FakePlaceSearchProvider(),
    )
    assert result.source_count == 1
    [candidate] = _candidates(db_session)
    assert candidate.reason is None


def test_existing_place_category_takes_precedence_over_fake_suggestion(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    share_id = _resolved_share(client, trip_id, auth_headers)
    fields = COFFEE.model_dump(exclude={"provider", "category_hint", "category_group_code"})
    db_session.add(Place(provider=Provider.KAKAO, category_group_code="FD6", **fields))
    db_session.commit()
    assert _confirm(client, share_id, auth_headers).status_code == 201
    [candidate] = _candidates(db_session)
    assert candidate.categories == ["FOOD"]
