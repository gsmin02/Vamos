import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, Engine, create_engine, event, inspect

from vamos.repositories.models import Base

SERVER_DIR = Path(__file__).resolve().parents[1]


def table_names(url: str) -> set[str]:
    engine = create_engine(url)
    names = set(inspect(engine).get_table_names())
    engine.dispose()
    return names


def test_upgrade_creates_schema_matching_models(db_url: str, alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")

    engine = create_engine(db_url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []
    engine.dispose()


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
