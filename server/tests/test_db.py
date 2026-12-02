from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import QueuePool, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vamos.repositories.db import create_db_engine, get_engine, get_session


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
