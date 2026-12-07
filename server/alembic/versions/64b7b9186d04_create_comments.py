"""후보 의견 테이블 생성(설계서 13.2 Comment, X-03)

- comments: 후보 의견. 후보가 지워지면 의견도 지운다. 본문은 1~300자다.
- 후보별 의견 목록을 작성순으로 읽는 인덱스(candidate_id, created_at, id).

Revision ID: 64b7b9186d04
Revises: 3c8e1f4a9b27
Create Date: 2026-12-08 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "64b7b9186d04"
down_revision: str | Sequence[str] | None = "3c8e1f4a9b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LIST_INDEX = "ix_comments_candidate_id_created_at_id"


def upgrade() -> None:
    op.create_table(
        "comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 300", name=op.f("ck_comments_body_length")),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_comments_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_comments_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comments")),
    )
    op.create_index(_LIST_INDEX, "comments", ["candidate_id", "created_at", "id"])


def downgrade() -> None:
    op.drop_index(_LIST_INDEX, table_name="comments")
    op.drop_table("comments")
