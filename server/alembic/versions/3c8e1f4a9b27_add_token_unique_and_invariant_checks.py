"""토큰 해시 유니크 제약, 멤버 조회 인덱스, 날짜·링크 해시 검사 제약

- users.device_token_hash, trips.invite_token_hash: 유니크 제약(인덱스가 조회도 맡는다).
- trip_members(user_id): 내 여행방 목록 조회용 인덱스.
- trips: 종료일은 시작일과 같거나 뒤다.
- shared_items: 링크와 그 해시는 함께 있거나 함께 없다. 링크 중복 방지 부분 인덱스 조건에
  해시가 있는 행만 넣는다는 조건을 더한다.

Revision ID: 3c8e1f4a9b27
Revises: f9570c650917
Create Date: 2026-12-07 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3c8e1f4a9b27"
down_revision: str | Sequence[str] | None = "f9570c650917"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LINK_INDEX = "uq_shared_items_trip_id_normalized_url_hash"
_TRIP_DATES = "start_date IS NULL OR end_date IS NULL OR end_date >= start_date"
_LINK_HASH = (
    "(normalized_url IS NULL AND normalized_url_hash IS NULL)"
    " OR (normalized_url IS NOT NULL AND normalized_url_hash IS NOT NULL)"
)


def _create_link_index(where: str) -> None:
    condition = sa.text(where)
    op.create_index(
        _LINK_INDEX,
        "shared_items",
        ["trip_id", "normalized_url_hash"],
        unique=True,
        sqlite_where=condition,
        postgresql_where=condition,
    )


def upgrade() -> None:
    # SQLite의 batch 연산은 표를 새로 만들어 옮긴다.
    # 부분 인덱스는 먼저 지우고 마지막에 새 조건으로 만든다.
    op.drop_index(_LINK_INDEX, table_name="shared_items")
    with op.batch_alter_table("users") as batch_op:
        batch_op.create_unique_constraint(op.f("uq_users_device_token_hash"), ["device_token_hash"])
    with op.batch_alter_table("trips") as batch_op:
        batch_op.create_unique_constraint(op.f("uq_trips_invite_token_hash"), ["invite_token_hash"])
        batch_op.create_check_constraint(op.f("ck_trips_end_date_after_start_date"), _TRIP_DATES)
    with op.batch_alter_table("shared_items") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_shared_items_normalized_url_hash_matches_url"), _LINK_HASH
        )
    op.create_index(op.f("ix_trip_members_user_id"), "trip_members", ["user_id"])
    _create_link_index("status <> 'DISCARDED' AND normalized_url_hash IS NOT NULL")


def downgrade() -> None:
    op.drop_index(_LINK_INDEX, table_name="shared_items")
    op.drop_index(op.f("ix_trip_members_user_id"), table_name="trip_members")
    with op.batch_alter_table("shared_items") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_shared_items_normalized_url_hash_matches_url"), type_="check"
        )
    with op.batch_alter_table("trips") as batch_op:
        batch_op.drop_constraint(op.f("ck_trips_end_date_after_start_date"), type_="check")
        batch_op.drop_constraint(op.f("uq_trips_invite_token_hash"), type_="unique")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint(op.f("uq_users_device_token_hash"), type_="unique")
    _create_link_index("status <> 'DISCARDED'")
