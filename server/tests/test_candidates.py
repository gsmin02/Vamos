"""후보 목록·상세·수정(S-08) 테스트. 후보와 의사 표시는 DB에 직접 넣는다."""

import sqlite3
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event, Lock
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, delete, event, insert, update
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
    linked: bool = True,
) -> SharedItem:
    """후보에 연결한 공유 항목. 상태와 관계없이 연결해 출처 조회의 상태 필터를 검증한다.

    linked=False는 아직 후보가 없는 공유 항목(RECEIVED 등)이다.
    """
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
        candidate_id=candidate.id if linked else None,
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


def test_list_sorts_votes_regardless_of_hard_count(
    client: TestClient,
    db_session: Session,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    """가고 싶어요와 상관없어요가 같으면 어려워요 수와 관계없이 먼저 등록한 순이다(api.md 9장)."""
    _, first = _add_member(client, db_session, trip_id, "민준")
    _, second = _add_member(client, db_session, trip_id, "지우")
    early = _add_candidate(db_session, trip_id, host_id, name="먼저, 어려워요 2", created_at=T0)
    later = _add_candidate(
        db_session, trip_id, host_id, name="나중, 어려워요 0", created_at=T0 + timedelta(1)
    )
    _add_candidate(db_session, trip_id, host_id, name="의사 없음", created_at=T0 + timedelta(2))
    hard_only = _add_candidate(
        db_session, trip_id, host_id, name="어려워요만", created_at=T0 + timedelta(3)
    )
    _vote(db_session, early, host_id, Choice.WANT)
    _vote(db_session, early, first, Choice.HARD, HardReason.DIET)
    _vote(db_session, early, second, Choice.HARD, HardReason.BUDGET)
    _vote(db_session, later, host_id, Choice.WANT)
    _vote(db_session, hard_only, first, Choice.HARD, HardReason.DIET)

    expected = ["먼저, 어려워요 2", "나중, 어려워요 0", "의사 없음", "어려워요만"]
    assert _names(_list(client, trip_id, auth_headers)) == expected
    assert _names(_list(client, trip_id, auth_headers, sort="votes")) == expected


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


# candidate_repo.list_members_with_votes가 멤버와 의사를 함께 읽는 SQL을 알아보는 문구
_MEMBERS_WITH_VOTES_SQL = "from trip_members left outer join votes"


def _allow_sqlite_writer_during_read(engine: Engine) -> None:
    if engine.dialect.name == "sqlite":
        assert engine.url.database is not None
        with sqlite3.connect(engine.url.database, autocommit=True) as connection:
            assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        connection.close()


@pytest.mark.parametrize("changed", ["sources", "votes"])
def test_detail_keeps_each_read_consistent_during_a_concurrent_write(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    candidate: Candidate,
    host_id: UUID,
    changed: str,
) -> None:
    _allow_sqlite_writer_during_read(db_engine)
    candidate_id = candidate.id
    pending = _add_source(db_session, candidate, host_id, status=ShareStatus.RECEIVED, linked=False)
    pending_id = pending.id
    _add_source(db_session, candidate, host_id)
    _, voter_id = _add_member(client, db_session, str(candidate.trip_id), "동료")
    _vote(db_session, candidate, voter_id, Choice.HARD, HardReason.DIET, "알레르기")
    reads = {"sources": 0, "votes": 0}

    def change_after_read(*args: Any) -> None:
        sql = args[2].lower()
        if not sql.startswith("select"):
            return
        read = {"sources": "from shared_items" in sql, "votes": _MEMBERS_WITH_VOTES_SQL in sql}
        for name, matched in read.items():
            if matched:
                reads[name] += 1
        if changed == "sources" and read["sources"] and reads[changed] == 1:
            with db_engine.begin() as writer:
                writer.execute(
                    update(SharedItem)
                    .where(SharedItem.id == pending_id)
                    .values(status=ShareStatus.CONFIRMED, candidate_id=candidate_id)
                )
        if changed == "votes" and read["votes"] and reads[changed] == 1:
            with db_engine.begin() as writer:
                writer.execute(
                    update(Vote)
                    .where(Vote.candidate_id == candidate_id, Vote.user_id == voter_id)
                    .values(choice=Choice.WANT, hard_reason=None, memo=None)
                )

    event.listen(db_engine, "after_cursor_execute", change_after_read)
    try:
        response = _detail(client, candidate_id, auth_headers)
    finally:
        event.remove(db_engine, "after_cursor_execute", change_after_read)

    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["source_count"] == len(detail["sources"]) == 1
    assert detail["votes"]["hard"] == 1
    assert detail["my_vote"] is None
    assert detail["hard_reasons"] == [{"reason": "DIET", "count": 1}]
    assert detail["hard_memos"] == [{"reason": "DIET", "memo": "알레르기"}]
    assert reads == {"sources": 1, "votes": 1}


def _votes_of(
    client: TestClient, endpoint: str, candidate: Candidate, headers: dict[str, str]
) -> dict[str, Any]:
    """후보 목록(endpoint="list") 또는 상세("detail")에 실린 후보 하나의 의사 집계."""
    if endpoint == "list":
        response = _list(client, str(candidate.trip_id), headers)
        assert response.status_code == 200, response.text
        [summary] = response.json()["candidates"]
    else:
        response = _detail(client, candidate.id, headers)
        assert response.status_code == 200, response.text
        summary = response.json()
    votes: dict[str, Any] = summary["votes"]
    return votes


def _sweep_select_boundaries(
    client: TestClient,
    db_engine: Engine,
    endpoint: str,
    candidate: Candidate,
    headers: dict[str, str],
    change: Callable[[Connection], None],
    undo: Callable[[], None],
) -> list[dict[str, Any]]:
    """첫 SELECT부터 마지막 SELECT까지 차례로 그 뒤에 다른 연결이 change를 커밋한다.

    요청마다 의사 집계를 모아 돌려준다. 마지막 항목은 change가 끼어들지 못한 요청의 집계다.
    """

    def votes_with_change_after(position: int) -> tuple[dict[str, Any], bool]:
        """position번째 SELECT 뒤에 change를 커밋한 요청의 의사 집계와 커밋했는지를 돌려준다."""
        reads = 0
        member_vote_reads = 0
        changed = False

        def change_after(*args: Any) -> None:
            nonlocal reads, member_vote_reads, changed
            sql = args[2].lower()
            if not sql.startswith("select"):
                return
            reads += 1
            if _MEMBERS_WITH_VOTES_SQL in sql:
                member_vote_reads += 1
            if reads == position:
                with db_engine.begin() as writer:
                    change(writer)
                changed = True

        event.listen(db_engine, "after_cursor_execute", change_after)
        try:
            votes = _votes_of(client, endpoint, candidate, headers)
        finally:
            event.remove(db_engine, "after_cursor_execute", change_after)
        # 집계와 별개로 한 SQL 문으로 읽는 구조를 확인한다. SQLite는 요청의 읽기 스냅샷이 고정돼
        # 멤버와 의사를 따로 읽어도 집계가 어긋나지 않는다. 집계 단언은 PostgreSQL에서만 잡는다.
        assert member_vote_reads == 1, position
        return votes, changed

    seen: list[dict[str, Any]] = []
    position = 0  # 몇 번째 SELECT 뒤에 change를 커밋하는지
    while True:
        position += 1
        votes, changed = votes_with_change_after(position)
        seen.append(votes)
        if not changed:
            break
        undo()
    assert position > 3  # 인증, 권한 확인, 후보와 집계 조회 뒤를 모두 지났다.
    return seen


@pytest.mark.parametrize("endpoint", ["list", "detail"])
def test_list_and_detail_read_members_and_votes_at_one_point_during_a_join(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    candidate: Candidate,
    endpoint: str,
) -> None:
    """어느 조회 뒤에 멤버가 들어와 의사를 남겨도 의사 집계는 들어오기 전이나 뒤 한 시점의 것이다.

    멤버 수는 들어오기 전이고 의사는 들어온 뒤라 voted가 인원보다 많아 not_voted가 0 이하로
    떨어지면 안 된다.
    """
    _allow_sqlite_writer_during_read(db_engine)
    trip_id, candidate_id = candidate.trip_id, candidate.id
    newcomer = uuid4()
    before = {"want": 0, "neutral": 0, "hard": 0, "voted": 0, "not_voted": 1}
    after = {"want": 0, "neutral": 0, "hard": 1, "voted": 1, "not_voted": 1}

    def join(writer: Connection) -> None:
        writer.execute(insert(User).values(id=newcomer, device_token_hash="새 기기"))
        writer.execute(
            insert(TripMember).values(
                trip_id=trip_id,
                user_id=newcomer,
                nickname="새 멤버",
                role=Role.MEMBER,
                joined_at=T0,
            )
        )
        writer.execute(
            insert(Vote).values(
                candidate_id=candidate_id,
                user_id=newcomer,
                choice=Choice.HARD,
                hard_reason=HardReason.BUDGET,
                updated_at=T0,
            )
        )

    def undo_join() -> None:
        with db_engine.begin() as writer:
            writer.execute(delete(Vote).where(Vote.user_id == newcomer))
            writer.execute(delete(TripMember).where(TripMember.user_id == newcomer))
            writer.execute(delete(User).where(User.id == newcomer))

    seen = _sweep_select_boundaries(
        client, db_engine, endpoint, candidate, auth_headers, join, undo_join
    )

    for position, votes in enumerate(seen, start=1):
        assert votes in (before, after), position
    assert before in seen and after in seen  # 집계 조회 앞과 뒤 양쪽에 끼어들었다.


@pytest.mark.parametrize("endpoint", ["list", "detail"])
def test_list_and_detail_read_members_and_votes_at_one_point_during_a_leave(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    candidate: Candidate,
    host_id: UUID,
    endpoint: str,
) -> None:
    """어느 조회 뒤에 멤버가 빠져도 의사 집계는 빠지기 전이나 빠진 뒤 한 시점의 것이다.

    멤버 수만 빠지기 전이고 의사는 빠진 뒤인 voted 1, not_voted 1처럼 없는 미투표 인원이 생기면
    안 된다.
    """
    _allow_sqlite_writer_during_read(db_engine)
    trip_id = candidate.trip_id
    _, friend = _add_member(client, db_session, str(trip_id), "민준")
    _vote(db_session, candidate, host_id, Choice.WANT)
    _vote(db_session, candidate, friend, Choice.HARD, HardReason.DIET)
    before = {"want": 1, "neutral": 0, "hard": 1, "voted": 2, "not_voted": 0}
    after = {"want": 1, "neutral": 0, "hard": 0, "voted": 1, "not_voted": 0}

    def leave(writer: Connection) -> None:
        writer.execute(
            delete(TripMember).where(TripMember.trip_id == trip_id, TripMember.user_id == friend)
        )

    def undo_leave() -> None:
        db_session.add(
            TripMember(trip_id=trip_id, user_id=friend, nickname="민준", role=Role.MEMBER)
        )
        db_session.commit()

    seen = _sweep_select_boundaries(
        client, db_engine, endpoint, candidate, auth_headers, leave, undo_leave
    )

    for position, votes in enumerate(seen, start=1):
        assert votes in (before, after), position
    assert before in seen and after in seen  # 집계 조회 앞과 뒤 양쪽에 끼어들었다.


def test_list_and_detail_keep_candidates_and_sources_after_member_leaves(
    client: TestClient, db_session: Session, auth_headers: dict[str, str], trip_id: str
) -> None:
    _, member_id = _add_member(client, db_session, trip_id, "떠난 사람")
    candidate = _add_candidate(db_session, trip_id, member_id, name="바모스커피")
    share = _add_source(db_session, candidate, member_id)
    _vote(db_session, candidate, member_id, Choice.HARD, HardReason.OTHER, "이전 메모")
    member = db_session.get(TripMember, (UUID(trip_id), member_id))
    assert member is not None
    db_session.delete(member)
    db_session.commit()

    listed = _list(client, trip_id, auth_headers)
    response = _detail(client, candidate.id, auth_headers)

    assert listed.status_code == response.status_code == 200
    added_by = {"user_id": str(member_id), "nickname": "탈퇴한 멤버"}
    detail = response.json()
    assert listed.json()["candidates"][0]["added_by"] == detail["added_by"] == added_by
    assert detail["source_count"] == len(detail["sources"]) == 1
    assert detail["sources"][0]["share_id"] == str(share.id)
    assert detail["sources"][0]["shared_by"] == added_by
    assert detail["votes"]["voted"] == 0
    assert detail["hard_reasons"] == detail["hard_memos"] == []


def test_openapi_place_provider_is_kakao(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    provider = schemas["Place"]["properties"]["provider"]
    assert provider["const"] == "KAKAO"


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


def test_patch_persists_a_change_in_category_order(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
) -> None:
    candidate = _add_candidate(
        db_session, trip_id, host_id, name="바모스커피", categories=["CAFE", "SHOP"]
    )
    order = ["SHOP", "CAFE"]

    response = _patch(client, candidate.id, auth_headers, {"categories": order})

    assert response.status_code == 200
    assert response.json()["categories"] == order
    with Session(db_engine) as fresh_session:
        stored = fresh_session.get(Candidate, candidate.id)
        assert stored is not None
        assert stored.categories == order
    assert _detail(client, candidate.id, auth_headers).json()["categories"] == order


def test_concurrent_patches_preserve_changes_to_different_fields(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    trip_id: str,
    candidate: Candidate,
) -> None:
    friend_headers, _ = _add_member(client, db_session, trip_id, "동료")
    candidate_id = candidate.id
    ready = Barrier(2, timeout=10)
    lock = Lock()
    reads = 0

    def synchronize_first_reads(*args: Any) -> None:
        if "from candidates" not in args[2].lower():
            return
        nonlocal reads
        with lock:
            reads += 1
            first_attempt = reads <= 2
        if first_attempt:
            ready.wait()

    # SQLite에서는 두 요청이 읽은 뒤 쓰기를 시도한다. PG에서는 행 잠금 전에 만난다.
    cursor_event = (
        "after_cursor_execute" if db_engine.dialect.name == "sqlite" else "before_cursor_execute"
    )
    event.listen(db_engine, cursor_event, synchronize_first_reads)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            categories = executor.submit(
                _patch, client, candidate_id, auth_headers, {"categories": ["SHOP"]}
            )
            reason = executor.submit(
                _patch, client, candidate_id, friend_headers, {"reason": "전망"}
            )
            responses = [categories.result(), reason.result()]
    finally:
        event.remove(db_engine, cursor_event, synchronize_first_reads)

    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json()["categories"] == ["SHOP"]
    assert responses[1].json()["reason"] == "전망"
    assert _stored(db_session, candidate) == (["SHOP"], "전망")


def test_concurrent_patch_can_clear_reason_and_returns_each_commit(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    auth_headers: dict[str, str],
    trip_id: str,
    host_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow_sqlite_writer_during_read(db_engine)
    candidate = _add_candidate(db_session, trip_id, host_id, name="바모스커피")
    friend_headers, _ = _add_member(client, db_session, trip_id, "동료")
    candidate_id = candidate.id
    write_flushed, clear_read, write_committed, clear_finished = (Event() for _ in range(4))
    commit = Session.commit

    def hold_writer_response(session: Session) -> None:
        if write_flushed.is_set():
            commit(session)
            return
        session.flush()
        write_flushed.set()
        assert clear_read.wait(10)
        commit(session)
        write_committed.set()
        assert clear_finished.wait(10)

    def before_lock(*args: Any) -> None:
        sql = args[2].lower()
        if write_flushed.is_set() and "from candidates" in sql and "for update" in sql:
            clear_read.set()

    def after_read(*args: Any) -> None:
        sql = args[2].lower()
        if write_flushed.is_set() and "from candidates" in sql and "for update" not in sql:
            clear_read.set()
            assert write_committed.wait(10)

    monkeypatch.setattr(Session, "commit", hold_writer_response)
    event.listen(db_engine, "before_cursor_execute", before_lock)
    event.listen(db_engine, "after_cursor_execute", after_read)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            writer = executor.submit(
                _patch, client, candidate_id, friend_headers, {"reason": "전망"}
            )
            try:
                assert write_flushed.wait(10)
                clearer = executor.submit(
                    _patch, client, candidate_id, auth_headers, {"reason": None}
                )
                cleared = clearer.result(timeout=15)
            finally:
                clear_finished.set()
            written = writer.result(timeout=15)
    finally:
        event.remove(db_engine, "before_cursor_execute", before_lock)
        event.remove(db_engine, "after_cursor_execute", after_read)

    assert written.status_code == cleared.status_code == 200
    assert written.json()["reason"] == "전망"
    assert cleared.json()["reason"] is None
    assert _stored(db_session, candidate)[1] is None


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
