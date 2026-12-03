import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import QueuePool, make_url, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vamos.repositories.db import create_db_engine, get_engine, get_session
from vamos.repositories.models import User


@pytest.fixture
def settings_db_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """DATABASE_URL을 임시 SQLite 파일로 두고, 캐시된 엔진을 테스트 앞뒤로 비운다."""
    db_file = tmp_path / "settings.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    get_engine.cache_clear()
    yield db_file
    get_engine().dispose()
    get_engine.cache_clear()


def test_session_connects_to_database_url_setting(settings_db_file: Path) -> None:
    sessions = get_session()
    session = next(sessions)
    session.execute(text("CREATE TABLE marker (id INTEGER)"))
    session.commit()
    next(sessions, None)

    assert settings_db_file.exists()


def test_session_returns_connection_when_request_ends(settings_db_file: Path) -> None:
    pool = get_engine().pool
    assert isinstance(pool, QueuePool)
    sessions = get_session()
    session = next(sessions)
    session.execute(text("SELECT 1"))
    assert pool.checkedout() == 1

    next(sessions, None)

    assert pool.checkedout() == 0


def test_sqlite_rejects_foreign_key_violation(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE parent (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE child (parent_id INTEGER REFERENCES parent (id))"))

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("INSERT INTO child (parent_id) VALUES (1)"))


def test_sqlite_savepoint_stays_inside_outer_transaction(tmp_path: Path) -> None:
    """바깥 트랜잭션을 되돌리면 그 안에서 끝낸 SAVEPOINT의 변경도 되돌아간다(PostgreSQL과 같음)."""
    engine = create_db_engine(f"sqlite:///{tmp_path / 'savepoint.db'}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE marker (id INTEGER)"))

    with Session(engine) as session:
        with session.begin_nested():
            session.execute(text("INSERT INTO marker (id) VALUES (1)"))
        session.rollback()

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM marker")).scalar_one() == 0


@pytest.mark.parametrize("run", [1, 2])
def test_each_test_starts_with_empty_database(db_session: Session, run: int) -> None:
    """두 번 도는 같은 테스트가 매번 빈 DB를 받는다. 앞선 실행이 커밋한 행이 남지 않는다."""
    assert db_session.scalars(select(User)).all() == []

    db_session.add(User(device_token_hash=f"run-{run}"))
    db_session.commit()


def test_test_database_is_built_by_migrations(db_session: Session, alembic_config: Config) -> None:
    """테스트 DB는 마이그레이션으로 만든다. 그래야 제약 테스트가 마이그레이션의 제약을 검증한다."""
    head = ScriptDirectory.from_config(alembic_config).get_current_head()

    current = MigrationContext.configure(db_session.connection()).get_current_revision()

    assert current == head


def test_test_database_follows_test_database_url(db_session: Session) -> None:
    """TEST_DATABASE_URL을 주면 그 DB에서 테스트한다. CI의 PostgreSQL 작업을 지킨다."""
    expected = make_url(os.environ.get("TEST_DATABASE_URL") or "sqlite://").get_backend_name()

    assert db_session.get_bind().dialect.name == expected
