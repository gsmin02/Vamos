"""공용 테스트 픽스처."""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, make_url, text
from sqlalchemy.orm import Session

from vamos.core.config import get_settings
from vamos.main import create_app
from vamos.repositories import db
from vamos.repositories.db import create_db_engine

SERVER_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def db_url(tmp_path: Path) -> Iterator[str]:
    """테스트마다 새로 만든 빈 DB의 주소.

    기본은 SQLite 파일이다. 환경 변수 TEST_DATABASE_URL에 PostgreSQL 주소를 주면 그 DB에
    테스트마다 새 스키마를 만들어 쓰고, 테스트가 끝나면 스키마를 지운다.
    """
    server_url = os.environ.get("TEST_DATABASE_URL")
    if not server_url:
        yield f"sqlite:///{tmp_path / 'test.db'}"
        return

    schema = f"test_{uuid.uuid4().hex}"
    admin = create_engine(server_url)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        url = make_url(server_url).update_query_dict({"options": f"-csearch_path={schema}"})
        yield url.render_as_string(hide_password=False)
    finally:
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


@pytest.fixture
def alembic_config(db_url: str) -> Config:
    """db_url의 DB에 적용하는 Alembic 설정. alembic.ini를 읽지 않아 로깅 설정을 바꾸지 않는다."""
    config = Config()
    config.set_main_option("script_location", str(SERVER_DIR / "alembic"))
    # 설정 값의 %는 보간 문자다. 주소의 퍼센트 인코딩(%3D 등)이 그대로 전달되게 한다.
    config.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    return config


@pytest.fixture
def db_engine(db_url: str, alembic_config: Config) -> Iterator[Engine]:
    """마이그레이션을 마친 빈 DB의 엔진. 제약 테스트가 운영과 같은 스키마를 검증한다."""
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    """설정 캐시를 테스트마다 비운다. 환경 변수를 바꾼 테스트의 설정이 다음 테스트로 새지 않는다."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def executed_sql(db_engine: Engine) -> Iterator[list[str]]:
    """db_engine에서 실행한 SQL 문과 커밋("COMMIT")을 실행 순서대로 모은다."""
    executed: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        executed.append(" ".join(statement.split()))

    def record_commit(_conn: Any) -> None:
        executed.append("COMMIT")

    event.listen(db_engine, "before_cursor_execute", record)
    event.listen(db_engine, "commit", record_commit)
    yield executed
    event.remove(db_engine, "before_cursor_execute", record)
    event.remove(db_engine, "commit", record_commit)


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """빈 DB에 연결한 세션."""
    with Session(db_engine) as session:
        yield session


@pytest.fixture
def app(db_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    """테스트 DB에 연결하는 앱."""
    monkeypatch.setattr(db, "get_engine", lambda: db_engine)
    return create_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/v1/devices")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['device_token']}"}


@pytest.fixture
def trip_payload() -> dict[str, str]:
    return {"name": "부산 여행", "region_code": "BUSAN", "region_name": "부산", "nickname": "서윤"}


@pytest.fixture
def trip_id(client: TestClient, auth_headers: dict[str, str], trip_payload: dict[str, str]) -> str:
    response = client.post("/v1/trips", json=trip_payload, headers=auth_headers)
    assert response.status_code == 201
    return str(response.json()["trip"]["trip_id"])
