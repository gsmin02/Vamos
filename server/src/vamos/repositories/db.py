"""DB 연결과 세션. 접속 주소는 설정의 DATABASE_URL이다."""

from collections.abc import Iterator
from functools import cache
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session

from vamos.core.config import Settings


def create_db_engine(url: str) -> Engine:
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    """SQLite가 PostgreSQL과 같게 동작하도록 연결마다 설정한다.

    - 외래 키 검사: SQLite 기본값은 꺼짐이다. 트랜잭션 밖에서만 바뀌므로 먼저 켠다.
    - 트랜잭션: sqlite3의 기존 방식은 SELECT·DDL·SAVEPOINT 앞에 BEGIN을 내지 않아, 바깥
      트랜잭션을 되돌려도 끝낸 SAVEPOINT의 변경이 남는다. autocommit=False(Python 3.12 이상)로
      PEP 249 방식을 쓴다.
    """
    dbapi_connection.execute("PRAGMA foreign_keys = ON")
    dbapi_connection.autocommit = False


@cache
def get_engine() -> Engine:
    """설정의 DATABASE_URL로 만든 엔진. 프로세스 안에서 하나를 같이 쓴다."""
    return create_db_engine(Settings().database_url)


def get_session() -> Iterator[Session]:
    """FastAPI 의존성. 요청마다 세션을 열고 요청이 끝나면 닫는다. 커밋은 서비스가 한다."""
    with Session(get_engine()) as session:
        yield session
