"""설계서 13.2의 Must 테이블.

- 열거형은 DB 고유 ENUM 대신 VARCHAR(30)과 허용값 검사 제약으로 둔다. SQLite와 PostgreSQL에서
  같은 DDL이 되고, 값을 더할 때 타입을 고치지 않아도 된다.
- 시각은 UTC로 저장하고 UTC 시각으로 읽는다(UtcDateTime).
- 제약 이름은 NAMING_CONVENTION으로 정한다. 마이그레이션이 이름으로 제약을 찾아 고칠 수 있다.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Dialect,
    Enum,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates
from sqlalchemy.types import TypeDecorator

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utc_now() -> datetime:
    return datetime.now(UTC)


class UtcDateTime(TypeDecorator[datetime]):
    """시각 열. UTC로 바꿔 저장하고, 시간대를 저장하지 않는 SQLite에서도 UTC 시각으로 읽는다."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("시간대가 없는 시각은 저장할 수 없다. UTC 시각을 넘긴다.")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def _enum(enum_class: type[StrEnum], name: str) -> Enum:
    """열거형 열의 타입. name은 허용값 검사 제약의 이름(ck_<테이블>_<name>)이 된다."""
    return Enum(enum_class, name=name, native_enum=False, create_constraint=True, length=30)


class Role(StrEnum):
    HOST = "HOST"
    MEMBER = "MEMBER"


class SourceType(StrEnum):
    INSTAGRAM = "INSTAGRAM"
    NAVER_BLOG = "NAVER_BLOG"
    NAVER_MAP = "NAVER_MAP"
    KAKAO_MAP = "KAKAO_MAP"
    SCREENSHOT = "SCREENSHOT"
    OTHER = "OTHER"


class ShareStatus(StrEnum):
    RECEIVED = "RECEIVED"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    NEEDS_INPUT = "NEEDS_INPUT"
    CONFIRMED = "CONFIRMED"
    DISCARDED = "DISCARDED"


class FailReason(StrEnum):
    METADATA_UNAVAILABLE = "METADATA_UNAVAILABLE"
    NO_CLUE = "NO_CLUE"
    NO_RESULT = "NO_RESULT"
    EXTERNAL_TIMEOUT = "EXTERNAL_TIMEOUT"


class Provider(StrEnum):
    KAKAO = "KAKAO"
    GOOGLE = "GOOGLE"  # 해외 확장용(설계서 13.2, D7)


class CandidateStatus(StrEnum):
    ACTIVE = "ACTIVE"
    CONFIRMED = "CONFIRMED"


class Choice(StrEnum):
    WANT = "WANT"
    NEUTRAL = "NEUTRAL"
    HARD = "HARD"


class HardReason(StrEnum):
    BUDGET = "BUDGET"
    DIET = "DIET"
    DISTANCE = "DISTANCE"
    SCHEDULE = "SCHEDULE"
    PREFERENCE = "PREFERENCE"
    OTHER = "OTHER"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    device_token_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now)


class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(30))
    region_code: Mapped[str | None] = mapped_column(String(20))
    region_name: Mapped[str] = mapped_column(String(30))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    host_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    invite_token_hash: Mapped[str] = mapped_column(Text)
    invite_expires_at: Mapped[datetime] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now)


class TripMember(Base):
    __tablename__ = "trip_members"
    __table_args__ = (UniqueConstraint("trip_id", "nickname"),)

    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    nickname: Mapped[str] = mapped_column(String(12))
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    joined_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now)


_SHARE_KEPT = text("status <> 'DISCARDED'")


class SharedItem(Base):
    __tablename__ = "shared_items"
    __table_args__ = (
        UniqueConstraint("trip_id", "client_request_id"),
        # 같은 링크는 여행방에 하나만 둔다. 버린 항목은 빼서 같은 링크를 다시 저장할 수 있다(D22).
        # 키는 링크 원문 대신 그 해시다. 2048자 한글 링크는 PostgreSQL B-tree 키 한도를 넘는다(D29).
        Index(
            "uq_shared_items_trip_id_normalized_url_hash",
            "trip_id",
            "normalized_url_hash",
            unique=True,
            sqlite_where=_SHARE_KEPT,
            postgresql_where=_SHARE_KEPT,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id"))
    shared_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # 앱이 공유 저장 요청에 넣는 재전송 판별 ID(D22). 앱 요청이 아닌 스크린샷 항목은 NULL이다.
    client_request_id: Mapped[uuid.UUID | None]
    source_url: Mapped[str | None] = mapped_column(Text)
    normalized_url: Mapped[str | None] = mapped_column(Text)
    # 같은 링크 판별 키. normalized_url을 넣으면 모델이 채운다(_fill_normalized_url_hash).
    normalized_url_hash: Mapped[str | None] = mapped_column(String(64))
    source_type: Mapped[SourceType] = mapped_column(_enum(SourceType, "source_type"))
    shared_text: Mapped[str | None] = mapped_column(Text)
    meta_title: Mapped[str | None] = mapped_column(String(200))
    clues: Mapped[list[dict[str, str | None]] | None] = mapped_column(JSON(none_as_null=True))
    status: Mapped[ShareStatus] = mapped_column(
        _enum(ShareStatus, "share_status"), default=ShareStatus.RECEIVED
    )
    fail_reason: Mapped[FailReason | None] = mapped_column(_enum(FailReason, "fail_reason"))
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("candidates.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now, onupdate=utc_now)

    @validates("normalized_url")
    def _fill_normalized_url_hash(self, _key: str, url: str | None) -> str | None:
        """정규화 링크(UTF-8)의 SHA-256을 함께 저장한다. 링크가 길어도 키는 16진수 64자다."""
        self.normalized_url_hash = None if url is None else hashlib.sha256(url.encode()).hexdigest()
        return url


class Place(Base):
    __tablename__ = "places"
    __table_args__ = (UniqueConstraint("provider", "provider_place_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    provider: Mapped[Provider] = mapped_column(_enum(Provider, "provider"))
    provider_place_id: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str | None] = mapped_column(String(200))
    road_address: Mapped[str | None] = mapped_column(String(200))
    lat: Mapped[float] = mapped_column(Numeric(9, 6, asdecimal=False))
    lng: Mapped[float] = mapped_column(Numeric(9, 6, asdecimal=False))
    category_group_code: Mapped[str | None] = mapped_column(String(5))
    place_url: Mapped[str | None] = mapped_column(Text)


class Candidate(Base):
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("trip_id", "place_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    trip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trips.id"))
    place_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("places.id"))
    added_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    categories: Mapped[list[str]] = mapped_column(JSON(none_as_null=True))
    reason: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[CandidateStatus] = mapped_column(
        _enum(CandidateStatus, "candidate_status"), default=CandidateStatus.ACTIVE
    )
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now)


class Vote(Base):
    __tablename__ = "votes"
    __table_args__ = (
        CheckConstraint(
            "(choice = 'HARD' AND hard_reason IS NOT NULL)"
            " OR (choice <> 'HARD' AND hard_reason IS NULL)",
            name="hard_reason_matches_choice",
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidates.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    choice: Mapped[Choice] = mapped_column(_enum(Choice, "choice"))
    hard_reason: Mapped[HardReason | None] = mapped_column(_enum(HardReason, "hard_reason"))
    memo: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utc_now, onupdate=utc_now)
