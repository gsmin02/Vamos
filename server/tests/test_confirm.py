"""장소 확정과 중복 통합(S-07) 테스트. 외부 호출은 fake 장소 검색으로 바꾼다."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.adapters.fake_place_search import FAKE_PLACES, FakePlaceSearchProvider
from vamos.adapters.place_search import PlaceSuggestion, SearchRegion
from vamos.api import shares
from vamos.core.regions import REGIONS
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

BUSAN = REGIONS["BUSAN"]
COFFEE = FAKE_PLACES[0]  # 바모스커피 해운대점(fake-1, CE7)
COFFEE_QUERY = "바모스커피 해운대점"


class RecordingPlaceSearch:
    """fake 장소 검색을 감싸 검색어와 지역을 기록한다."""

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
