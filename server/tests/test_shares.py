import os
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpcore2
import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from vamos.adapters.place_search import PlaceSuggestion, SearchRegion
from vamos.api.shares import Share
from vamos.core.errors import APIError, ErrorCode
from vamos.repositories import share_repo
from vamos.repositories.models import (
    Candidate,
    Place,
    Provider,
    Role,
    SharedItem,
    ShareStatus,
    Trip,
    TripMember,
)
from vamos.resolver import link_fetcher
from vamos.services import share_service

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
    count = db_session.scalar(select(func.count()).select_from(SharedItem)) or 0
    db_session.rollback()
    return count


class _ForbiddenPlaceSearch:
    allows_place_persistence = False

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        raise AssertionError("공유 저장 중 장소 검색을 불렀다")


@pytest.fixture
def no_external_calls(client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """공유 저장이 장소 검색, 링크 조회, 외부 HTTP 요청을 부르면 테스트가 실패한다(NFR-002).

    장소 검색 구현은 앱 수명주기가 정하므로 client가 앱을 시작한 뒤 바꾼다. Kakao Local과
    링크 조회는 모두 httpcore2 연결 풀로 요청을 보낸다.
    """

    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("공유 저장 중 외부 호출을 했다")

    monkeypatch.setattr(app.state, "place_search_provider", _ForbiddenPlaceSearch())
    monkeypatch.setattr(link_fetcher.FakeLinkMetadataFetcher, "fetch", forbidden)
    monkeypatch.setattr(link_fetcher.SafeLinkFetcher, "fetch", forbidden)
    monkeypatch.setattr(link_fetcher, "resolve_host", forbidden)
    monkeypatch.setattr(httpcore2.ConnectionPool, "handle_request", forbidden)


def test_create_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    no_external_calls: None,
) -> None:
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


def _error(response: httpx2.Response) -> tuple[int, str, str | None]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


def test_unauthenticated_share_rejects_invalid_body_with_401(
    client: TestClient, trip_id: str
) -> None:
    response = client.post(
        f"/v1/trips/{trip_id}/shares", content="{", headers={"Content-Type": "application/json"}
    )

    assert _error(response) == (401, "UNAUTHORIZED", None)


def test_share_checks_body_format_before_link(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    response = _share(client, trip_id, auth_headers, client_request_id="invalid", url="https://")

    assert _error(response) == (422, "INVALID_INPUT", "client_request_id")


@pytest.mark.parametrize("missing_trip", [False, True])
@pytest.mark.parametrize(
    ("fields", "error"),
    [
        ({"url": "https://"}, (400, "INVALID_URL", "url")),
        ({"url": " ", "text": " "}, (422, "INVALID_INPUT", "text")),
    ],
)
def test_share_checks_input_before_membership(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    missing_trip: bool,
    fields: dict[str, str],
    error: tuple[int, str, str],
) -> None:
    if missing_trip:
        trip_id = str(uuid4())
    else:
        auth_headers, _ = _register_device(client)

    assert _error(_share(client, trip_id, auth_headers, **fields)) == error


@pytest.mark.parametrize(
    "url",
    [
        "여기 가 보자",
        "www.instagram.com/p/XXXXXXXX/",
        "ftp://example.com/place",
        "https://user:secret@example.com/place",
        "https://",
        "https://example.com/" + "a" * 2029,  # 2049자
    ],
)
def test_share_rejects_url_that_is_not_link(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session, url: str
) -> None:
    response = _share(client, trip_id, auth_headers, url=url, text="○○커피")

    assert _error(response) == (400, "INVALID_URL", "url")
    assert response.json()["error"]["message"] == "링크를 찾지 못했어요. 장소명을 입력해 주세요."
    assert _share_count(db_session) == 0


def test_share_accepts_url_up_to_2048_characters(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    url = "https://example.com/" + "a" * 2028
    assert len(url) == 2048

    response = _share(client, trip_id, auth_headers, url=f"  {url}\n")

    assert response.status_code == 201
    assert response.json()["source_url"] == url


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"url": None, "text": None},
        {"url": "", "text": ""},
        {"url": "  ", "text": " \n\t"},
    ],
)
def test_share_rejects_empty_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    fields: dict[str, Any],
) -> None:
    response = _share(client, trip_id, auth_headers, **fields)

    assert _error(response) == (422, "INVALID_INPUT", "text")
    assert _share_count(db_session) == 0


@pytest.mark.parametrize("character", ["가", "😀"])
def test_share_text_length_counts_code_points(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    character: str,
) -> None:
    accepted = _share(client, trip_id, auth_headers, text=f"  {character * 2000}  ")
    rejected = _share(client, trip_id, auth_headers, text=character * 2001)

    assert accepted.status_code == 201
    assert accepted.json()["shared_text"] == character * 2000
    assert _error(rejected) == (422, "INVALID_INPUT", "text")
    assert _share_count(db_session) == 1


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"client_request_id": None}, "client_request_id"),
        ({"client_request_id": "0f8e"}, "client_request_id"),
        ({"client_request_id": 123}, "client_request_id"),
        ({"client_request_id": ""}, "client_request_id"),
        ({"url": 123}, "url"),
        ({"text": ["○○커피"]}, "text"),
        ({"text": "○○\x00커피"}, "text"),
    ],
)
def test_share_rejects_invalid_fields(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    fields: dict[str, Any],
    field: str,
) -> None:
    body = {"client_request_id": str(uuid4()), "text": "○○커피"} | fields
    response = client.post(f"/v1/trips/{trip_id}/shares", json=body, headers=auth_headers)

    assert _error(response) == (422, "INVALID_INPUT", field)
    assert _share_count(db_session) == 0


def test_share_requires_client_request_id(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    response = client.post(
        f"/v1/trips/{trip_id}/shares", json={"text": "○○커피"}, headers=auth_headers
    )
    padded = _share(client, trip_id, auth_headers, client_request_id=f" {uuid4()} ", text="○○커피")

    assert _error(response) == (422, "INVALID_INPUT", "client_request_id")
    assert padded.status_code == 201


def test_resent_share_returns_first_item(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    request_id = str(uuid4())
    first = _share(client, trip_id, auth_headers, client_request_id=request_id, text="○○커피")
    resent = _share(client, trip_id, auth_headers, client_request_id=request_id, text="○○커피")
    # MVP는 같은 요청 ID의 다른 본문을 거부하지 않고 처음 항목을 돌려준다(D22).
    changed = _share(
        client, trip_id, auth_headers, client_request_id=request_id, url=INSTAGRAM, text=None
    )

    assert first.status_code == 201
    assert resent.status_code == 200
    assert resent.json() == first.json()
    assert changed.status_code == 200
    assert changed.json() == first.json()
    assert _share_count(db_session) == 1


def test_same_place_name_with_new_request_id_is_new_item(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    first = _share(client, trip_id, auth_headers, text="○○커피 해운대점")
    second = _share(client, trip_id, auth_headers, text="○○커피 해운대점")

    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json()["share_id"] != second.json()["share_id"]
    assert second.json()["duplicate"] is False
    assert _share_count(db_session) == 2


def test_same_request_id_in_another_trip_is_new_item(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    trip_payload: dict[str, str],
) -> None:
    other = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    other_trip_id = other.json()["trip"]["trip_id"]
    request_id = str(uuid4())

    first = _share(client, trip_id, auth_headers, client_request_id=request_id, text="○○커피")
    second = _share(
        client, other_trip_id, auth_headers, client_request_id=request_id, text="○○커피"
    )

    assert (first.status_code, second.status_code) == (201, 201)
    assert second.json()["trip_id"] == other_trip_id


def _add_member(client: TestClient, db_session: Session, trip_id: str) -> dict[str, str]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname="일행", role=Role.MEMBER)
    )
    db_session.commit()
    return headers


def _set_status(
    db_session: Session, share_id: str, status: ShareStatus, candidate_id: UUID | None = None
) -> None:
    share = db_session.get(SharedItem, UUID(share_id))
    assert share is not None
    share.status = status
    share.candidate_id = candidate_id
    db_session.commit()


def _add_candidate(db_session: Session, trip_id: str) -> UUID:
    trip = db_session.get(Trip, UUID(trip_id))
    assert trip is not None
    place = Place(
        provider=Provider.KAKAO, provider_place_id="12345678", name="○○커피", lat=35.16, lng=129.16
    )
    db_session.add(place)
    db_session.flush()
    candidate = Candidate(
        trip_id=trip.id, place_id=place.id, added_by=trip.host_user_id, categories=["CAFE"]
    )
    db_session.add(candidate)
    db_session.flush()
    candidate_id = candidate.id
    # 커밋 뒤에 속성을 읽으면 새 트랜잭션이 열려 SQLite의 다른 연결이 쓰기를 기다린다.
    db_session.commit()
    return candidate_id


@pytest.mark.parametrize(
    "fields",
    [
        {"url": INSTAGRAM + "?igsh=second"},
        {"url": "HTTPS://WWW.INSTAGRAM.COM:443/p/XXXXXXXX/?utm_source=ig"},
        {"text": f"이 집 어때요? {INSTAGRAM}?igsh=third"},
    ],
)
def test_same_link_returns_existing_item(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    fields: dict[str, str],
) -> None:
    first = _share(client, trip_id, auth_headers, url=INSTAGRAM + "?igsh=first")
    member_headers = _add_member(client, db_session, trip_id)

    again = _share(client, trip_id, member_headers, **fields)

    assert first.status_code == 201
    assert again.status_code == 200
    assert again.json() == first.json() | {"duplicate": True}
    assert _share_count(db_session) == 1


@pytest.mark.parametrize(
    "status",
    [ShareStatus.RECEIVED, ShareStatus.NEEDS_CONFIRMATION, ShareStatus.NEEDS_INPUT],
)
def test_same_link_returns_unconfirmed_item_without_candidate(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    status: ShareStatus,
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=INSTAGRAM).json()["share_id"]
    _set_status(db_session, share_id, status)

    again = _share(client, trip_id, auth_headers, url=INSTAGRAM)

    assert again.status_code == 200
    body = again.json()
    assert (body["share_id"], body["status"], body["candidate_id"]) == (share_id, status, None)
    assert body["duplicate"] is True


def test_same_link_returns_confirmed_item_with_candidate(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=INSTAGRAM).json()["share_id"]
    candidate_id = _add_candidate(db_session, trip_id)
    _set_status(db_session, share_id, ShareStatus.CONFIRMED, candidate_id)

    again = _share(client, trip_id, auth_headers, url=INSTAGRAM + "?igsh=again")

    assert again.status_code == 200
    body = again.json()
    assert (body["share_id"], body["status"], body["duplicate"]) == (share_id, "CONFIRMED", True)
    assert body["candidate_id"] == str(candidate_id)


def test_discarded_link_is_saved_as_new_item(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=INSTAGRAM).json()["share_id"]
    _set_status(db_session, share_id, ShareStatus.DISCARDED)

    again = _share(client, trip_id, auth_headers, url=INSTAGRAM)

    assert again.status_code == 201
    assert again.json()["share_id"] != share_id
    assert (again.json()["status"], again.json()["duplicate"]) == ("RECEIVED", False)
    assert _share_count(db_session) == 2


def test_same_link_in_another_trip_is_new_item(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    trip_payload: dict[str, str],
) -> None:
    other = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    other_trip_id = other.json()["trip"]["trip_id"]

    first = _share(client, trip_id, auth_headers, url=INSTAGRAM)
    second = _share(client, other_trip_id, auth_headers, url=INSTAGRAM)

    assert (first.status_code, second.status_code) == (201, 201)


@pytest.mark.parametrize(
    ("lookup", "fields", "duplicate"),
    [
        ("find_kept_by_link", {"url": INSTAGRAM}, True),
        ("find_by_client_request_id", {"text": "○○커피"}, False),
    ],
)
def test_unique_conflict_returns_item_saved_by_other_request(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    lookup: str,
    fields: dict[str, str],
    duplicate: bool,
) -> None:
    """다른 요청이 조회와 저장 사이에 같은 항목을 먼저 저장해 유니크 제약에 걸린 경우."""
    request_id = str(uuid4())
    first = _share(client, trip_id, auth_headers, client_request_id=request_id, **fields)
    original = getattr(share_repo, lookup)
    calls = 0

    def miss_first_lookup(*args: Any) -> SharedItem | None:
        nonlocal calls
        calls += 1
        return None if calls == 1 else original(*args)

    monkeypatch.setattr(share_repo, lookup, miss_first_lookup)
    second_id = request_id if not duplicate else str(uuid4())
    second = _share(client, trip_id, auth_headers, client_request_id=second_id, **fields)

    assert calls == 2
    assert second.status_code == 200
    assert second.json() == first.json() | {"duplicate": duplicate}
    assert _share_count(db_session) == 1


@pytest.mark.parametrize(
    ("same_request_id", "fields", "duplicate"),
    [(False, {"url": INSTAGRAM}, True), (True, {"text": "○○커피"}, False)],
)
def test_concurrent_first_saves_keep_one_item(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    same_request_id: bool,
    fields: dict[str, str],
    duplicate: bool,
) -> None:
    """두 요청이 모두 기존 항목을 찾지 못한 뒤 동시에 저장한다."""
    barrier = threading.Barrier(2, timeout=10)
    count_lock = threading.Lock()
    insert_calls = 0
    add_share = share_repo.add_share

    def add_after_both_looked_up(db: Session, share: SharedItem) -> None:
        nonlocal insert_calls
        with count_lock:
            insert_calls += 1
            first_attempt = insert_calls <= 2
        if first_attempt:
            barrier.wait()
        add_share(db, share)

    monkeypatch.setattr(share_repo, "add_share", add_after_both_looked_up)
    request_ids = [str(uuid4())] * 2 if same_request_id else [str(uuid4()), str(uuid4())]

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda request_id: _share(
                    client, trip_id, auth_headers, client_request_id=request_id, **fields
                ),
                request_ids,
            )
        )

    assert sorted(response.status_code for response in responses) == [200, 201]
    assert len({response.json()["share_id"] for response in responses}) == 1
    saved_again = next(response for response in responses if response.status_code == 200)
    assert saved_again.json()["duplicate"] is duplicate
    assert _share_count(db_session) == 1


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="PostgreSQL 부분 유니크 인덱스 경합"
)
def test_concurrent_save_retries_when_conflicting_link_is_discarded(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_id = uuid4()
    add_share = share_repo.add_share
    first_attempt = True
    responses = []

    def add_while_other_request_saves_and_discards(db: Session, share: SharedItem) -> None:
        nonlocal first_attempt
        if share.client_request_id != request_id or not first_attempt:
            add_share(db, share)
            return

        first_attempt = False
        first = _share(client, trip_id, auth_headers, url=INSTAGRAM)
        responses.append(first)
        try:
            add_share(db, share)
        except IntegrityError:
            responses.append(_discard(client, first.json()["share_id"], auth_headers))
            raise

    monkeypatch.setattr(share_repo, "add_share", add_while_other_request_saves_and_discards)
    second = _share(client, trip_id, auth_headers, client_request_id=str(request_id), url=INSTAGRAM)

    assert [response.status_code for response in [*responses, second]] == [201, 200, 201]
    first_id = responses[0].json()["share_id"]
    second_id = second.json()["share_id"]
    assert second_id != first_id
    assert second.json()["duplicate"] is False
    assert dict(db_session.execute(select(SharedItem.id, SharedItem.status)).all()) == {
        UUID(first_id): ShareStatus.DISCARDED,
        UUID(second_id): ShareStatus.RECEIVED,
    }


@pytest.fixture
def shares_by_status(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> dict[ShareStatus, str]:
    """상태마다 공유 항목을 하나씩 만든다. 앞의 상태일수록 먼저 만든 항목이다."""
    candidate_id = _add_candidate(db_session, trip_id)
    member_headers = _add_member(client, db_session, trip_id)
    share_ids = {}
    for index, status in enumerate(ShareStatus):
        headers = member_headers if index % 2 else auth_headers
        share_id = _share(client, trip_id, headers, text=f"장소 {index}").json()["share_id"]
        confirmed = status == ShareStatus.CONFIRMED
        _set_status(db_session, share_id, status, candidate_id if confirmed else None)
        share = db_session.get(SharedItem, UUID(share_id))
        assert share is not None
        share.created_at = datetime(2026, 12, 1, 10, index, tzinfo=UTC)
        db_session.commit()
        share_ids[status] = share_id
    return share_ids


def _listed(response: httpx2.Response) -> list[str]:
    assert response.status_code == 200
    return [share["share_id"] for share in response.json()["shares"]]


def test_list_shares_without_filter_hides_discarded(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    shares_by_status: dict[ShareStatus, str],
) -> None:
    response = client.get(f"/v1/trips/{trip_id}/shares", headers=auth_headers)

    expected = [shares_by_status[status] for status in reversed(ShareStatus)]
    assert _listed(response) == [
        share_id for share_id in expected if share_id != shares_by_status[ShareStatus.DISCARDED]
    ]
    shares = response.json()["shares"]
    assert [share["shared_by"]["nickname"] for share in shares] == ["일행", "서윤", "일행", "서윤"]
    assert shares[0]["status"] == "CONFIRMED"
    assert shares[0]["candidate_id"] is not None
    assert "duplicate" not in shares[0]


@pytest.mark.parametrize(
    "statuses",
    [
        [ShareStatus.RECEIVED, ShareStatus.NEEDS_CONFIRMATION, ShareStatus.NEEDS_INPUT],
        [ShareStatus.DISCARDED],
        [ShareStatus.CONFIRMED, ShareStatus.DISCARDED],
        [ShareStatus.NEEDS_INPUT, ShareStatus.NEEDS_INPUT],
    ],
)
def test_list_shares_filters_by_statuses(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    shares_by_status: dict[ShareStatus, str],
    statuses: list[ShareStatus],
) -> None:
    response = client.get(
        f"/v1/trips/{trip_id}/shares", params={"status": statuses}, headers=auth_headers
    )

    expected = [shares_by_status[status] for status in reversed(ShareStatus) if status in statuses]
    assert _listed(response) == expected
    assert {share["status"] for share in response.json()["shares"]} == set(statuses)


@pytest.mark.parametrize("value", ["UNKNOWN", "received", ""])
def test_list_shares_rejects_unknown_status(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, value: str
) -> None:
    response = client.get(
        f"/v1/trips/{trip_id}/shares",
        params={"status": ["RECEIVED", value]},
        headers=auth_headers,
    )

    assert _error(response) == (422, "INVALID_INPUT", "status")


def test_list_shares_of_trip_only(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    trip_payload: dict[str, str],
) -> None:
    other = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    other_trip_id = other.json()["trip"]["trip_id"]
    share_id = _share(client, trip_id, auth_headers, text="○○커피").json()["share_id"]

    assert _listed(client.get(f"/v1/trips/{trip_id}/shares", headers=auth_headers)) == [share_id]
    assert _listed(client.get(f"/v1/trips/{other_trip_id}/shares", headers=auth_headers)) == []


def test_list_shares_requires_membership(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    outsider_headers, _ = _register_device(client)

    outsider = client.get(f"/v1/trips/{trip_id}/shares", headers=outsider_headers)
    missing = client.get(f"/v1/trips/{uuid4()}/shares", headers=auth_headers)
    anonymous = client.get(f"/v1/trips/{trip_id}/shares")

    assert _error(outsider) == (403, "NOT_A_MEMBER", None)
    assert _error(missing) == (404, "NOT_FOUND", None)
    assert _error(anonymous) == (401, "UNAUTHORIZED", None)


def _discard(client: TestClient, share_id: str, headers: dict[str, str]) -> httpx2.Response:
    return client.post(f"/v1/shares/{share_id}/discard", headers=headers)


@pytest.mark.parametrize(
    "status",
    [ShareStatus.RECEIVED, ShareStatus.NEEDS_CONFIRMATION, ShareStatus.NEEDS_INPUT],
)
def test_discard_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    status: ShareStatus,
) -> None:
    saved = _share(client, trip_id, auth_headers, url=INSTAGRAM).json()
    _set_status(db_session, saved["share_id"], status)
    member_headers = _add_member(client, db_session, trip_id)

    response = _discard(client, saved["share_id"], member_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "DISCARDED"
    assert {key: value for key, value in body.items() if key not in ("status", "updated_at")} == {
        key: value
        for key, value in saved.items()
        if key not in ("status", "updated_at", "duplicate")
    }
    assert datetime.fromisoformat(body["updated_at"]) > datetime.fromisoformat(saved["updated_at"])
    assert _listed(client.get(f"/v1/trips/{trip_id}/shares", headers=auth_headers)) == []


def test_discard_discarded_share_changes_nothing(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="○○커피").json()["share_id"]
    first = _discard(client, share_id, auth_headers)

    again = _discard(client, share_id, auth_headers)

    assert again.status_code == 200
    assert again.json() == first.json()


def test_discarded_link_can_be_shared_again(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=INSTAGRAM).json()["share_id"]
    assert _discard(client, share_id, auth_headers).status_code == 200

    again = _share(client, trip_id, auth_headers, url=INSTAGRAM)

    assert again.status_code == 201
    assert again.json()["share_id"] != share_id


def test_discard_requires_membership(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="○○커피").json()["share_id"]
    outsider_headers, _ = _register_device(client)

    outsider = _discard(client, share_id, outsider_headers)
    missing = _discard(client, str(uuid4()), auth_headers)
    anonymous = _discard(client, share_id, {})
    malformed = _discard(client, "not-a-uuid", auth_headers)

    assert _error(outsider) == (403, "NOT_A_MEMBER", None)
    assert _error(missing) == (404, "NOT_FOUND", None)
    assert _error(anonymous) == (401, "UNAUTHORIZED", None)
    assert _error(malformed) == (422, "INVALID_INPUT", "share_id")
    share = db_session.get(SharedItem, UUID(share_id))
    assert share is not None
    assert share.status == ShareStatus.RECEIVED


def test_discard_checks_membership_before_locking_share(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="○○커피").json()["share_id"]
    outsider_headers, _ = _register_device(client)
    get_share_for_update = share_repo.get_share_for_update
    locked_shares = []

    def record_lock(db: Session, share_id: UUID) -> SharedItem | None:
        locked_shares.append(share_id)
        return get_share_for_update(db, share_id)

    monkeypatch.setattr(share_repo, "get_share_for_update", record_lock)

    assert _error(_discard(client, share_id, outsider_headers)) == (403, "NOT_A_MEMBER", None)
    assert locked_shares == []
    assert _discard(client, share_id, auth_headers).status_code == 200
    assert locked_shares == [UUID(share_id)]


def test_discard_confirmed_share_is_invalid_state(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, db_session: Session
) -> None:
    share_id = _share(client, trip_id, auth_headers, url=INSTAGRAM).json()["share_id"]
    candidate_id = _add_candidate(db_session, trip_id)
    _set_status(db_session, share_id, ShareStatus.CONFIRMED, candidate_id)

    response = _discard(client, share_id, auth_headers)

    assert _error(response) == (409, "INVALID_STATE", None)
    assert response.json()["error"]["message"] == "이미 처리된 항목이에요."
    db_session.expire_all()
    share = db_session.get(SharedItem, UUID(share_id))
    assert share is not None
    assert (share.status, share.candidate_id) == (ShareStatus.CONFIRMED, candidate_id)


def test_direct_shared_text_is_normalized(
    trip_id: str,
    db_session: Session,
) -> None:
    trip = db_session.get_one(Trip, UUID(trip_id))
    with pytest.raises(APIError) as error:
        share_service.create_share(
            db_session,
            trip.id,
            trip.host_user_id,
            client_request_id=uuid4(),
            url=None,
            text="  ",
        )
    assert error.value.code == ErrorCode.INVALID_INPUT


@pytest.mark.parametrize("operation", ["create", "discard"])
def test_share_response_reads_nickname_before_commit_and_reuses_loaded_fields(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="○○커피").json()["share_id"]
    steps: list[str] = []
    get_nickname = share_repo.get_sharer_nickname
    commit = Session.commit

    def read_nickname(db: Session, share: SharedItem) -> str:
        steps.append("nickname")
        return get_nickname(db, share)

    def record_commit(db: Session) -> None:
        commit(db)
        steps.append("commit")

    def record_queries(*args: object) -> None:
        if "commit" in steps:
            steps.append("query after commit")

    monkeypatch.setattr(share_repo, "get_sharer_nickname", read_nickname)
    monkeypatch.setattr(Session, "commit", record_commit)
    event.listen(db_engine, "before_cursor_execute", record_queries)
    try:
        response = (
            _share(client, trip_id, auth_headers, text="바모스커피")
            if operation == "create"
            else _discard(client, share_id, auth_headers)
        )
    finally:
        event.remove(db_engine, "before_cursor_execute", record_queries)

    assert response.status_code == (201 if operation == "create" else 200)
    assert response.json()["shared_by"]["nickname"] == "서윤"
    assert steps == ["nickname", "commit"]


def test_create_share_constructs_saved_response_without_model_dump(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reject_round_trip(*args: object, **kwargs: object) -> None:
        raise AssertionError("Share endpoint serialized an intermediate model")

    monkeypatch.setattr(Share, "model_dump", reject_round_trip)
    response = _share(client, trip_id, auth_headers, text="○○커피")
    assert response.status_code == 201
    assert response.json()["duplicate"] is False


def test_create_share_does_not_recover_unrelated_unique_constraint(
    trip_id: str, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = 0
    trip = db_session.get_one(Trip, UUID(trip_id))
    original = sqlite3.IntegrityError("UNIQUE constraint failed: shared_items.id")
    original.sqlite_errorcode = sqlite3.SQLITE_CONSTRAINT_UNIQUE
    failure = IntegrityError("INSERT", {}, original)

    def fail_insert(db: Session, share: SharedItem) -> None:
        raise failure

    def lookup(db: Session, trip_id: UUID, client_request_id: UUID) -> SharedItem | None:
        nonlocal attempts
        attempts += 1
        return None

    monkeypatch.setattr(share_repo, "add_share", fail_insert)
    monkeypatch.setattr(share_repo, "find_by_client_request_id", lookup)
    with pytest.raises(IntegrityError) as error:
        share_service.create_share(
            db_session,
            trip.id,
            trip.host_user_id,
            client_request_id=uuid4(),
            url=None,
            text="커피",
        )
    assert error.value is failure
    assert attempts == 1


@pytest.mark.parametrize(
    ("failures", "code", "expected"),
    [
        (3, sqlite3.SQLITE_BUSY_SNAPSHOT, 200),
        (4, sqlite3.SQLITE_BUSY, 500),
        (1, sqlite3.SQLITE_LOCKED, 500),
    ],
)
def test_discard_retries_only_sqlite_busy_after_rollback(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    failures: int,
    code: int,
    expected: int,
) -> None:
    share_id = _share(client, trip_id, auth_headers, text="커피").json()["share_id"]
    actions: list[str] = []
    lock = share_repo.get_share_for_update
    commit = Session.commit
    rollback = Session.rollback
    original = sqlite3.OperationalError("database is busy")
    original.sqlite_errorcode = code

    def record_lock(db: Session, share_id: UUID) -> SharedItem | None:
        actions.append("lock")
        return lock(db, share_id)

    def fail_commit(db: Session) -> None:
        if actions.count("fail") < failures:
            actions.append("fail")
            raise OperationalError("COMMIT", {}, original)
        actions.append("commit")
        commit(db)

    def record_rollback(db: Session) -> None:
        actions.append("rollback")
        rollback(db)

    with monkeypatch.context() as ctx:
        ctx.setattr(share_repo, "get_share_for_update", record_lock)
        ctx.setattr(Session, "commit", fail_commit)
        ctx.setattr(Session, "rollback", record_rollback)
        response = _discard(client, share_id, auth_headers)

    assert response.status_code == expected
    retried = ["lock", "fail", "rollback"] * failures
    assert actions[: len(retried)] == retried
    share = db_session.get_one(SharedItem, UUID(share_id))
    if expected == 200:
        assert actions == [*retried, "lock", "commit"]
        assert share.status == ShareStatus.DISCARDED
    else:
        assert "commit" not in actions
        assert share.status == ShareStatus.RECEIVED
