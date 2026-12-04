import base64
import hashlib
import re
from uuid import UUID

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.core.auth import authenticate_device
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


@pytest.mark.parametrize("scheme", ["Bearer ", "bearer  "])
def test_bearer_token_identifies_the_registered_user(
    app: FastAPI, client: TestClient, scheme: str
) -> None:
    @app.get("/auth-check")
    async def auth_check(request: Request) -> dict[str, UUID | None]:
        return {"user_id": await authenticate_device(request)}

    registered = client.post("/v1/devices").json()
    client.post("/v1/devices")

    response = client.get(
        "/auth-check", headers={"Authorization": scheme + registered["device_token"]}
    )

    assert response.status_code == 200
    assert response.json() == {"user_id": registered["user_id"]}
