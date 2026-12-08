import base64
import hashlib
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.adapters.place_search import Rect
from vamos.api import invites as invites_api
from vamos.api import trips as trips_api
from vamos.core.config import get_settings
from vamos.core.regions import REGIONS
from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Place,
    Provider,
    Role,
    SharedItem,
    ShareStatus,
    SourceType,
    Trip,
    TripMember,
)
from vamos.services import invite_service

# D36: 시·도 17곳 뒤에 관광 도시 6곳을 표시한다.
EXPECTED_REGIONS = [
    ("SEOUL", "서울"),
    ("BUSAN", "부산"),
    ("DAEGU", "대구"),
    ("INCHEON", "인천"),
    ("GWANGJU", "광주"),
    ("DAEJEON", "대전"),
    ("ULSAN", "울산"),
    ("SEJONG", "세종"),
    ("GYEONGGI", "경기"),
    ("GANGWON", "강원"),
    ("CHUNGBUK", "충북"),
    ("CHUNGNAM", "충남"),
    ("JEONBUK", "전북"),
    ("JEONNAM", "전남"),
    ("GYEONGBUK", "경북"),
    ("GYEONGNAM", "경남"),
    ("JEJU", "제주"),
    ("GANGNEUNG", "강릉"),
    ("GYEONGJU", "경주"),
    ("SOKCHO", "속초"),
    ("YEOSU", "여수"),
    ("JEONJU", "전주"),
    ("TONGYEONG", "통영"),
]


def test_regions(client: TestClient, auth_headers: dict[str, str]) -> None:
    assert client.get("/v1/regions").status_code == 401
    response = client.get("/v1/regions", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "regions": [{"code": code, "name": name} for code, name in EXPECTED_REGIONS]
    }


def test_region_search_rects() -> None:
    assert len(EXPECTED_REGIONS) == 23
    assert [(code, region.name) for code, region in REGIONS.items()] == EXPECTED_REGIONS
    for code, region in REGIONS.items():
        rect = region.rect
        assert rect is not None, code
        assert 124 <= rect.min_lng < rect.max_lng <= 132, code
        assert 33 <= rect.min_lat < rect.max_lat <= 39, code

    busan = REGIONS["BUSAN"].rect
    assert busan is not None
    assert busan.min_lng < 129.0756 < busan.max_lng
    assert busan.min_lat < 35.1796 < busan.max_lat

    # D36: 대구 검색 범위는 2023년 편입한 군위군을 포함한다.
    daegu = REGIONS["DAEGU"].rect
    assert daegu == Rect(128.35, 35.60, 128.90, 36.32)
    assert daegu is not None
    assert daegu.min_lng < 128.5729 < daegu.max_lng
    assert daegu.min_lat < 36.2428 < daegu.max_lat


def test_create_trip(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://vamos.example.com/")
    get_settings.cache_clear()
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


@pytest.mark.parametrize(
    ("field", "length", "expected_status"),
    [
        ("name", 0, 422),
        ("name", 1, 201),
        ("name", 30, 201),
        ("name", 31, 422),
        ("region_name", 0, 422),
        ("region_name", 1, 201),
        ("region_name", 30, 201),
        ("region_name", 31, 422),
        ("nickname", 1, 422),
        ("nickname", 2, 201),
        ("nickname", 12, 201),
        ("nickname", 13, 422),
    ],
)
def test_trip_text_boundaries(
    client: TestClient, auth_headers: dict[str, str], field: str, length: int, expected_status: int
) -> None:
    payload = {"name": "부산 여행", "region_name": "부산", "nickname": "서윤"}
    value = "가" * length
    payload[field] = f" {value} "
    response = client.post("/v1/trips", headers=auth_headers, json=payload)

    assert response.status_code == expected_status
    if expected_status == 422:
        error = response.json()["error"]
        assert (error["code"], error["field"]) == ("INVALID_INPUT", field)
    else:
        trip = response.json()["trip"]
        saved = trip["members"][0] if field == "nickname" else trip
        assert saved[field] == value
        assert trip["region_code"] is None


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"start_date": "2026-12-20", "end_date": "2026-12-19"}, "end_date"),
        ({"start_date": "2026-02-30"}, "start_date"),
        ({"start_date": 0}, "start_date"),
        ({"region_code": "UNKNOWN"}, "region_code"),
        # 목록에서 고른 지역은 그 지역 이름으로 보낸다(api.md 7.5).
        ({"region_code": "BUSAN", "region_name": "서울"}, "region_name"),
        ({"name": "a\x00b"}, "name"),
        # 이름 안의 제어 문자(개행·탭·DEL 등)는 받지 않는다. 앞뒤 공백은 지운 뒤 검사한다.
        ({"name": "부산\n여행"}, "name"),
        ({"name": "부산\x1f여행"}, "name"),
        ({"region_code": None, "region_name": "부\t산"}, "region_name"),
        ({"nickname": "서\x7f윤"}, "nickname"),
        ({"nickname": "서\r윤"}, "nickname"),
    ],
)
def test_invalid_trip_does_not_write(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    db_session: Session,
    overrides: dict[str, str | int],
    field: str,
) -> None:
    response = client.post("/v1/trips", headers=auth_headers, json=trip_payload | overrides)

    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["field"]) == ("INVALID_INPUT", field)
    assert db_session.scalar(select(Trip.id)) is None


def test_create_trip_answers_without_rereading_after_commit(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    executed_sql: list[str],
) -> None:
    """응답에 쓸 값은 커밋 전에 꺼내, 커밋으로 만료된 여행방·멤버를 다시 읽지 않는다."""
    response = client.post("/v1/trips", headers=auth_headers, json=trip_payload)

    assert response.status_code == 201
    assert executed_sql[-1] == "COMMIT"


def test_trip_invite_uses_shared_invite_policy(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """여행방을 만들 때의 첫 초대도 재발급과 같은 유효 기간(invite_service.INVITE_TTL)을 쓴다."""
    monkeypatch.setattr(invite_service, "INVITE_TTL", timedelta(days=7))

    response = client.post("/v1/trips", headers=auth_headers, json=trip_payload)

    assert response.status_code == 201
    created_at = datetime.fromisoformat(response.json()["trip"]["created_at"])
    expires_at = datetime.fromisoformat(response.json()["invite"]["expires_at"])
    assert expires_at - created_at == timedelta(days=7)


def test_trip_apis_read_through_services() -> None:
    """NFR-009: API 계층은 저장소나 다른 API 모듈의 비공개 함수를 직접 쓰지 않는다."""
    for module in (trips_api, invites_api):
        names = vars(module)
        assert "trip_repo" not in names, module.__name__
        assert "_trip_detail" not in names, module.__name__


@pytest.mark.parametrize(
    "start_date",
    [None, "2026-12-19", "2026-12-20"],
)
def test_trip_optional_and_equal_dates(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    start_date: str | None,
) -> None:
    end_date = "2026-12-20"
    response = client.post(
        "/v1/trips",
        headers=auth_headers,
        json=trip_payload | {"region_code": None, "start_date": start_date, "end_date": end_date},
    )

    assert response.status_code == 201
    trip = response.json()["trip"]
    assert trip["region_code"] is None
    assert trip["start_date"] == start_date
    assert trip["end_date"] == end_date


@pytest.mark.parametrize("field", ["start_date", "end_date"])
def test_trip_date_strips_whitespace(
    client: TestClient, auth_headers: dict[str, str], trip_payload: dict[str, str], field: str
) -> None:
    response = client.post(
        "/v1/trips", headers=auth_headers, json=trip_payload | {field: " 2026-12-20 "}
    )

    assert response.status_code == 201
    trip = response.json()["trip"]
    assert trip[field] == "2026-12-20"


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


@pytest.fixture
def trip_with_activity(
    client: TestClient, db_session: Session, trip_id: str
) -> tuple[Trip, dict[str, str]]:
    member_headers, member_id = _register_device(client)
    trip = db_session.get(Trip, UUID(trip_id))
    assert trip is not None
    db_session.add(
        TripMember(trip_id=trip.id, user_id=member_id, nickname="일행", role=Role.MEMBER)
    )
    places = [
        Place(
            provider=Provider.KAKAO,
            provider_place_id=str(index),
            name=f"장소 {index}",
            lat=35.17,
            lng=129.07,
        )
        for index in range(2)
    ]
    db_session.add_all(places)
    db_session.flush()
    active = Candidate(
        trip_id=trip.id, place_id=places[0].id, added_by=trip.host_user_id, categories=["FOOD"]
    )
    confirmed = Candidate(
        trip_id=trip.id,
        place_id=places[1].id,
        added_by=trip.host_user_id,
        categories=["SIGHT"],
        status=CandidateStatus.CONFIRMED,
        confirmed_by=trip.host_user_id,
        confirmed_at=trip.created_at,
    )
    db_session.add_all([active, confirmed])
    db_session.flush()
    db_session.add_all(
        SharedItem(
            trip_id=trip.id,
            shared_by=member_id,
            source_type=SourceType.OTHER,
            status=share_status,
            candidate_id=confirmed.id if share_status == ShareStatus.CONFIRMED else None,
        )
        for share_status in ShareStatus
    )
    db_session.commit()
    return trip, member_headers


def test_list_trips(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_payload: dict[str, str],
    trip_with_activity: tuple[Trip, dict[str, str]],
) -> None:
    trip, member_headers = trip_with_activity
    assert client.get("/v1/trips", headers=member_headers).json()["trips"][0]["my_role"] == "MEMBER"

    other_headers, _ = _register_device(client)
    assert client.get("/v1/trips", headers=other_headers).json() == {"trips": []}
    hidden = client.post("/v1/trips", headers=other_headers, json=trip_payload)
    assert hidden.status_code == 201
    newer = client.post(
        "/v1/trips", headers=auth_headers, json=trip_payload | {"name": "다음 여행"}
    )
    assert newer.status_code == 201
    response = client.get("/v1/trips", headers=auth_headers)

    assert response.status_code == 200
    assert [item["trip_id"] for item in response.json()["trips"]] == [
        newer.json()["trip"]["trip_id"],
        str(trip.id),
    ]
    first, second = response.json()["trips"]
    assert (first["member_count"], first["candidate_count"], first["unresolved_count"]) == (1, 0, 0)
    assert second == {
        "trip_id": str(trip.id),
        "name": trip.name,
        "region_name": trip.region_name,
        "start_date": None,
        "end_date": None,
        "my_role": "HOST",
        "member_count": 2,
        "candidate_count": 2,
        "unresolved_count": 3,
        "created_at": datetime.isoformat(trip.created_at).replace("+00:00", "Z"),
    }


def test_get_trip(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_with_activity: tuple[Trip, dict[str, str]],
) -> None:
    trip, member_headers = trip_with_activity
    path = f"/v1/trips/{trip.id}"
    response = client.get(path, headers=member_headers)

    assert response.status_code == 200
    detail = response.json()
    members = detail.pop("members")
    assert detail == {
        "trip_id": str(trip.id),
        "name": trip.name,
        "region_code": "BUSAN",
        "region_name": "부산",
        "start_date": None,
        "end_date": None,
        "my_role": "MEMBER",
        "candidate_count": 2,
        "confirmed_count": 1,
        "unresolved_count": 3,
        "created_at": trip.created_at.isoformat().replace("+00:00", "Z"),
    }
    assert [(member["nickname"], member["role"]) for member in members] == [
        ("서윤", "HOST"),
        ("일행", "MEMBER"),
    ]
    assert members[0]["user_id"] == str(trip.host_user_id)
    assert datetime.fromisoformat(members[0]["joined_at"]) == trip.created_at
    host_response = client.get(path, headers=auth_headers)
    assert host_response.status_code == 200
    assert host_response.json() == detail | {"my_role": "HOST", "members": members}


def test_get_trip_requires_membership(client: TestClient, trip_id: str) -> None:
    outsider_headers, _ = _register_device(client)
    response = client.get(f"/v1/trips/{trip_id}", headers=outsider_headers)

    assert response.status_code == 403
    assert response.json() == {
        "error": {"code": "NOT_A_MEMBER", "message": "여행방 멤버만 볼 수 있어요.", "field": None}
    }


def test_get_missing_trip(client: TestClient, auth_headers: dict[str, str]) -> None:
    path = f"/v1/trips/{uuid4()}"
    response = client.get(path, headers=auth_headers)

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "NOT_FOUND", "message": "찾을 수 없어요.", "field": None}
    }
    assert client.get(path).status_code == 401
