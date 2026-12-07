"""Q-01의 사용자별 호출 제한과 외부 호출 경로를 검증한다."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.place_search import PlaceSuggestion, SearchRegion
from vamos.core.errors import APIError, ErrorCode
from vamos.core.rate_limit import RateLimiter
from vamos.repositories.models import SharedItem

QUERY = "바모스커피 해운대점"
CONFIRM_BODY = {"query": QUERY, "provider": "KAKAO", "provider_place_id": "fake-1"}


class FakeClock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class CountingPlaceSearch:
    def __init__(self) -> None:
        self.calls = 0
        self._fake = FakePlaceSearchProvider()

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        self.calls += 1
        return self._fake.search(query, region)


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
