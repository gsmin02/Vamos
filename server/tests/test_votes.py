"""후보 의사 표시(S-09) 테스트."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Choice,
    HardReason,
    Place,
    Provider,
    Role,
    Trip,
    TripMember,
    Vote,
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


@pytest.fixture
def member(client: TestClient, db_session: Session, trip_id: str) -> tuple[dict[str, str], UUID]:
    headers, user_id = _register_device(client)
    db_session.add(
        TripMember(trip_id=UUID(trip_id), user_id=user_id, nickname="지우", role=Role.MEMBER)
    )
    db_session.commit()
    return headers, user_id


def _vote_rows(db_session: Session, candidate_id: UUID) -> list[Vote]:
    return list(db_session.scalars(select(Vote).where(Vote.candidate_id == candidate_id)))


def test_put_vote_replaces_choice_and_memo(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    member: tuple[dict[str, str], UUID],
) -> None:
    headers, user_id = member
    url = f"/v1/candidates/{candidate_id}/vote"
    cases = [
        ({"choice": "WANT"}, ("WANT", None, None), (1, 0, 0)),
        (
            {"choice": "HARD", "hard_reason": "DIET", "memo": "회는 못 먹어요"},
            ("HARD", "DIET", "회는 못 먹어요"),
            (0, 0, 1),
        ),
        ({"choice": "HARD", "hard_reason": "DIET"}, ("HARD", "DIET", None), (0, 0, 1)),
        ({"choice": "NEUTRAL"}, ("NEUTRAL", None, None), (0, 1, 0)),
    ]
    for payload, (choice, reason, memo), (want, neutral, hard) in cases:
        response = client.put(url, json=payload, headers=headers)
        assert response.status_code == 200
        assert response.json() == {
            "candidate_id": str(candidate_id),
            "choice": choice,
            "hard_reason": reason,
            "memo": memo,
            "votes": {"want": want, "neutral": neutral, "hard": hard, "voted": 1, "not_voted": 1},
        }
        [saved] = _vote_rows(db_session, candidate_id)
        assert (saved.user_id, saved.choice, saved.hard_reason, saved.memo) == (
            user_id,
            choice,
            reason,
            memo,
        )
        db_session.rollback()


def test_vote_counts_ignore_former_member(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    member: tuple[dict[str, str], UUID],
) -> None:
    _, former_member_id = _register_device(client)
    db_session.add(
        Vote(
            candidate_id=candidate_id,
            user_id=former_member_id,
            choice=Choice.HARD,
            hard_reason=HardReason.BUDGET,
        )
    )
    db_session.commit()
    response = client.put(
        f"/v1/candidates/{candidate_id}/vote", json={"choice": "WANT"}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["votes"] == {
        "want": 1,
        "neutral": 0,
        "hard": 0,
        "voted": 1,
        "not_voted": 1,
    }


@pytest.mark.parametrize(
    ("payload", "code", "field"),
    [
        ({"choice": "HARD"}, "HARD_REASON_REQUIRED", "hard_reason"),
        ({"choice": "HARD", "hard_reason": None}, "HARD_REASON_REQUIRED", "hard_reason"),
        ({}, "INVALID_INPUT", "choice"),
        ({"choice": "UNKNOWN"}, "INVALID_INPUT", "choice"),
        ({"choice": "HARD", "hard_reason": "UNKNOWN"}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": 10}, "INVALID_INPUT", "memo"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": "가" * 101}, "INVALID_INPUT", "memo"),
        ({"choice": "HARD", "hard_reason": "DIET", "memo": "가\x00나"}, "INVALID_INPUT", "memo"),
        ({"choice": "WANT", "hard_reason": "DIET"}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "NEUTRAL", "hard_reason": "DIET"}, "INVALID_INPUT", "hard_reason"),
        ({"choice": "WANT", "memo": "  "}, "INVALID_INPUT", "memo"),
        ({"choice": "NEUTRAL", "memo": ""}, "INVALID_INPUT", "memo"),
    ],
)
def test_vote_rejects_invalid_input(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    payload: dict[str, object],
    code: str,
    field: str,
) -> None:
    response = client.put(f"/v1/candidates/{candidate_id}/vote", json=payload, headers=auth_headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["field"] == field
    assert _vote_rows(db_session, candidate_id) == []


@pytest.mark.parametrize(
    ("choice", "reason", "memo", "stored_memo"),
    [
        ("HARD", "DIET", " " + "가" * 100 + "\t", "가" * 100),
        ("HARD", "DIET", " \t\n", None),
        ("HARD", "DIET", None, None),
        ("WANT", None, None, None),
        ("NEUTRAL", None, None, None),
    ],
)
def test_vote_accepts_null_and_trims_hard_memo(
    client: TestClient,
    db_session: Session,
    candidate_id: UUID,
    auth_headers: dict[str, str],
    choice: str,
    reason: str | None,
    memo: str | None,
    stored_memo: str | None,
) -> None:
    response = client.put(
        f"/v1/candidates/{candidate_id}/vote",
        json={"choice": choice, "hard_reason": reason, "memo": memo},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["memo"] == stored_memo
    [saved] = _vote_rows(db_session, candidate_id)
    assert saved.memo == stored_memo
