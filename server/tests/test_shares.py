import socket
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vamos.adapters.place_search import PlaceSuggestion, SearchRegion
from vamos.repositories.models import Role, SharedItem, TripMember
from vamos.resolver import link_fetcher

INSTAGRAM = "https://www.instagram.com/p/XXXXXXXX/"


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


def _share(
    client: TestClient,
    trip_id: str,
    headers: dict[str, str],
    *,
    client_request_id: str | None = None,
    **fields: Any,
) -> httpx2.Response:
    body = {"client_request_id": client_request_id or str(uuid4()), **fields}
    return client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=headers)


def _share_count(db_session: Session) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(SharedItem)) or 0


class _ForbiddenPlaceSearch:
    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        raise AssertionError("공유 저장 중 장소 검색을 불렀다")


@pytest.fixture
def no_external_calls(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """공유 저장이 장소 검색, 링크 조회, DNS 조회를 부르면 테스트가 실패한다(NFR-002)."""

    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("공유 저장 중 외부 호출을 했다")

    monkeypatch.setattr(link_fetcher.FakeLinkMetadataFetcher, "fetch", forbidden)
    monkeypatch.setattr(link_fetcher.SafeLinkFetcher, "fetch", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def test_create_share(
    client: TestClient,
    app: FastAPI,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    no_external_calls: None,
) -> None:
    app.state.place_search_provider = _ForbiddenPlaceSearch()
    request_id = str(uuid4())
    response = _share(
        client,
        trip_id,
        auth_headers,
        client_request_id=request_id,
        url=INSTAGRAM + "?igsh=abc",
        text="여기 가 보자",
    )

    assert response.status_code == 201
    body = response.json()
    share = db_session.get(SharedItem, UUID(body["share_id"]))
    assert share is not None
    assert share.client_request_id == UUID(request_id)
    assert share.normalized_url == INSTAGRAM
    assert body == {
        "share_id": str(share.id),
        "trip_id": trip_id,
        "status": "RECEIVED",
        "source_type": "INSTAGRAM",
        "source_url": INSTAGRAM + "?igsh=abc",
        "shared_text": "여기 가 보자",
        "meta_title": None,
        "clues": [],
        "fail_reason": None,
        "candidate_id": None,
        "shared_by": {"user_id": str(share.shared_by), "nickname": "서윤"},
        "created_at": body["created_at"],
        "updated_at": body["created_at"],
        "duplicate": False,
    }
    assert datetime.fromisoformat(body["created_at"]) == share.created_at


@pytest.mark.parametrize(
    ("text", "source_type", "source_url"),
    [
        (
            "[네이버 지도]\n○○커피 해운대점\nhttps://naver.me/AbCdEf12",
            "NAVER_MAP",
            "https://naver.me/AbCdEf12",
        ),
        ("○○커피 해운대점", "OTHER", None),
    ],
)
def test_share_without_url_uses_first_link_in_text(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    no_external_calls: None,
    text: str,
    source_type: str,
    source_url: str | None,
) -> None:
    response = _share(client, trip_id, auth_headers, text=text)

    assert response.status_code == 201
    body = response.json()
    assert (body["source_type"], body["source_url"], body["shared_text"]) == (
        source_type,
        source_url,
        text,
    )


def test_member_shares_under_own_nickname(
    client: TestClient, trip_id: str, db_session: Session
) -> None:
    member_headers, member_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=member_id, nickname="일행", role=Role.MEMBER)
    )
    db_session.commit()

    response = _share(client, trip_id, member_headers, text="○○커피")

    assert response.status_code == 201
    assert response.json()["shared_by"] == {"user_id": str(member_id), "nickname": "일행"}


def test_share_requires_membership(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    outsider_headers, _ = _register_device(client)

    outsider = _share(client, trip_id, outsider_headers, url=INSTAGRAM)
    missing = _share(client, str(uuid4()), auth_headers, url=INSTAGRAM)
    anonymous = _share(client, trip_id, {}, url=INSTAGRAM)

    assert (outsider.status_code, outsider.json()["error"]["code"]) == (403, "NOT_A_MEMBER")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "NOT_FOUND")
    assert (anonymous.status_code, anonymous.json()["error"]["code"]) == (401, "UNAUTHORIZED")
    assert _share_count(db_session) == 0
