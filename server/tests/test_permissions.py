"""권한 표 테스트(Q-02, NFR-005, api.md 2·5장).

ENDPOINTS가 Must의 인증 대상 엔드포인트와 권한을 모은 표다. 표의 행마다 다음을 확인한다.

| 권한 | 토큰 없음·무효 | 비멤버 | 일행(MEMBER) | 방장(HOST) |
|---|---|---|---|---|
| 기기 | 401 `UNAUTHORIZED` | 성공 | - | - |
| 멤버 | 401 `UNAUTHORIZED` | 403 `NOT_A_MEMBER` | 성공 | - |
| 방장 | 401 `UNAUTHORIZED` | 403 `NOT_A_MEMBER` | 403 `HOST_ONLY` | 성공 |

토큰 없이 부르는 공개 엔드포인트(`GET /health`, `POST /v1/devices`, `GET /i/{invite_token}`)는
PUBLIC_ENDPOINTS에 따로 두고, 행마다 토큰 없음·무효 토큰으로 불러도 인증 검사 없이 정상 응답하는지
확인한다. 두 표가 앱에 등록된 경로와 같은지도 확인하므로 엔드포인트를 더하면 표에도 더해야 한다.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import uuid4

import httpx2
import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.api import shares
from vamos.resolver.link_fetcher import FakeLinkMetadataFetcher

UNKNOWN_TOKEN = "A" * 43  # 형식은 맞지만 등록하지 않은 기기 토큰


class Access(StrEnum):
    DEVICE = "기기"
    MEMBER = "멤버"
    HOST = "방장"


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    access: Access
    body: Callable[[], Any] | None = None

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


ENDPOINTS: tuple[Endpoint, ...] = (
    Endpoint("GET", "/v1/regions", Access.DEVICE),
    Endpoint(
        "POST",
        "/v1/trips",
        Access.DEVICE,
        lambda: {"name": "제주 여행", "region_name": "제주", "nickname": "도윤"},
    ),
    Endpoint("GET", "/v1/trips", Access.DEVICE),
    Endpoint(
        "POST", "/v1/invites/{invite_token}/join", Access.DEVICE, lambda: {"nickname": "도윤"}
    ),
    Endpoint("GET", "/v1/trips/{trip_id}", Access.MEMBER),
    Endpoint("POST", "/v1/trips/{trip_id}/invite", Access.HOST),
    Endpoint(
        "POST",
        "/v1/trips/{trip_id}/shares",
        Access.MEMBER,
        lambda: {"client_request_id": str(uuid4()), "text": "바모스 미술관"},
    ),
    Endpoint("GET", "/v1/trips/{trip_id}/shares", Access.MEMBER),
    Endpoint("POST", "/v1/shares/{share_id}/discard", Access.MEMBER),
    Endpoint("POST", "/v1/shares/{share_id}/resolve", Access.MEMBER),
    Endpoint(
        "POST", "/v1/shares/{share_id}/search", Access.MEMBER, lambda: {"query": "바모스커피"}
    ),
    Endpoint(
        "POST",
        "/v1/shares/{share_id}/confirm",
        Access.MEMBER,
        lambda: {
            "provider": "KAKAO",
            "provider_place_id": "fake-1",
            "query": "바모스커피 해운대점",
        },
    ),
    Endpoint("GET", "/v1/trips/{trip_id}/candidates", Access.MEMBER),
    Endpoint("GET", "/v1/candidates/{candidate_id}", Access.MEMBER),
    Endpoint("PATCH", "/v1/candidates/{candidate_id}", Access.MEMBER, lambda: {"reason": "추천"}),
    Endpoint(
        "PUT", "/v1/candidates/{candidate_id}/vote", Access.MEMBER, lambda: {"choice": "WANT"}
    ),
    Endpoint("GET", "/v1/trips/{trip_id}/results", Access.MEMBER),
    Endpoint("POST", "/v1/candidates/{candidate_id}/confirm", Access.HOST),
    Endpoint("DELETE", "/v1/candidates/{candidate_id}/confirm", Access.HOST),
    Endpoint("GET", "/v1/trips/{trip_id}/decisions", Access.MEMBER),
)


@dataclass(frozen=True)
class PublicEndpoint:
    """인증 없이 부르는 엔드포인트와 그 정상 응답의 상태 코드·Content-Type."""

    method: str
    path: str
    status: int
    content_type: str

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


PUBLIC_ENDPOINTS: tuple[PublicEndpoint, ...] = (
    PublicEndpoint("GET", "/health", 200, "application/json"),
    PublicEndpoint("POST", "/v1/devices", 201, "application/json"),
    PublicEndpoint("GET", "/i/{invite_token}", 200, "text/html; charset=utf-8"),
)
TRIP_ENDPOINTS = [e for e in ENDPOINTS if e.access is not Access.DEVICE]
HOST_ENDPOINTS = [e for e in ENDPOINTS if e.access is Access.HOST]


@dataclass(frozen=True)
class Trip:
    """방장, 일행, 비멤버와 여행방 하나. 각 경로의 ID 자리에 넣을 값을 가진다."""

    host: dict[str, str]
    member: dict[str, str]
    outsider: dict[str, str]
    ids: dict[str, str]

    def call(
        self, client: TestClient, endpoint: Endpoint | PublicEndpoint, headers: dict[str, str]
    ) -> httpx2.Response:
        body = endpoint.body() if isinstance(endpoint, Endpoint) and endpoint.body else None
        url = endpoint.path.format(**self.ids)
        return client.request(endpoint.method, url, json=body, headers=headers)


def _register(client: TestClient) -> dict[str, str]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['device_token']}"}


def _shared(client: TestClient, trip_id: str, headers: dict[str, str], text: str) -> str:
    """해석을 마쳐 NEEDS_CONFIRMATION인 공유 항목의 ID."""
    body = {"client_request_id": str(uuid4()), "text": text}
    share_id = str(
        client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=headers).json()["share_id"]
    )
    resolved = client.post(f"/v1/shares/{share_id}/resolve", headers=headers)
    assert resolved.json()["status"] == "NEEDS_CONFIRMATION"
    return share_id


@pytest.fixture
def trip(client: TestClient, app: FastAPI) -> Trip:
    app.dependency_overrides[shares.get_place_search] = lambda: FakePlaceSearchProvider()
    app.dependency_overrides[shares.get_link_fetcher] = lambda: FakeLinkMetadataFetcher()
    host, member, outsider = (_register(client) for _ in range(3))
    trip_body = {
        "name": "부산 여행",
        "region_code": "BUSAN",
        "region_name": "부산",
        "nickname": "서윤",
    }
    created = client.post("/v1/trips", json=trip_body, headers=host).json()
    trip_id, token = created["trip"]["trip_id"], created["invite"]["token"]
    joined = client.post(f"/v1/invites/{token}/join", json={"nickname": "민준"}, headers=member)
    assert joined.status_code == 201

    share_id = _shared(client, trip_id, host, "바모스커피 해운대점")
    candidate_share_id = _shared(client, trip_id, host, "바모스국밥 해운대점")
    confirm_body = {
        "provider": "KAKAO",
        "provider_place_id": "fake-2",
        "query": "바모스국밥 해운대점",
    }
    confirmed = client.post(
        f"/v1/shares/{candidate_share_id}/confirm", json=confirm_body, headers=host
    )
    assert confirmed.status_code == 201
    ids = {
        "trip_id": trip_id,
        "invite_token": token,
        "share_id": share_id,
        "candidate_id": confirmed.json()["candidate_id"],
    }
    return Trip(host=host, member=member, outsider=outsider, ids=ids)


def _error(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def _registered_endpoints(app: FastAPI) -> set[tuple[str, str]]:
    """앱에 등록된 API 경로의 (메서드, 경로) 집합.

    OpenAPI 문서는 include_in_schema=False 경로를 빼므로 include_router로 붙인 라우터까지
    펼쳐 라우트를 직접 모은다. FastAPI 문서 경로(/docs 등)는 APIRoute가 아니어서 빠진다.
    """
    return {
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        if isinstance(context.original_route, APIRoute) and context.path is not None
        for method in context.methods or ()
    }


def test_registered_endpoints_include_routes_hidden_from_openapi(app: FastAPI) -> None:
    """include_in_schema=False로 OpenAPI 문서에서 빠진 경로도 표 대조 대상에 든다."""
    hidden = APIRouter()

    @hidden.get("/v1/trips/{trip_id}/hidden", include_in_schema=False)
    def hidden_endpoint(trip_id: str) -> None: ...

    app.include_router(hidden)

    assert ("GET", "/v1/trips/{trip_id}/hidden") in _registered_endpoints(app)


def test_tables_cover_every_registered_endpoint(app: FastAPI) -> None:
    """앱에 등록된 API 경로가 권한 표와 공개 표에 하나씩 있다."""
    tabled = [(e.method, e.path) for e in ENDPOINTS] + [
        (e.method, e.path) for e in PUBLIC_ENDPOINTS
    ]
    assert len(tabled) == len(set(tabled))
    assert set(tabled) == _registered_endpoints(app)


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=str)
@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": f"Bearer {UNKNOWN_TOKEN}"}],
    ids=["no-token", "unknown-token"],
)
def test_request_without_valid_token_is_unauthorized(
    client: TestClient, trip: Trip, endpoint: Endpoint, headers: dict[str, str]
) -> None:
    response = trip.call(client, endpoint, headers)

    assert _error(response) == (401, "UNAUTHORIZED")
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("endpoint", TRIP_ENDPOINTS, ids=str)
def test_non_member_is_forbidden(client: TestClient, trip: Trip, endpoint: Endpoint) -> None:
    assert _error(trip.call(client, endpoint, trip.outsider)) == (403, "NOT_A_MEMBER")


@pytest.mark.parametrize("endpoint", HOST_ENDPOINTS, ids=str)
def test_member_cannot_use_host_only_endpoint(
    client: TestClient, trip: Trip, endpoint: Endpoint
) -> None:
    assert _error(trip.call(client, endpoint, trip.member)) == (403, "HOST_ONLY")


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=str)
def test_allowed_user_passes_permission_check(
    client: TestClient, trip: Trip, endpoint: Endpoint
) -> None:
    """권한 표의 경계: 기기 권한은 비멤버, 멤버 권한은 일행, 방장 권한은 방장이 성공한다."""
    headers = {
        Access.DEVICE: trip.outsider,
        Access.MEMBER: trip.member,
        Access.HOST: trip.host,
    }[endpoint.access]

    response = trip.call(client, endpoint, headers)

    assert 200 <= response.status_code < 300, response.text


@pytest.mark.parametrize("endpoint", PUBLIC_ENDPOINTS, ids=str)
@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": f"Bearer {UNKNOWN_TOKEN}"}],
    ids=["no-token", "unknown-token"],
)
def test_public_endpoint_skips_device_authentication(
    client: TestClient, trip: Trip, endpoint: PublicEndpoint, headers: dict[str, str]
) -> None:
    response = trip.call(client, endpoint, headers)

    assert (response.status_code, response.headers["content-type"]) == (
        endpoint.status,
        endpoint.content_type,
    )
