import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import insert, text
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
LINK = "https://www.instagram.com/p/XXXXXXXX/"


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


def new_share(trip: Trip, user: User, **fields: Any) -> SharedItem:
    """요청마다 새 client_request_id를 가진 공유 항목. fields로 값을 바꾼다."""
    values: dict[str, Any] = {
        "client_request_id": uuid.uuid4(),
        "source_type": SourceType.INSTAGRAM,
        "source_url": LINK,
        "normalized_url": LINK,
    }
    return SharedItem(trip_id=trip.id, shared_by=user.id, **(values | fields))


def assert_rejected(session: Session, record: object) -> None:
    session.add(record)
    with pytest.raises(IntegrityError):
        session.flush()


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


def test_place_is_saved_once_per_provider_id(db_session: Session) -> None:
    add_place(db_session, "12345678")

    duplicate = Place(
        provider=Provider.KAKAO, provider_place_id="12345678", name="○○커피", lat=35.1, lng=129.1
    )
    assert_rejected(db_session, duplicate)


def test_trip_has_one_candidate_per_place(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    place = add_place(db_session)
    add_candidate(db_session, trip, place, host)

    duplicate = Candidate(trip_id=trip.id, place_id=place.id, added_by=host.id, categories=["FOOD"])
    assert_rejected(db_session, duplicate)


def test_member_has_one_vote_per_candidate(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    candidate = add_candidate(db_session, trip, add_place(db_session), host)
    vote = {"candidate_id": candidate.id, "user_id": host.id}
    db_session.execute(insert(Vote).values(**vote, choice=Choice.WANT))

    with pytest.raises(IntegrityError):
        db_session.execute(insert(Vote).values(**vote, choice=Choice.NEUTRAL))


@pytest.mark.parametrize(
    ("choice", "hard_reason"),
    [(Choice.HARD, None), (Choice.WANT, HardReason.DIET), (Choice.NEUTRAL, HardReason.BUDGET)],
)
def test_hard_reason_goes_with_hard_vote_only(
    db_session: Session, choice: Choice, hard_reason: HardReason | None
) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    candidate = add_candidate(db_session, trip, add_place(db_session), host)

    vote = Vote(candidate_id=candidate.id, user_id=host.id, choice=choice, hard_reason=hard_reason)
    assert_rejected(db_session, vote)


def test_nickname_is_unique_within_trip(db_session: Session) -> None:
    host = add_user(db_session)
    guest = add_user(db_session)
    trip = add_trip(db_session, host)
    add_member(db_session, trip, host, "서윤")

    duplicate = TripMember(trip_id=trip.id, user_id=guest.id, nickname="서윤", role=Role.MEMBER)
    assert_rejected(db_session, duplicate)


def test_same_nickname_is_allowed_in_another_trip(db_session: Session) -> None:
    host = add_user(db_session)
    other_host = add_user(db_session)
    add_member(db_session, add_trip(db_session, host), host, "서윤")

    add_member(db_session, add_trip(db_session, other_host), other_host, "서윤")


def test_client_request_id_is_unique_within_trip(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    request_id = uuid.uuid4()
    add(db_session, new_share(trip, host, client_request_id=request_id, normalized_url=None))

    duplicate = new_share(trip, host, client_request_id=request_id, normalized_url=None)
    assert_rejected(db_session, duplicate)


def test_same_client_request_id_is_allowed_in_another_trip(db_session: Session) -> None:
    host = add_user(db_session)
    request_id = uuid.uuid4()
    first_trip = add_trip(db_session, host)
    add(db_session, new_share(first_trip, host, client_request_id=request_id, normalized_url=None))

    other_trip = add_trip(db_session, host)
    add(db_session, new_share(other_trip, host, client_request_id=request_id, normalized_url=None))


def test_shares_without_client_request_id_can_repeat_in_trip(db_session: Session) -> None:
    """스크린샷 업로드 요청에는 요청 ID가 없다(api.md 7.23). 한 여행방에 여러 건 둘 수 있다."""
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    screenshot: dict[str, Any] = {
        "client_request_id": None,
        "source_type": SourceType.SCREENSHOT,
        "source_url": None,
        "normalized_url": None,
    }
    add(db_session, new_share(trip, host, **screenshot))

    add(db_session, new_share(trip, host, **screenshot))


@pytest.mark.parametrize(
    "status",
    [
        ShareStatus.RECEIVED,
        ShareStatus.NEEDS_CONFIRMATION,
        ShareStatus.NEEDS_INPUT,
        ShareStatus.CONFIRMED,
    ],
)
def test_link_cannot_repeat_while_share_is_kept(db_session: Session, status: ShareStatus) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    add(db_session, new_share(trip, host, status=status))

    assert_rejected(db_session, new_share(trip, host))


def long_korean_link() -> str:
    """API 상한(2048자)을 채운 한글 경로 링크. 글자를 계속 바꿔, DB가 압축해 줄이지 못하게 한다."""
    prefix = "https://blog.naver.com/vamos/"
    hangul = (chr(0xAC00 + i * 7919 % 11172) for i in range(2048 - len(prefix)))
    return prefix + "".join(hangul)


def test_link_up_to_api_limit_is_saved_once_per_trip(db_session: Session) -> None:
    """2048자 한글 링크는 6천 바이트가 넘어도 PostgreSQL 인덱스 키 한도에 걸리지 않는다."""
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    link = long_korean_link()
    add(db_session, new_share(trip, host, source_url=link, normalized_url=link))

    assert_rejected(db_session, new_share(trip, host, source_url=link, normalized_url=link))


def test_discarded_link_can_be_shared_again(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    add(db_session, new_share(trip, host, status=ShareStatus.DISCARDED))
    add(db_session, new_share(trip, host, status=ShareStatus.DISCARDED))

    add(db_session, new_share(trip, host))


def test_same_link_is_allowed_in_another_trip(db_session: Session) -> None:
    host = add_user(db_session)
    add(db_session, new_share(add_trip(db_session, host), host))

    add(db_session, new_share(add_trip(db_session, host), host))


def test_shares_without_link_can_repeat_in_trip(db_session: Session) -> None:
    """링크 없이 같은 장소명을 따로 두 번 공유하면 항목이 두 개다(D22)."""
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    no_link = {"source_type": SourceType.OTHER, "source_url": None, "normalized_url": None}
    add(db_session, new_share(trip, host, **no_link, shared_text="○○커피"))

    add(db_session, new_share(trip, host, **no_link, shared_text="○○커피"))


@pytest.mark.parametrize(
    "assignment",
    [
        pytest.param("normalized_url_hash = NULL", id="link-without-hash"),
        pytest.param("normalized_url = NULL", id="hash-without-link"),
    ],
)
def test_link_and_its_hash_are_saved_together(db_session: Session, assignment: str) -> None:
    """해시 없는 링크는 중복 방지 인덱스를 우회하므로 모델 밖 SQL로도 넣지 못한다."""
    host = add_user(db_session)
    trip = add_trip(db_session, host)
    add(db_session, new_share(trip, host))

    with pytest.raises(IntegrityError):
        db_session.execute(text(f"UPDATE shared_items SET {assignment}"))


def test_device_token_hash_is_unique(db_session: Session) -> None:
    token_hash = uuid.uuid4().hex
    add(db_session, User(device_token_hash=token_hash))

    assert_rejected(db_session, User(device_token_hash=token_hash))


def test_invite_token_hash_is_unique(db_session: Session) -> None:
    host = add_user(db_session)
    trip = add_trip(db_session, host)

    duplicate = Trip(
        name="제주 여행",
        region_name="제주",
        host_user_id=host.id,
        invite_token_hash=trip.invite_token_hash,
        invite_expires_at=datetime(2027, 1, 1, tzinfo=UTC),
    )
    assert_rejected(db_session, duplicate)


@pytest.mark.parametrize(
    ("start_date", "end_date", "accepted"),
    [
        (date(2026, 12, 24), date(2026, 12, 23), False),
        (date(2026, 12, 24), date(2026, 12, 24), True),
        (None, date(2026, 12, 23), True),
        (date(2026, 12, 24), None, True),
    ],
)
def test_trip_ends_on_or_after_its_start(
    db_session: Session, start_date: date | None, end_date: date | None, accepted: bool
) -> None:
    host = add_user(db_session)
    trip = Trip(
        name="부산 여행",
        region_name="부산",
        start_date=start_date,
        end_date=end_date,
        host_user_id=host.id,
        invite_token_hash=uuid.uuid4().hex,
        invite_expires_at=datetime(2027, 1, 1, tzinfo=UTC),
    )
    if accepted:
        add(db_session, trip)
    else:
        assert_rejected(db_session, trip)
