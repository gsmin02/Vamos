"""후보 의견(X-03) 테스트."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, inspect, select, update
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Comment,
    Place,
    Provider,
    Role,
    Trip,
    TripMember,
)


@pytest.fixture
def candidate_id(db_session: Session, trip_id: str) -> UUID:
    trip = db_session.get_one(Trip, UUID(trip_id))
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=uuid4().hex,
        name="부산 식당",
        lat=35.158,
        lng=129.16,
    )
    db_session.add(place)
    db_session.flush()
    candidate_id = uuid4()
    db_session.add(
        Candidate(
            id=candidate_id,
            trip_id=trip.id,
            place_id=place.id,
            added_by=trip.host_user_id,
            categories=["FOOD"],
            status=CandidateStatus.ACTIVE,
        )
    )
    db_session.commit()
    return candidate_id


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


@pytest.fixture
def member(client: TestClient, db_session: Session, trip_id: str) -> tuple[dict[str, str], UUID]:
    return _add_member(client, db_session, trip_id, "지우")


def _host_id(db_session: Session, trip_id: str) -> UUID:
    host_id = db_session.get_one(Trip, UUID(trip_id)).host_user_id
    db_session.rollback()  # SQLite 읽기 트랜잭션을 끝내 앱의 쓰기를 막지 않는다.
    return host_id


def _comment_rows(db_session: Session, candidate_id: UUID) -> list[Comment]:
    db_session.expire_all()
    return list(db_session.scalars(select(Comment).where(Comment.candidate_id == candidate_id)))


def _url(candidate_id: UUID | str) -> str:
    return f"/v1/candidates/{candidate_id}/comments"


def _error(response: object) -> tuple[int, str, str | None]:
    assert hasattr(response, "status_code") and hasattr(response, "json")
    error = response.json()["error"]
    return response.status_code, error["code"], error["field"]


def test_post_comment_returns_saved_comment(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    candidate_id: UUID,
    auth_headers: dict[str, str],
) -> None:
    response = client.post(
        _url(candidate_id), json={"body": "오픈 시간 맞춰 가요"}, headers=auth_headers
    )

    assert response.status_code == 201
    comment = response.json()
    [saved] = _comment_rows(db_session, candidate_id)
    assert comment == {
        "comment_id": str(saved.id),
        "candidate_id": str(candidate_id),
        "author": {"user_id": str(_host_id(db_session, trip_id)), "nickname": "서윤"},
        "body": "오픈 시간 맞춰 가요",
        "created_at": saved.created_at.isoformat().replace("+00:00", "Z"),
    }
    assert (saved.user_id, saved.body) == (_host_id(db_session, trip_id), "오픈 시간 맞춰 가요")


def test_get_comments_lists_members_comments_in_creation_order(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    member: tuple[dict[str, str], UUID],
) -> None:
    member_headers, member_id = member
    host_id = _host_id(db_session, trip_id)
    posts = [
        (auth_headers, "첫 의견"),
        (member_headers, "두 번째 의견"),
        (auth_headers, "세 번째 의견"),
    ]
    created = []
    for headers, body in posts:
        response = client.post(_url(candidate_id), json={"body": body}, headers=headers)
        assert response.status_code == 201
        created.append(response.json())

    for headers in (auth_headers, member_headers):
        response = client.get(_url(candidate_id), headers=headers)
        assert response.status_code == 200
        assert response.json() == {"comments": created}
    authors = [(c["author"]["user_id"], c["author"]["nickname"]) for c in created]
    assert authors == [(str(host_id), "서윤"), (str(member_id), "지우"), (str(host_id), "서윤")]


def test_get_comments_breaks_time_ties_by_comment_id(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    candidate_id: UUID,
    auth_headers: dict[str, str],
) -> None:
    same_time = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    ids = [uuid4() for _ in range(5)]
    host_id = _host_id(db_session, trip_id)
    db_session.add_all(
        Comment(
            id=comment_id,
            candidate_id=candidate_id,
            user_id=host_id,
            body="같은 시각",
            created_at=same_time,
        )
        for comment_id in ids
    )
    db_session.add(
        Comment(
            candidate_id=candidate_id,
            user_id=host_id,
            body="먼저 쓴 의견",
            created_at=datetime(2026, 11, 30, tzinfo=UTC),
        )
    )
    db_session.commit()

    response = client.get(_url(candidate_id), headers=auth_headers)

    assert response.status_code == 200
    comments = response.json()["comments"]
    assert comments[0]["body"] == "먼저 쓴 의견"
    assert [c["comment_id"] for c in comments[1:]] == [str(i) for i in sorted(ids)]
    assert {c["created_at"] for c in comments[1:]} == {"2026-12-01T12:00:00Z"}


def test_get_comments_is_empty_without_comments(
    client: TestClient, candidate_id: UUID, auth_headers: dict[str, str]
) -> None:
    response = client.get(_url(candidate_id), headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {"comments": []}


def test_comments_list_only_the_candidates_comments(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    candidate_id: UUID,
    auth_headers: dict[str, str],
) -> None:
    other = db_session.get_one(Candidate, candidate_id)
    place = Place(
        provider=Provider.KAKAO, provider_place_id=uuid4().hex, name="카페", lat=35.1, lng=129.1
    )
    db_session.add(place)
    db_session.flush()
    other_id = uuid4()
    db_session.add(
        Candidate(
            id=other_id,
            trip_id=other.trip_id,
            place_id=place.id,
            added_by=other.added_by,
            categories=["CAFE"],
        )
    )
    db_session.commit()
    assert (
        client.post(
            _url(candidate_id), json={"body": "식당 의견"}, headers=auth_headers
        ).status_code
        == 201
    )
    assert (
        client.post(_url(other_id), json={"body": "카페 의견"}, headers=auth_headers).status_code
        == 201
    )

    bodies = [
        c["body"] for c in client.get(_url(candidate_id), headers=auth_headers).json()["comments"]
    ]

    assert bodies == ["식당 의견"]


def test_confirmed_candidate_accepts_comments(
    client: TestClient,
    db_session: Session,
    db_engine: Engine,
    candidate_id: UUID,
    auth_headers: dict[str, str],
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            update(Candidate)
            .where(Candidate.id == candidate_id)
            .values(
                status=CandidateStatus.CONFIRMED,
                confirmed_by=Candidate.added_by,
                confirmed_at=datetime.now(UTC),
            )
        )

    response = client.post(_url(candidate_id), json={"body": "확정 축하"}, headers=auth_headers)

    assert response.status_code == 201
    listed = client.get(_url(candidate_id), headers=auth_headers).json()["comments"]
    assert [c["body"] for c in listed] == ["확정 축하"]


def test_former_member_comment_keeps_placeholder_nickname(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    member: tuple[dict[str, str], UUID],
) -> None:
    member_headers, member_id = member
    assert (
        client.post(
            _url(candidate_id), json={"body": "다녀올게요"}, headers=member_headers
        ).status_code
        == 201
    )
    db_session.execute(
        delete(TripMember).where(
            TripMember.trip_id == UUID(trip_id), TripMember.user_id == member_id
        )
    )
    db_session.commit()

    [comment] = client.get(_url(candidate_id), headers=auth_headers).json()["comments"]

    assert comment["author"] == {"user_id": str(member_id), "nickname": "탈퇴한 멤버"}
    assert _error(client.get(_url(candidate_id), headers=member_headers)) == (
        403,
        "NOT_A_MEMBER",
        None,
    )


@pytest.mark.parametrize("method", ["POST", "GET"])
def test_comment_errors(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    method: str,
) -> None:
    stranger, _ = _register_device(client)
    payload = {"body": "의견"} if method == "POST" else None
    cases = [
        (_url(candidate_id), {}, (401, "UNAUTHORIZED", None)),
        (
            _url(candidate_id),
            {"Authorization": "Bearer invalid-token"},
            (401, "UNAUTHORIZED", None),
        ),
        (_url("not-a-uuid"), {}, (401, "UNAUTHORIZED", None)),
        (_url("not-a-uuid"), stranger, (422, "INVALID_INPUT", "candidate_id")),
        (_url(uuid4()), stranger, (404, "NOT_FOUND", None)),
        (_url(candidate_id), stranger, (403, "NOT_A_MEMBER", None)),
    ]
    for path, headers, expected in cases:
        response = client.request(method, path, json=payload, headers=headers)
        assert _error(response) == expected, path

    assert _comment_rows(db_session, candidate_id) == []


def test_list_comments_uses_constant_number_of_queries(
    client: TestClient,
    db_session: Session,
    trip_id: str,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    executed_sql: list[str],
) -> None:
    assert (
        client.post(_url(candidate_id), json={"body": "첫 의견"}, headers=auth_headers).status_code
        == 201
    )
    executed_sql.clear()
    assert len(client.get(_url(candidate_id), headers=auth_headers).json()["comments"]) == 1
    one_comment = len(executed_sql)

    for index in range(4):
        headers, _ = _add_member(client, db_session, trip_id, f"멤버{index}")
        for _ in range(2):
            response = client.post(_url(candidate_id), json={"body": "의견"}, headers=headers)
            assert response.status_code == 201
    executed_sql.clear()
    assert len(client.get(_url(candidate_id), headers=auth_headers).json()["comments"]) == 9

    assert len(executed_sql) == one_comment


def test_comment_lookup_by_candidate_has_index(db_engine: Engine) -> None:
    indexes = inspect(db_engine).get_indexes("comments")

    assert any(index["column_names"][:2] == ["candidate_id", "created_at"] for index in indexes)


def test_deleting_candidate_deletes_its_comments(
    db_session: Session, trip_id: str, candidate_id: UUID
) -> None:
    db_session.add(
        Comment(candidate_id=candidate_id, user_id=_host_id(db_session, trip_id), body="의견")
    )
    db_session.commit()

    db_session.execute(delete(Candidate).where(Candidate.id == candidate_id))
    db_session.commit()

    assert _comment_rows(db_session, candidate_id) == []


@pytest.mark.parametrize(
    ("body", "saved"),
    [
        ("가", "가"),
        ("가" * 300, "가" * 300),
        (" \t" + "가" * 300 + "\n ", "가" * 300),
        ("😀" * 300, "😀" * 300),
        ("첫 줄\n둘째 줄", "첫 줄\n둘째 줄"),
    ],
    ids=["1자", "300자", "앞뒤 공백 제거 후 300자", "코드 포인트 300개", "안쪽 줄바꿈"],
)
def test_comment_body_accepts_1_to_300_characters(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    body: str,
    saved: str,
) -> None:
    response = client.post(_url(candidate_id), json={"body": body}, headers=auth_headers)

    assert response.status_code == 201
    assert response.json()["body"] == saved
    assert [comment.body for comment in _comment_rows(db_session, candidate_id)] == [saved]


@pytest.mark.parametrize(
    "payload",
    [
        {"body": ""},
        {"body": " \t\n "},
        {"body": "가" * 301},
        {"body": "😀" * 301},
        {"body": "가\x00나"},
        {"body": "\ud800"},
        {"body": "가\udfff"},
        {"body": None},
        {"body": 10},
        {},
    ],
    ids=[
        "0자",
        "공백만",
        "301자",
        "코드 포인트 301개",
        "NUL",
        "서로게이트",
        "끝 서로게이트",
        "null",
        "숫자",
        "없음",
    ],
)
def test_comment_body_rejects_invalid_values(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    payload: dict[str, object],
) -> None:
    response = client.post(
        _url(candidate_id),
        content=json.dumps(payload),
        headers={**auth_headers, "Content-Type": "application/json"},
    )

    assert _error(response) == (422, "INVALID_INPUT", "body")
    assert _comment_rows(db_session, candidate_id) == []


def test_invalid_body_is_reported_before_missing_candidate(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(_url(uuid4()), json={"body": " "}, headers=auth_headers)

    assert _error(response) == (422, "INVALID_INPUT", "body")


@pytest.mark.parametrize("body", ["", "가" * 301], ids=["0자", "301자"])
def test_comment_table_rejects_body_outside_1_to_300_characters(
    db_session: Session, trip_id: str, candidate_id: UUID, body: str
) -> None:
    db_session.add(
        Comment(candidate_id=candidate_id, user_id=_host_id(db_session, trip_id), body=body)
    )

    # PostgreSQL은 VARCHAR(300)을 넘는 값을 검사 제약보다 먼저 DataError로 거절한다.
    with pytest.raises((IntegrityError, DataError)):
        db_session.commit()
