"""공용 테스트 픽스처."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from vamos.repositories.db import create_db_engine
from vamos.repositories.models import Base


@pytest.fixture
def db_session(tmp_path: Path) -> Iterator[Session]:
    """빈 DB에 연결한 세션. 테스트마다 새 SQLite 파일에 테이블을 만든다."""
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()
