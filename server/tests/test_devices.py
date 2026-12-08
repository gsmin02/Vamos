import base64
import hashlib
import re
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.core.auth import CurrentUserId, route_path
from vamos.core.rate_limit import (
    DEVICE_REGISTRATION_WINDOW_SECONDS,
    DEVICE_REGISTRATIONS_PER_WINDOW,
    RateLimiter,
)
from vamos.repositories.models import User


def test_register_device_returns_token_and_stores_hash(
    client: TestClient, db_session: Session
) -> None:
    response = client.post("/v1/devices")

    assert response.status_code == 201
    body = response.json()
    assert body.keys() == {"user_id", "device_token"}
    user_id = UUID(body["user_id"])
    token = body["device_token"]
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
    assert len(base64.urlsafe_b64decode(token + "=")) == 32

    user = db_session.scalars(select(User)).one()
    assert user.id == user_id
    assert user.device_token_hash == hashlib.sha256(token.encode()).hexdigest()


def test_registrations_issue_distinct_users_and_tokens(client: TestClient) -> None:
    first = client.post("/v1/devices")
    second = client.post("/v1/devices")

    assert first.status_code == second.status_code == 201
    assert first.json()["user_id"] != second.json()["user_id"]
    assert first.json()["device_token"] != second.json()["device_token"]


class FakeClock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def _user_count(db_session: Session) -> int:
    db_session.expire_all()
    count = db_session.scalar(select(func.count()).select_from(User)) or 0
    db_session.rollback()
    return count


def test_device_registration_is_limited_per_client_address(
    app: FastAPI, db_session: Session
) -> None:
    """R-2. 기기를 새로 등록해 사용자별 호출 제한을 우회하지 못하게 주소별로 등록 수를 제한한다."""
    clock = FakeClock()
    app.state.device_rate_limiter = RateLimiter(
        DEVICE_REGISTRATIONS_PER_WINDOW, DEVICE_REGISTRATION_WINDOW_SECONDS, clock=clock
    )
    with TestClient(app, client=("203.0.113.1", 50000)) as client:
        for _ in range(DEVICE_REGISTRATIONS_PER_WINDOW):
            assert client.post("/v1/devices").status_code == 201

        blocked = client.post("/v1/devices")
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"
        assert blocked.headers["Retry-After"] == str(DEVICE_REGISTRATION_WINDOW_SECONDS)
        assert _user_count(db_session) == DEVICE_REGISTRATIONS_PER_WINDOW

        with TestClient(app, client=("203.0.113.2", 50000)) as other_client:
            assert other_client.post("/v1/devices").status_code == 201

        clock.now = DEVICE_REGISTRATION_WINDOW_SECONDS
        assert client.post("/v1/devices").status_code == 201


@pytest.mark.parametrize(
    ("addresses", "blocked", "other"),
    [
        (
            [f"2001:db8:0:1::{index:x}" for index in range(1, 11)],
            "2001:db8:0:1:ffff:ffff:ffff:ffff",
            "2001:db8:0:2::1",
        ),
        (["::ffff:203.0.113.1"] * 5 + ["203.0.113.1"] * 5, "203.0.113.1", "203.0.113.2"),
    ],
    ids=["ipv6_same_64", "ipv4_mapped"],
)
def test_device_registration_groups_ipv6_by_64_prefix(
    app: FastAPI, addresses: list[str], blocked: str, other: str
) -> None:
    """IPv6는 /64 하나를 통째로 받는 경우가 많아 같은 /64의 주소가 한도를 나눠 쓴다(D49).

    IPv4 매핑 주소(::ffff:a.b.c.d)는 그 IPv4 주소와 같은 한도를 쓴다.
    """
    app.state.device_rate_limiter = RateLimiter(
        DEVICE_REGISTRATIONS_PER_WINDOW, DEVICE_REGISTRATION_WINDOW_SECONDS, clock=FakeClock()
    )

    def register(address: str) -> int:
        with TestClient(app, client=(address, 50000)) as client:
            return client.post("/v1/devices").status_code

    assert [register(address) for address in addresses] == [201] * len(addresses)
    assert register(blocked) == 429
    assert register(other) == 201


@pytest.mark.parametrize("scheme", ["Bearer ", "bearer  "])
def test_bearer_token_identifies_the_registered_user(
    app: FastAPI, client: TestClient, scheme: str
) -> None:
    @app.get("/v1/auth-check")
    def auth_check(user_id: CurrentUserId) -> dict[str, UUID]:
        return {"user_id": user_id}

    registered = client.post("/v1/devices").json()
    client.post("/v1/devices")

    response = client.get(
        "/v1/auth-check", headers={"Authorization": scheme + registered["device_token"]}
    )

    assert response.status_code == 200
    assert response.json() == {"user_id": registered["user_id"]}


class Payload(BaseModel):
    name: str


@pytest.fixture
def protected_client(app: FastAPI, client: TestClient) -> TestClient:
    @app.post("/v1/protected")
    def protected(payload: Payload, user_id: CurrentUserId) -> dict[str, str]:
        return {"name": payload.name, "user_id": str(user_id)}

    return client


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [("Authorization", "Bearer")],
        [("Authorization", "Basic invalid")],
        [("Authorization", "Bearer invalid")],
        [("Authorization", f"Bearer {'A' * 43}")],
        [("Authorization", "Bearer invalid"), ("Authorization", "Bearer invalid")],
    ],
)
def test_missing_or_invalid_token_returns_401_before_body_validation(
    protected_client: TestClient, headers: list[tuple[str, str]]
) -> None:
    response = protected_client.post(
        "/v1/protected",
        content='{"name":',
        headers=[*headers, ("Content-Type", "application/json")],
    )

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {
        "error": {"code": "UNAUTHORIZED", "message": "다시 시작해 주세요.", "field": None}
    }


def test_valid_token_allows_request_validation(
    protected_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = protected_client.post("/v1/protected", json={}, headers=auth_headers)

    assert response.status_code == 422
    assert response.json()["error"]["field"] == "name"


@pytest.mark.parametrize(
    ("authenticated", "status", "code"),
    [(True, 422, "INVALID_INPUT"), (False, 401, "UNAUTHORIZED")],
)
def test_undecodable_json_respects_authentication_order(
    protected_client: TestClient,
    auth_headers: dict[str, str],
    authenticated: bool,
    status: int,
    code: str,
) -> None:
    headers = {"Content-Type": "application/json"}
    if authenticated:
        headers.update(auth_headers)

    response = protected_client.post("/v1/protected", content=b'{"name":"\xff"}', headers=headers)

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["field"] is None
    if not authenticated:
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_authentication_precedes_route_errors(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    assert client.get("/v1/devices").status_code == 401
    assert client.get("/v1/missing").status_code == 401
    assert client.get("/v1/missing", headers=auth_headers).status_code == 404


def test_authenticated_request_with_unsupported_method_returns_405(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.get("/v1/devices", headers=auth_headers)

    assert response.status_code == 405
    assert response.headers["Allow"] == "POST"
    assert response.json() == {
        "error": {"code": "INVALID_INPUT", "message": "입력값을 확인해 주세요.", "field": None}
    }


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        ({"path": "/v1/trips"}, "/v1/trips"),
        ({"path": "/v1/trips", "root_path": ""}, "/v1/trips"),
        ({"path": "/api/v1/trips", "root_path": "/api"}, "/v1/trips"),
        ({"path": "/api", "root_path": "/api"}, ""),
        ({"path": "/apiv1/trips", "root_path": "/api"}, "/apiv1/trips"),
        ({"path": "/v1/trips", "root_path": "/api"}, "/v1/trips"),
    ],
)
def test_route_path_strips_root_path(scope: dict[str, str], expected: str) -> None:
    """인증 경계는 앱 마운트 경로(root_path)를 뺀 라우팅 경로로 판단한다."""
    assert route_path({"type": "http", **scope}) == expected


# 프록시가 마운트 경로를 남겨 두면 ASGI 명세대로 `path`에 root_path가 함께 들어온다.
@pytest.mark.parametrize("prefix", ["", "/api"])
def test_authentication_applies_below_root_path(app: FastAPI, prefix: str) -> None:
    with TestClient(app, root_path="/api") as client:
        assert client.get(f"{prefix}/v1/trips").status_code == 401
        registered = client.post(f"{prefix}/v1/devices")
        assert registered.status_code == 201
        headers = {"Authorization": f"Bearer {registered.json()['device_token']}"}
        assert client.get(f"{prefix}/v1/trips", headers=headers).status_code == 200
