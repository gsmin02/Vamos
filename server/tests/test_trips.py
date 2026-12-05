import base64
import hashlib
from datetime import datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from vamos.core.regions import REGIONS
from vamos.repositories.models import Role, Trip, TripMember


def test_regions(client: TestClient, auth_headers: dict[str, str]) -> None:
    assert client.get("/v1/regions").status_code == 401
    response = client.get("/v1/regions", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "regions": [{"code": code, "name": region.name} for code, region in REGIONS.items()]
    }
    assert len(REGIONS) == 23
    busan = REGIONS["BUSAN"]
    assert busan.name == "부산"
    assert busan.rect is not None
    assert busan.rect.min_lng < 129.0756 < busan.rect.max_lng
    assert busan.rect.min_lat < 35.1796 < busan.rect.max_lat


def test_create_trip(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://vamos.example.com/")
    response = client.post("/v1/trips", headers=auth_headers, json=trip_payload)

    assert response.status_code == 201
    trip = response.json()["trip"]
    invite = response.json()["invite"]
    assert len(base64.urlsafe_b64decode(invite["token"] + "=" * (-len(invite["token"]) % 4))) >= 16
    assert invite["url"] == f"https://vamos.example.com/i/{invite['token']}"
    assert datetime.fromisoformat(invite["expires_at"]) - datetime.fromisoformat(
        trip["created_at"]
    ) == timedelta(days=30)

    saved_trip = db_session.get(Trip, UUID(trip["trip_id"]))
    assert saved_trip is not None
    assert saved_trip.invite_token_hash == hashlib.sha256(invite["token"].encode()).hexdigest()
    assert saved_trip.invite_expires_at == datetime.fromisoformat(invite["expires_at"])
    host = db_session.get(TripMember, (saved_trip.id, saved_trip.host_user_id))
    assert host is not None
    assert host.role == Role.HOST
    assert trip == {
        "trip_id": str(saved_trip.id),
        "name": trip_payload["name"],
        "region_code": "BUSAN",
        "region_name": "부산",
        "start_date": None,
        "end_date": None,
        "my_role": "HOST",
        "members": [
            {
                "user_id": str(host.user_id),
                "nickname": trip_payload["nickname"],
                "role": "HOST",
                "joined_at": trip["created_at"],
            }
        ],
        "candidate_count": 0,
        "confirmed_count": 0,
        "unresolved_count": 0,
        "created_at": trip["created_at"],
    }
