"""S-04 초대와 참여."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from vamos.repositories.models import Role, Trip, TripMember
from vamos.services.invite_service import hash_invite_token


@pytest.fixture
def created(
    client: TestClient, auth_headers: dict[str, str], trip_payload: dict[str, str]
) -> dict[str, Any]:
    """방장이 만든 여행방과 첫 초대(`POST /v1/trips` 응답)."""
    response = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


@pytest.fixture
def other_headers(client: TestClient) -> dict[str, str]:
    """방장이 아닌 두 번째 기기."""
    response = client.post("/v1/devices")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['device_token']}"}


@pytest.fixture
def member_headers(
    client: TestClient, created: dict[str, Any], db_session: Session
) -> dict[str, str]:
    """방장이 만든 여행방에 일행(MEMBER)으로 들어 있는 기기."""
    response = client.post("/v1/devices")
    assert response.status_code == 201
    db_session.add(
        TripMember(
            trip_id=UUID(created["trip"]["trip_id"]),
            user_id=UUID(response.json()["user_id"]),
            nickname="민준",
            role=Role.MEMBER,
        )
    )
    db_session.commit()
    return {"Authorization": f"Bearer {response.json()['device_token']}"}


def _reissue_path(created: dict[str, Any]) -> str:
    return f"/v1/trips/{created['trip']['trip_id']}/invite"


@pytest.mark.parametrize(
    ("public_base_url", "expected_prefix"),
    [
        ("https://vamos.example.com", "https://vamos.example.com/i/"),
        ("https://vamos.example.com/", "https://vamos.example.com/i/"),
        ("https://abc.trycloudflare.com/vamos/", "https://abc.trycloudflare.com/vamos/i/"),
    ],
)
def test_reissue_invite(
    client: TestClient,
    auth_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    public_base_url: str,
    expected_prefix: str,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", public_base_url)
    old_token = created["invite"]["token"]

    response = client.post(_reissue_path(created), headers=auth_headers)

    assert response.status_code == 200
    invite = response.json()
    assert set(invite) == {"token", "url", "expires_at"}
    assert invite["token"] != old_token
    assert invite["url"] == f"{expected_prefix}{invite['token']}"
    expires_at = datetime.fromisoformat(invite["expires_at"])
    assert (
        timedelta(days=30) - timedelta(minutes=1)
        < expires_at - datetime.now(expires_at.tzinfo)
        <= timedelta(days=30)
    )

    trip = db_session.get(Trip, UUID(created["trip"]["trip_id"]))
    assert trip is not None
    assert trip.invite_token_hash == hash_invite_token(invite["token"])
    assert trip.invite_token_hash != hash_invite_token(old_token)
    assert trip.invite_expires_at == expires_at


def test_reissue_invite_errors(
    client: TestClient,
    auth_headers: dict[str, str],
    other_headers: dict[str, str],
    created: dict[str, Any],
) -> None:
    assert client.post(_reissue_path(created)).status_code == 401

    response = client.post(_reissue_path(created), headers=other_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "NOT_A_MEMBER"

    response = client.post(f"/v1/trips/{uuid4()}/invite", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_reissue_invite_host_only(
    client: TestClient,
    member_headers: dict[str, str],
    created: dict[str, Any],
    db_session: Session,
) -> None:
    trip = db_session.get(Trip, UUID(created["trip"]["trip_id"]))
    assert trip is not None
    token_hash = trip.invite_token_hash

    response = client.post(_reissue_path(created), headers=member_headers)

    assert response.status_code == 403
    assert response.json()["error"] == {
        "code": "HOST_ONLY",
        "message": "방장만 할 수 있어요.",
        "field": None,
    }
    db_session.refresh(trip)
    assert trip.invite_token_hash == token_hash
