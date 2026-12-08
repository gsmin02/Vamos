import os
import subprocess
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import (
    CheckConstraint,
    Connection,
    Engine,
    create_engine,
    event,
    func,
    insert,
    inspect,
    select,
)

from vamos.repositories.models import Base

SERVER_DIR = Path(__file__).resolve().parents[1]


def table_names(url: str) -> set[str]:
    engine = create_engine(url)
    names = set(inspect(engine).get_table_names())
    engine.dispose()
    return names


def assert_schema_matches_models(url: str) -> None:
    """모델과 DB 스키마가 같다. Alembic 비교가 보지 않는 검사 제약과 부분 인덱스 조건도 비교한다."""
    engine = create_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []
        inspector = inspect(connection)
        for table in Base.metadata.sorted_tables:
            expected = {
                str(constraint.name)
                for constraint in table.constraints
                if isinstance(constraint, CheckConstraint)
            }
            reflected = {check["name"] for check in inspector.get_check_constraints(table.name)}
            assert reflected == expected, table.name
        link_index = next(
            index
            for index in inspector.get_indexes("shared_items")
            if index["name"] == "uq_shared_items_trip_id_normalized_url_hash"
        )
        where = link_index["dialect_options"][f"{engine.dialect.name}_where"]
        assert "normalized_url_hash IS NOT NULL" in str(where)
    engine.dispose()


def test_upgrade_creates_schema_matching_models(db_url: str, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    assert_schema_matches_models(db_url)


def test_latest_revision_downgrades_and_upgrades_again(db_url: str, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    command.downgrade(alembic_config, "-1")
    command.upgrade(alembic_config, "head")

    assert_schema_matches_models(db_url)


def test_member_lookup_by_user_has_index(db_url: str, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    engine = create_engine(db_url)
    indexes = inspect(engine).get_indexes("trip_members")
    engine.dispose()
    assert {"name": "ix_trip_members_user_id", "column_names": ["user_id"]} in [
        {"name": index["name"], "column_names": index["column_names"]} for index in indexes
    ]


def test_constraint_revision_keeps_existing_rows(db_url: str, alembic_config: Config) -> None:
    """제약을 더하는 마이그레이션은 표를 새로 만들어 옮겨도(SQLite) 기존 행을 그대로 둔다."""
    command.upgrade(alembic_config, "f9570c650917")
    user_id, trip_id = uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 1, tzinfo=UTC)
    engine = create_engine(db_url)
    with engine.begin() as connection:
        connection.execute(
            insert(Base.metadata.tables["users"]).values(
                id=user_id, device_token_hash="a" * 64, created_at=now
            )
        )
        connection.execute(
            insert(Base.metadata.tables["trips"]).values(
                id=trip_id,
                name="부산 여행",
                region_name="부산",
                start_date=date(2026, 12, 24),
                end_date=date(2026, 12, 26),
                host_user_id=user_id,
                invite_token_hash="b" * 64,
                invite_expires_at=now,
                created_at=now,
            )
        )
        connection.execute(
            insert(Base.metadata.tables["shared_items"]).values(
                id=uuid.uuid4(),
                trip_id=trip_id,
                shared_by=user_id,
                normalized_url="https://example.com/",
                normalized_url_hash="c" * 64,
                source_type="OTHER",
                status="RECEIVED",
                created_at=now,
                updated_at=now,
            )
        )

    command.upgrade(alembic_config, "head")

    with engine.connect() as connection:
        counts = [
            connection.scalar(select(func.count()).select_from(Base.metadata.tables[table]))
            for table in ("users", "trips", "shared_items")
        ]
    engine.dispose()
    assert counts == [1, 1, 1]


def test_downgrade_removes_all_tables(db_url: str, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    command.downgrade(alembic_config, "base")

    assert table_names(db_url) == {"alembic_version"}


@pytest.mark.parametrize("stop_at", ["CREATE TABLE trips", "INSERT INTO alembic_version"])
def test_upgrade_reruns_after_interruption(
    db_url: str, alembic_config: Config, stop_at: str
) -> None:
    """표를 만드는 중이나 버전을 기록하기 직전에 멈추면 만든 표가 남지 않아, 다시 실행할 수 있다."""

    def stop(
        conn: Connection, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        if stop_at in statement:
            raise RuntimeError("마이그레이션 중단")

    event.listen(Engine, "before_cursor_execute", stop)
    try:
        with pytest.raises(RuntimeError, match="중단"):
            command.upgrade(alembic_config, "head")
    finally:
        event.remove(Engine, "before_cursor_execute", stop)

    assert table_names(db_url) <= {"alembic_version"}
    command.upgrade(alembic_config, "head")
    assert set(Base.metadata.tables) <= table_names(db_url)


def test_cli_upgrade_uses_database_url_setting(db_url: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=SERVER_DIR,
        env=os.environ | {"DATABASE_URL": db_url},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert set(Base.metadata.tables) <= table_names(db_url)
