import uuid
from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, StatementError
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

KST = timezone(timedelta(hours=9))
LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)


def add[T](session: Session, record: T) -> T:
    session.add(record)
    session.flush()
    return record


def add_user(session: Session) -> User:
    return add(session, User(device_token_hash=uuid.uuid4().hex))


def add_trip(session: Session, host: User) -> Trip:
    trip = Trip(
        name="부산 2박 3일",
        region_name="부산",
        host_user_id=host.id,
        invite_token_hash=uuid.uuid4().hex,
        invite_expires_at=datetime(2027, 1, 1, tzinfo=UTC),
    )
    return add(session, trip)


def add_member(
    session: Session, trip: Trip, user: User, nickname: str = "서윤", role: Role = Role.HOST
) -> TripMember:
    member = TripMember(trip_id=trip.id, user_id=user.id, nickname=nickname, role=role)
    return add(session, member)


def add_place(session: Session, provider_place_id: str = "12345678") -> Place:
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id=provider_place_id,
        name="○○커피 해운대점",
        lat=35.158,
        lng=129.16,
    )
    return add(session, place)


def add_candidate(session: Session, trip: Trip, place: Place, user: User) -> Candidate:
    candidate = Candidate(trip_id=trip.id, place_id=place.id, added_by=user.id, categories=["CAFE"])
    return add(session, candidate)


def test_saved_records_load_back_with_python_types(db_session: Session) -> None:
    host = add_user(db_session)
    trip = Trip(
        name="부산 2박 3일",
        region_code="BUSAN",
        region_name="부산",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 22),
        host_user_id=host.id,
        invite_token_hash="a" * 64,
        invite_expires_at=datetime(2026, 12, 31, 19, 0, tzinfo=KST),
    )
    add(db_session, trip)
    member = add_member(db_session, trip, host)
    place = Place(
        provider=Provider.KAKAO,
        provider_place_id="12345678",
        name="○○커피 해운대점",
        address="부산 해운대구 ○○동 00-0",
        road_address="부산 해운대구 ○○로 00",
        lat=35.158123,
        lng=129.160456,
        category_group_code="CE7",
        place_url="https://place.map.kakao.com/12345678",
    )
    add(db_session, place)
    candidate = Candidate(
        trip_id=trip.id,
        place_id=place.id,
        added_by=host.id,
        categories=["SHOP", "CAFE"],
        reason="바다 보이는 루프탑",
    )
    add(db_session, candidate)
    request_id = uuid.uuid4()
    share = SharedItem(
        trip_id=trip.id,
        shared_by=host.id,
        client_request_id=request_id,
        source_url="https://www.instagram.com/p/XXXXXXXX/?igsh=abc",
        normalized_url="https://www.instagram.com/p/XXXXXXXX/",
        source_type=SourceType.INSTAGRAM,
        shared_text="📍○○커피 해운대점",
        meta_title="○○커피",
        clues=[{"name": "○○커피", "branch": "해운대점", "region": None}],
        status=ShareStatus.CONFIRMED,
        candidate_id=candidate.id,
    )
    add(db_session, share)
    vote = Vote(
        candidate_id=candidate.id,
        user_id=host.id,
        choice=Choice.HARD,
        hard_reason=HardReason.DIET,
        memo="회는 못 먹어요",
    )
    add(db_session, vote)
    db_session.commit()  # 커밋하면 객체가 만료되어, 아래 값은 모두 DB에서 다시 읽는다.

    assert (trip.start_date, trip.end_date) == (date(2026, 12, 20), date(2026, 12, 22))
    assert trip.invite_expires_at == datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    assert trip.invite_expires_at.utcoffset() == timedelta(0)
    assert member.role is Role.HOST
    assert (place.provider, place.lat, place.lng) == (Provider.KAKAO, 35.158123, 129.160456)
    assert candidate.categories == ["SHOP", "CAFE"]
    assert share.client_request_id == request_id
    assert (share.source_type, share.status) == (SourceType.INSTAGRAM, ShareStatus.CONFIRMED)
    assert share.clues == [{"name": "○○커피", "branch": "해운대점", "region": None}]
    assert share.candidate_id == candidate.id
    assert (vote.choice, vote.hard_reason, vote.memo) == (
        Choice.HARD,
        HardReason.DIET,
        "회는 못 먹어요",
    )


def test_new_records_get_creation_time_and_initial_status(db_session: Session) -> None:
    before = datetime.now(UTC)
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    member = add_member(db_session, trip, host)
    share = SharedItem(
        trip_id=trip.id, shared_by=host.id, source_type=SourceType.OTHER, shared_text="○○커피"
    )
    add(db_session, share)
    candidate = add_candidate(db_session, trip, add_place(db_session), host)
    vote = add(db_session, Vote(candidate_id=candidate.id, user_id=host.id, choice=Choice.WANT))
    db_session.commit()
    after = datetime.now(UTC)

    assert share.status is ShareStatus.RECEIVED
    assert candidate.status is CandidateStatus.ACTIVE
    stamps = [
        host.created_at,
        trip.created_at,
        member.joined_at,
        share.created_at,
        share.updated_at,
        candidate.created_at,
        vote.updated_at,
    ]
    assert all(before <= stamp <= after for stamp in stamps)


def test_updated_at_moves_when_share_or_vote_changes(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    share = SharedItem(
        trip_id=trip.id, shared_by=host.id, source_type=SourceType.OTHER, shared_text="○○커피"
    )
    add(db_session, share)
    candidate = add_candidate(db_session, trip, add_place(db_session), host)
    vote = add(db_session, Vote(candidate_id=candidate.id, user_id=host.id, choice=Choice.WANT))
    share.updated_at = LONG_AGO
    vote.updated_at = LONG_AGO
    db_session.commit()

    share.status = ShareStatus.NEEDS_INPUT
    vote.choice = Choice.NEUTRAL
    db_session.commit()

    assert share.updated_at > LONG_AGO
    assert vote.updated_at > LONG_AGO


def test_time_without_timezone_is_not_saved(db_session: Session) -> None:
    host = add_user(db_session)
    trip = Trip(
        name="부산 2박 3일",
        region_name="부산",
        host_user_id=host.id,
        invite_token_hash="a" * 64,
        invite_expires_at=datetime(2027, 1, 1, 10, 0),
    )
    db_session.add(trip)

    with pytest.raises(StatementError, match="시간대"):
        db_session.flush()


def test_candidate_without_categories_is_rejected(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    place = add_place(db_session)
    db_session.add(Candidate(trip_id=trip.id, place_id=place.id, added_by=host.id, categories=None))

    with pytest.raises(IntegrityError):
        db_session.flush()


def test_value_outside_enum_is_rejected(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    add_member(db_session, trip, host)

    with pytest.raises(IntegrityError):
        db_session.execute(text("UPDATE trip_members SET role = 'OWNER'"))
