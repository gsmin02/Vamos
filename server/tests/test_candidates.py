"""후보 목록·상세·수정(S-08) 테스트. 후보와 의사 표시는 DB에 직접 넣는다."""

from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.orm import Session

from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Choice,
    HardReason,
    Place,
    Provider,
    Role,
    SharedItem,
    ShareStatus,
    SourceType,
    Trip,
    TripMember,
    User,
    Vote,
)

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _keep_loaded_rows(db_session: Session) -> None:
    """커밋한 행을 다시 읽지 않는다. 테스트 세션의 읽기 트랜잭션이 앱의 쓰기를 막지 않게 한다."""
    db_session.expire_on_commit = False


@pytest.fixture
def host_id(db_session: Session, trip_id: str) -> UUID:
    trip = db_session.get(Trip, UUID(trip_id))
    assert trip is not None
    host = trip.host_user_id
    db_session.rollback()  # 읽기 트랜잭션을 끝내 앱의 쓰기를 막지 않는다.
    return host


def _register_device(client: TestClient) -> tuple[dict[str, str], UUID]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    device = response.json()
    return {"Authorization": f"Bearer {device['device_token']}"}, UUID(device["user_id"])


def _add_member(
    client: TestClient, db_session: Session, trip_id: str, nickname: str
) -> tuple[dict[str, str], UUID]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname=nickname, role=Role.MEMBER)
    )
    db_session.commit()
    return headers, user_id


def _outsider(db_session: Session) -> UUID:
    """여행방 멤버가 아닌 사용자(예: 의사를 남긴 뒤 빠진 멤버)."""
    user = User(device_token_hash=uuid4().hex)
    db_session.add(user)
    db_session.commit()
    return user.id


def _add_candidate(
    db_session: Session,
    trip_id: str,
    added_by: UUID,
    *,
    name: str,
    categories: Sequence[str] = ("FOOD",),
    reason: str | None = None,
    created_at: datetime = T0,
    status: CandidateStatus = CandidateStatus.ACTIVE,
    candidate_id: UUID | None = None,
) -> Candidate:
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=f"place-{uuid4().hex[:8]}",
        name=name,
        address=f"부산 {name} 지번",
        road_address=f"부산 {name} 도로명",
        lat=35.158,
        lng=129.16,
        category_group_code="CE7",
        place_url="https://place.map.kakao.com/1",
    )
    db_session.add(place)
    db_session.flush()
    candidate = Candidate(
        id=candidate_id or uuid4(),
        trip_id=UUID(trip_id),
        place_id=place.id,
        added_by=added_by,
        categories=list(categories),
        reason=reason,
        status=status,
        confirmed_by=added_by if status == CandidateStatus.CONFIRMED else None,
        confirmed_at=T0 + timedelta(days=1) if status == CandidateStatus.CONFIRMED else None,
        created_at=created_at,
    )
    db_session.add(candidate)
    db_session.commit()
    return candidate


def _vote(
    db_session: Session,
    candidate: Candidate,
    user_id: UUID,
    choice: Choice,
    hard_reason: HardReason | None = None,
    memo: str | None = None,
) -> None:
    db_session.add(
        Vote(
            candidate_id=candidate.id,
            user_id=user_id,
            choice=choice,
            hard_reason=hard_reason,
            memo=memo,
            updated_at=T0,
        )
    )
    db_session.commit()


def _add_source(
    db_session: Session,
    candidate: Candidate,
    shared_by: UUID,
    *,
    created_at: datetime = T0,
    status: ShareStatus = ShareStatus.CONFIRMED,
    share_id: UUID | None = None,
    url: str | None = None,
) -> SharedItem:
    share = SharedItem(
        id=share_id or uuid4(),
        trip_id=candidate.trip_id,
        shared_by=shared_by,
        client_request_id=uuid4(),
        source_url=url,
        normalized_url=url,
        source_type=SourceType.INSTAGRAM if url else SourceType.OTHER,
        shared_text=None if url else "장소명",
        meta_title="제목" if url else None,
        status=status,
        candidate_id=candidate.id if status == ShareStatus.CONFIRMED else None,
        created_at=created_at,
    )
    db_session.add(share)
    db_session.commit()
    return share


def _list(
    client: TestClient, trip_id: str, headers: dict[str, str], **params: str
) -> httpx2.Response:
    return client.get(f"/v1/trips/{trip_id}/candidates", params=params, headers=headers)


def _names(response: httpx2.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [candidate["place"]["name"] for candidate in response.json()["candidates"]]


def _error(response: httpx2.Response) -> tuple[int, str, str | None]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


@pytest.fixture
def statements(db_engine: Engine) -> Iterator[list[str]]:
    """앱이 실행한 SQL 문."""
    executed: list[str] = []

    def record(*args: Any) -> None:
        executed.append(args[2])

    event.listen(db_engine, "before_cursor_execute", record)
    yield executed
    event.remove(db_engine, "before_cursor_execute", record)


# --- 후보 목록 ---


def test_list_returns_empty_candidates(
    client: TestClient, auth_headers: dict[str, str], trip_id: str
) -> None:
    response = _list(client, trip_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {"candidates": []}


def test_list_returns_candidate_summary(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    _, friend = _add_member(client, db_session, trip_id, "민준")
    _add_member(client, db_session, trip_id, "지우")
    candidate = _add_candidate(
        db_session, trip_id, friend, name="바모스커피", categories=["CAFE", "SHOP"], reason="루프탑"
    )
    _add_source(db_session, candidate, friend)
    _add_source(db_session, candidate, host_id)
    _add_source(db_session, candidate, host_id, status=ShareStatus.DISCARDED)
    _vote(db_session, candidate, host_id, Choice.HARD, HardReason.DIET, "회는 못 먹어요")
    _vote(db_session, candidate, friend, Choice.WANT)

    response = _list(client, trip_id, auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "candidates": [
            {
                "candidate_id": str(candidate.id),
                "trip_id": trip_id,
                "status": "ACTIVE",
                "place": {
                    "provider": "KAKAO",
                    "provider_place_id": candidate_place_id(db_session, candidate),
                    "name": "바모스커피",
                    "address": "부산 바모스커피 지번",
                    "road_address": "부산 바모스커피 도로명",
                    "lat": 35.158,
                    "lng": 129.16,
                    "category_group_code": "CE7",
                    "place_url": "https://place.map.kakao.com/1",
                },
                "categories": ["CAFE", "SHOP"],
                "reason": "루프탑",
                "added_by": {"user_id": str(friend), "nickname": "민준"},
                "source_count": 2,
                "votes": {"want": 1, "neutral": 0, "hard": 1, "voted": 2, "not_voted": 1},
                "my_vote": {
                    "choice": "HARD",
                    "hard_reason": "DIET",
                    "memo": "회는 못 먹어요",
                    "updated_at": "2026-12-01T10:00:00Z",
                },
                "confirmed_at": None,
                "created_at": "2026-12-01T10:00:00Z",
            }
        ]
    }


def candidate_place_id(db_session: Session, candidate: Candidate) -> str:
    place = db_session.get(Place, candidate.place_id)
    assert place is not None
    return place.provider_place_id


def test_list_shows_only_my_vote(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """다른 멤버의 개별 의사는 내려주지 않는다(D16)."""
    friend_headers, friend = _add_member(client, db_session, trip_id, "민준")
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")
    _vote(db_session, candidate, friend, Choice.WANT)

    host_view = _list(client, trip_id, auth_headers).json()["candidates"][0]
    friend_view = _list(client, trip_id, friend_headers).json()["candidates"][0]

    assert host_view["my_vote"] is None
    assert friend_view["my_vote"]["choice"] == "WANT"
    assert str(friend) not in _list(client, trip_id, auth_headers).text


def test_list_counts_only_current_members(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """멤버가 아닌 사용자의 의사는 세지 않고, 미투표 인원은 멤버 수에서 뺀 값이다."""
    _, friend = _add_member(client, db_session, trip_id, "민준")
    _add_member(client, db_session, trip_id, "지우")
    _add_member(client, db_session, trip_id, "하린")
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")
    _vote(db_session, candidate, friend, Choice.NEUTRAL)
    _vote(db_session, candidate, _outsider(db_session), Choice.WANT)

    votes = _list(client, trip_id, auth_headers).json()["candidates"][0]["votes"]

    assert votes == {"want": 0, "neutral": 1, "hard": 0, "voted": 1, "not_voted": 3}


def test_list_includes_confirmed_candidates_and_excludes_other_trips(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    trip_payload: dict[str, str],
    host_id: UUID,
) -> None:
    other_trip = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    _add_candidate(db_session, other_trip.json()["trip"]["trip_id"], host_id, name="다른 방")
    _add_candidate(db_session, trip_id, host_id, name="확정", status=CandidateStatus.CONFIRMED)
    _add_candidate(db_session, trip_id, host_id, name="미확정", created_at=T0 + timedelta(1))

    response = _list(client, trip_id, auth_headers)

    assert _names(response) == ["확정", "미확정"]
    confirmed = response.json()["candidates"][0]
    assert confirmed["status"] == "CONFIRMED"
    assert confirmed["confirmed_at"] == "2026-12-02T10:00:00Z"


@pytest.fixture
def ranked(client: TestClient, db_session: Session, trip_id: str, host_id: UUID) -> None:
    """투표순과 등록순이 다른 후보들.

    등록순: A(T0) = B(T0, id 작음/큼) → C → D → E. 투표순은 want, neutral, 등록순, id 순이다.
    """
    members = [host_id] + [
        _add_member(client, db_session, trip_id, f"멤버{number}")[1] for number in range(3)
    ]
    low_id = UUID(int=1)
    high_id = UUID(int=2)
    rows = [
        # (이름, 범주, 등록 시각, id, 의사들)
        ("A", ["FOOD"], T0, high_id, [Choice.WANT]),
        ("B", ["CAFE", "FOOD"], T0, low_id, [Choice.WANT]),
        ("C", ["CAFE"], T0 + timedelta(hours=1), None, [Choice.WANT, Choice.WANT]),
        ("D", ["FOOD", "SHOP"], T0 + timedelta(hours=2), None, [Choice.WANT, Choice.NEUTRAL]),
        ("E", ["SHOP", "CAFE"], T0 + timedelta(hours=3), None, [Choice.HARD, Choice.NEUTRAL]),
    ]
    for name, categories, created_at, candidate_id, choices in rows:
        candidate = _add_candidate(
            db_session,
            trip_id,
            host_id,
            name=name,
            categories=categories,
            created_at=created_at,
            candidate_id=candidate_id,
        )
        for member, choice in zip(members, choices, strict=False):
            reason = HardReason.BUDGET if choice == Choice.HARD else None
            _vote(db_session, candidate, member, choice, reason)


@pytest.mark.usefixtures("ranked")
@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["C", "D", "B", "A", "E"]),
        ({"sort": "votes"}, ["C", "D", "B", "A", "E"]),
        ({"sort": "created"}, ["B", "A", "C", "D", "E"]),
        ({"category": "FOOD"}, ["D", "B", "A"]),
        ({"category": "FOOD", "sort": "votes"}, ["D", "B", "A"]),
        ({"category": "FOOD", "sort": "created"}, ["B", "A", "D"]),
        ({"category": "CAFE", "sort": "votes"}, ["C", "B", "E"]),
        ({"category": "CAFE", "sort": "created"}, ["B", "C", "E"]),
        ({"category": "SHOP"}, ["D", "E"]),
        ({"category": " SHOP ", "sort": " created "}, ["D", "E"]),
        ({"category": "STAY"}, []),
    ],
)
def test_list_filters_by_category_and_sorts(
    client: TestClient,
    auth_headers: dict[str, str],
    trip_id: str,
    params: dict[str, str],
    expected: list[str],
) -> None:
    """범주 중 하나라도 같으면 포함하고(D17), 정렬은 api.md 9장을 따른다."""
    assert _names(_list(client, trip_id, auth_headers, **params)) == expected


def test_list_sorts_votes_by_neutral_after_want(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    _, friend = _add_member(client, db_session, trip_id, "민준")
    first = _add_candidate(db_session, trip_id, host_id, name="먼저")
    later = _add_candidate(db_session, trip_id, host_id, name="나중", created_at=T0 + timedelta(1))
    _vote(db_session, first, host_id, Choice.WANT)
    _vote(db_session, later, host_id, Choice.WANT)
    _vote(db_session, later, friend, Choice.NEUTRAL)

    assert _names(_list(client, trip_id, auth_headers)) == ["나중", "먼저"]


def test_list_queries_do_not_grow_with_candidates(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    statements: list[str],
) -> None:
    """후보 수와 관계없이 같은 수의 쿼리로 요약을 만든다(N+1 없음)."""
    first = _add_candidate(db_session, trip_id, host_id, name="첫째")
    _add_source(db_session, first, host_id)
    _vote(db_session, first, host_id, Choice.WANT)
    statements.clear()
    _names(_list(client, trip_id, auth_headers))
    one = len(statements)

    for number in range(4):
        candidate = _add_candidate(db_session, trip_id, host_id, name=f"후보{number}")
        _add_source(db_session, candidate, host_id)
        _vote(db_session, candidate, host_id, Choice.NEUTRAL)
    statements.clear()
    assert len(_names(_list(client, trip_id, auth_headers))) == 5

    assert len(statements) == one


@pytest.mark.parametrize("category", ["food", "SIGHTS", "", "SPOT"])
def test_list_rejects_unknown_category(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, category: str
) -> None:
    response = _list(client, trip_id, auth_headers, category=category)

    assert _error(response) == (422, "INVALID_CATEGORY", "category")


@pytest.mark.parametrize("sort", ["VOTES", "name", ""])
def test_list_rejects_unknown_sort(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, sort: str
) -> None:
    response = _list(client, trip_id, auth_headers, sort=sort)

    assert _error(response) == (422, "INVALID_INPUT", "sort")


def test_list_error_precedence(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], trip_id: str
) -> None:
    """401 → 422(쿼리) → 404(여행방 없음) → 403(비멤버) 순이다."""
    missing = str(uuid4())
    stranger, _ = _register_device(client)

    no_token = client.get(f"/v1/trips/{missing}/candidates", params={"category": "x"})
    assert _error(no_token) == (401, "UNAUTHORIZED", None)
    assert _error(_list(client, missing, auth_headers, category="x"))[1] == "INVALID_CATEGORY"
    assert _error(_list(client, trip_id, stranger, sort="x"))[1] == "INVALID_INPUT"
    assert _error(_list(client, missing, auth_headers)) == (404, "NOT_FOUND", None)
    assert _error(_list(client, trip_id, stranger)) == (403, "NOT_A_MEMBER", None)


# --- 후보 상세 ---


def _detail(client: TestClient, candidate_id: object, headers: dict[str, str]) -> httpx2.Response:
    return client.get(f"/v1/candidates/{candidate_id}", headers=headers)


def test_detail_returns_summary_with_sources_and_hard_votes(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    friends = [_add_member(client, db_session, trip_id, f"멤버{number}")[1] for number in range(6)]
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스횟집", reason="회")
    later = _add_source(
        db_session, candidate, friends[0], created_at=T0 + timedelta(hours=1), url="https://a.kr/1"
    )
    tie_high = _add_source(db_session, candidate, host_id, share_id=UUID(int=2))
    tie_low = _add_source(
        db_session, candidate, friends[1], share_id=UUID(int=1), url="https://b.kr"
    )
    _add_source(db_session, candidate, host_id, status=ShareStatus.DISCARDED)
    _vote(db_session, candidate, host_id, Choice.WANT)
    _vote(db_session, candidate, friends[0], Choice.HARD, HardReason.SCHEDULE, "  ")
    _vote(db_session, candidate, friends[1], Choice.HARD, HardReason.DIET, "회는 못 먹어요")
    _vote(db_session, candidate, friends[2], Choice.HARD, HardReason.SCHEDULE, "주말만 돼요")
    _vote(db_session, candidate, friends[3], Choice.HARD, HardReason.BUDGET)
    _vote(db_session, candidate, friends[4], Choice.HARD, HardReason.DIET, "날것은 어려워요")
    _vote(db_session, candidate, _outsider(db_session), Choice.HARD, HardReason.OTHER, "남의 메모")

    response = _detail(client, candidate.id, auth_headers)

    assert response.status_code == 200
    detail = response.json()
    assert detail["candidate_id"] == str(candidate.id)
    assert detail["reason"] == "회"
    assert detail["source_count"] == 3
    assert detail["votes"] == {"want": 1, "neutral": 0, "hard": 5, "voted": 6, "not_voted": 1}
    assert detail["my_vote"]["choice"] == "WANT"
    assert [source["share_id"] for source in detail["sources"]] == [
        str(tie_low.id),
        str(tie_high.id),
        str(later.id),
    ]
    assert detail["sources"][2] == {
        "share_id": str(later.id),
        "source_type": "INSTAGRAM",
        "source_url": "https://a.kr/1",
        "meta_title": "제목",
        "shared_by": {"user_id": str(friends[0]), "nickname": "멤버0"},
        "created_at": "2026-12-01T11:00:00Z",
    }
    # 인원이 많은 순, 같으면 HardReason 정의 순(BUDGET, DIET, DISTANCE, SCHEDULE, …)이다.
    assert detail["hard_reasons"] == [
        {"reason": "DIET", "count": 2},
        {"reason": "SCHEDULE", "count": 2},
        {"reason": "BUDGET", "count": 1},
    ]
    # 빈 메모와 멤버가 아닌 사용자의 메모는 빠지고, 작성자는 싣지 않는다(D16).
    assert detail["hard_memos"] == [
        {"reason": "DIET", "memo": "날것은 어려워요"},
        {"reason": "DIET", "memo": "회는 못 먹어요"},
        {"reason": "SCHEDULE", "memo": "주말만 돼요"},
    ]
    for voter in friends[2:5]:
        assert str(voter) not in response.text
    assert "멤버2" not in response.text


def test_detail_has_summary_fields(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")

    summary = _list(client, trip_id, auth_headers).json()["candidates"][0]
    detail = _detail(client, candidate.id, auth_headers).json()

    assert detail == {**summary, "sources": [], "hard_reasons": [], "hard_memos": []}


def test_detail_error_precedence(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """401 → 404(후보 없음) → 403(비멤버) 순이다."""
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")
    stranger, _ = _register_device(client)

    assert _error(client.get(f"/v1/candidates/{uuid4()}")) == (401, "UNAUTHORIZED", None)
    assert _error(_detail(client, uuid4(), stranger)) == (404, "NOT_FOUND", None)
    assert _error(_detail(client, candidate.id, stranger)) == (403, "NOT_A_MEMBER", None)


# --- 범주·추천 이유 수정 ---


def _patch(
    client: TestClient, candidate_id: object, headers: dict[str, str], body: object
) -> httpx2.Response:
    return client.patch(f"/v1/candidates/{candidate_id}", json=body, headers=headers)


@pytest.fixture
def candidate(db_session: Session, trip_id: str, host_id: UUID) -> Candidate:
    return _add_candidate(
        db_session, trip_id, host_id, name="바모스커피", categories=["CAFE"], reason="루프탑"
    )


def _stored(db_session: Session, candidate: Candidate) -> tuple[list[str], str | None]:
    db_session.expire_all()
    row = db_session.get(Candidate, candidate.id)
    assert row is not None
    categories, reason = row.categories, row.reason
    db_session.rollback()
    return categories, reason


def test_patch_categories_keeps_reason(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    candidate: Candidate,
) -> None:
    response = _patch(client, candidate.id, auth_headers, {"categories": ["SHOP", "CAFE"]})

    assert response.status_code == 200
    assert response.json() == _list(client, trip_id, auth_headers).json()["candidates"][0]
    assert response.json()["categories"] == ["SHOP", "CAFE"]
    assert response.json()["reason"] == "루프탑"
    assert _stored(db_session, candidate) == (["SHOP", "CAFE"], "루프탑")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"reason": "바다 보이는 루프탑"}, (["CAFE"], "바다 보이는 루프탑")),
        ({"reason": "  앞뒤 공백  "}, (["CAFE"], "앞뒤 공백")),
        ({"reason": None}, (["CAFE"], None)),
        ({"reason": "   "}, (["CAFE"], None)),
        ({"reason": "가" * 200}, (["CAFE"], "가" * 200)),
        ({"categories": ["FOOD", "ETC", "STAY"], "reason": None}, (["FOOD", "ETC", "STAY"], None)),
        ({"categories": [" ETC "], "ignored": 1}, (["ETC"], "루프탑")),
    ],
)
def test_patch_changes_only_sent_fields(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    candidate: Candidate,
    body: dict[str, Any],
    expected: tuple[list[str], str | None],
) -> None:
    response = _patch(client, candidate.id, auth_headers, body)

    assert response.status_code == 200, response.text
    assert (response.json()["categories"], response.json()["reason"]) == expected
    assert _stored(db_session, candidate) == expected


def test_patch_by_member_updates_confirmed_candidate(
    client: TestClient, db_session: Session, trip_id: str, host_id: UUID
) -> None:
    friend_headers, _ = _add_member(client, db_session, trip_id, "민준")
    confirmed = _add_candidate(
        db_session, trip_id, host_id, name="확정", status=CandidateStatus.CONFIRMED
    )

    response = _patch(client, confirmed.id, friend_headers, {"categories": ["SIGHT"]})

    assert response.status_code == 200
    assert response.json()["status"] == "CONFIRMED"
    assert response.json()["categories"] == ["SIGHT"]


def test_patched_categories_apply_to_list_filter(
    client: TestClient, auth_headers: dict[str, str], trip_id: str, candidate: Candidate
) -> None:
    assert _names(_list(client, trip_id, auth_headers, category="CAFE")) == ["바모스커피"]

    _patch(client, candidate.id, auth_headers, {"categories": ["CULTURE", "FOOD"]})

    assert _names(_list(client, trip_id, auth_headers, category="CAFE")) == []
    assert _names(_list(client, trip_id, auth_headers, category="FOOD")) == ["바모스커피"]
    assert _names(_list(client, trip_id, auth_headers, category="CULTURE")) == ["바모스커피"]


@pytest.mark.parametrize(
    "categories",
    [
        [],  # TC-08: 0개
        ["FOOD", "CAFE", "SHOP", "ETC"],  # TC-08: 4개
        ["FOOD", "FOOD"],
        ["FOOD", " FOOD "],
        ["SPOT"],
        ["food"],
        [""],
        [1],
        [None],
        None,
    ],
)
def test_patch_rejects_invalid_categories(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    candidate: Candidate,
    categories: object,
) -> None:
    response = _patch(client, candidate.id, auth_headers, {"categories": categories})

    assert _error(response) == (422, "INVALID_CATEGORY", "categories")
    assert _stored(db_session, candidate) == (["CAFE"], "루프탑")


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, None),
        ({"ignored": "CAFE"}, None),
        ({"categories": "CAFE"}, "categories"),
        ({"categories": {"0": "CAFE"}}, "categories"),
        ({"reason": "가" * 201}, "reason"),  # TC-09
        ({"reason": "a\x00b"}, "reason"),
        ({"reason": 1}, "reason"),
        ({"categories": ["FOOD"], "reason": "가" * 201}, "reason"),
    ],
)
def test_patch_rejects_invalid_input(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    candidate: Candidate,
    body: dict[str, Any],
    field: str | None,
) -> None:
    response = _patch(client, candidate.id, auth_headers, body)

    assert _error(response) == (422, "INVALID_INPUT", field)
    assert _stored(db_session, candidate) == (["CAFE"], "루프탑")


def test_patch_rejects_non_object_body(
    client: TestClient, auth_headers: dict[str, str], candidate: Candidate
) -> None:
    response = _patch(client, candidate.id, auth_headers, ["CAFE"])

    assert _error(response)[:2] == (422, "INVALID_INPUT")


def test_patch_error_precedence(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], candidate: Candidate
) -> None:
    """401 → 422(본문) → 404(후보 없음) → 403(비멤버) 순이다."""
    missing = uuid4()
    stranger, _ = _register_device(client)
    valid = {"reason": "좋아요"}

    no_token = client.patch(f"/v1/candidates/{missing}", json={})
    assert _error(no_token) == (401, "UNAUTHORIZED", None)
    assert _error(_patch(client, missing, auth_headers, {}))[1] == "INVALID_INPUT"
    assert _error(_patch(client, missing, auth_headers, {"categories": []}))[1] == (
        "INVALID_CATEGORY"
    )
    assert _error(_patch(client, candidate.id, stranger, {"categories": None}))[1] == (
        "INVALID_CATEGORY"
    )
    assert _error(_patch(client, candidate.id, stranger, {"reason": "가" * 201}))[1] == (
        "INVALID_INPUT"
    )
    assert _error(_patch(client, missing, stranger, valid)) == (404, "NOT_FOUND", None)
    assert _error(_patch(client, candidate.id, stranger, valid)) == (403, "NOT_A_MEMBER", None)
    assert _stored(db_session, candidate) == (["CAFE"], "루프탑")
