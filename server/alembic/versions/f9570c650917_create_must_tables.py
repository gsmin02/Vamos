"""Must 테이블 생성(설계서 13.2)

Revision ID: f9570c650917
Revises:
Create Date: 2026-12-02 19:30:50.317598

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f9570c650917"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(*values: str, name: str) -> sa.Enum:
    """모델의 열거형과 같은 VARCHAR(30)과 허용값 검사 제약(ck_<테이블>_<name>)."""
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=30)


def upgrade() -> None:
    op.create_table(
        "places",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", _enum("KAKAO", "GOOGLE", name="provider"), nullable=False),
        sa.Column("provider_place_id", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("address", sa.String(length=200), nullable=True),
        sa.Column("road_address", sa.String(length=200), nullable=True),
        sa.Column("lat", sa.Numeric(precision=9, scale=6, asdecimal=False), nullable=False),
        sa.Column("lng", sa.Numeric(precision=9, scale=6, asdecimal=False), nullable=False),
        sa.Column("category_group_code", sa.String(length=5), nullable=True),
        sa.Column("place_url", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_places")),
        sa.UniqueConstraint(
            "provider", "provider_place_id", name=op.f("uq_places_provider_provider_place_id")
        ),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("device_token_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_table(
        "trips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=30), nullable=False),
        sa.Column("region_code", sa.String(length=20), nullable=True),
        sa.Column("region_name", sa.String(length=30), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("host_user_id", sa.Uuid(), nullable=False),
        sa.Column("invite_token_hash", sa.Text(), nullable=False),
        sa.Column("invite_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["host_user_id"], ["users.id"], name=op.f("fk_trips_host_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trips")),
    )
    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("place_id", sa.Uuid(), nullable=False),
        sa.Column("added_by", sa.Uuid(), nullable=False),
        sa.Column("categories", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("status", _enum("ACTIVE", "CONFIRMED", name="candidate_status"), nullable=False),
        sa.Column("confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["added_by"], ["users.id"], name=op.f("fk_candidates_added_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"], ["users.id"], name=op.f("fk_candidates_confirmed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["place_id"], ["places.id"], name=op.f("fk_candidates_place_id_places")
        ),
        sa.ForeignKeyConstraint(
            ["trip_id"], ["trips.id"], name=op.f("fk_candidates_trip_id_trips")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidates")),
        sa.UniqueConstraint("trip_id", "place_id", name=op.f("uq_candidates_trip_id_place_id")),
    )
    op.create_table(
        "trip_members",
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("nickname", sa.String(length=12), nullable=False),
        sa.Column("role", _enum("HOST", "MEMBER", name="role"), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["trip_id"], ["trips.id"], name=op.f("fk_trip_members_trip_id_trips")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_trip_members_user_id_users")
        ),
        sa.PrimaryKeyConstraint("trip_id", "user_id", name=op.f("pk_trip_members")),
        sa.UniqueConstraint("trip_id", "nickname", name=op.f("uq_trip_members_trip_id_nickname")),
    )
    op.create_table(
        "shared_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("shared_by", sa.Uuid(), nullable=False),
        sa.Column("client_request_id", sa.Uuid(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("normalized_url", sa.Text(), nullable=True),
        sa.Column("normalized_url_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "source_type",
            _enum(
                "INSTAGRAM",
                "NAVER_BLOG",
                "NAVER_MAP",
                "KAKAO_MAP",
                "SCREENSHOT",
                "OTHER",
                name="source_type",
            ),
            nullable=False,
        ),
        sa.Column("shared_text", sa.Text(), nullable=True),
        sa.Column("meta_title", sa.String(length=200), nullable=True),
        sa.Column("clues", sa.JSON(none_as_null=True), nullable=True),
        sa.Column(
            "status",
            _enum(
                "RECEIVED",
                "NEEDS_CONFIRMATION",
                "NEEDS_INPUT",
                "CONFIRMED",
                "DISCARDED",
                name="share_status",
            ),
            nullable=False,
        ),
        sa.Column(
            "fail_reason",
            _enum(
                "METADATA_UNAVAILABLE",
                "NO_CLUE",
                "NO_RESULT",
                "EXTERNAL_TIMEOUT",
                name="fail_reason",
            ),
            nullable=True,
        ),
        sa.Column("candidate_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_shared_items_candidate_id_candidates"),
        ),
        sa.ForeignKeyConstraint(
            ["shared_by"], ["users.id"], name=op.f("fk_shared_items_shared_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["trip_id"], ["trips.id"], name=op.f("fk_shared_items_trip_id_trips")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shared_items")),
        sa.UniqueConstraint(
            "trip_id",
            "client_request_id",
            name=op.f("uq_shared_items_trip_id_client_request_id"),
        ),
    )
    share_kept = sa.text("status <> 'DISCARDED'")
    op.create_index(
        "uq_shared_items_trip_id_normalized_url_hash",
        "shared_items",
        ["trip_id", "normalized_url_hash"],
        unique=True,
        sqlite_where=share_kept,
        postgresql_where=share_kept,
    )
    op.create_table(
        "votes",
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("choice", _enum("WANT", "NEUTRAL", "HARD", name="choice"), nullable=False),
        sa.Column(
            "hard_reason",
            _enum(
                "BUDGET",
                "DIET",
                "DISTANCE",
                "SCHEDULE",
                "PREFERENCE",
                "OTHER",
                name="hard_reason",
            ),
            nullable=True,
        ),
        sa.Column("memo", sa.String(length=100), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(choice = 'HARD' AND hard_reason IS NOT NULL)"
            " OR (choice <> 'HARD' AND hard_reason IS NULL)",
            name=op.f("ck_votes_hard_reason_matches_choice"),
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["candidates.id"], name=op.f("fk_votes_candidate_id_candidates")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_votes_user_id_users")),
        sa.PrimaryKeyConstraint("candidate_id", "user_id", name=op.f("pk_votes")),
    )


def downgrade() -> None:
    op.drop_table("votes")
    op.drop_index("uq_shared_items_trip_id_normalized_url_hash", table_name="shared_items")
    op.drop_table("shared_items")
    op.drop_table("trip_members")
    op.drop_table("candidates")
    op.drop_table("trips")
    op.drop_table("users")
    op.drop_table("places")
