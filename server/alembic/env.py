"""Alembic 실행 환경. 모델(vamos.repositories.models)을 기준으로 마이그레이션한다."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, make_url, pool

from vamos.core.config import Settings
from vamos.repositories.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def database_url() -> str:
    """Config에 주소가 있으면(테스트) 그 주소를, 없으면 설정의 DATABASE_URL을 쓴다."""
    return config.get_main_option("sqlalchemy.url") or Settings().database_url


def run_migrations_offline() -> None:
    """DB에 연결하지 않고 SQL만 출력한다(alembic upgrade head --sql)."""
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = make_url(database_url())
    # sqlite3의 기존 트랜잭션 방식은 DDL 앞에 BEGIN을 내지 않아 표를 만들 때마다 바로 반영된다.
    # 중간에 멈추면 만든 표가 남아 다시 실행할 수 없다. PEP 249 방식(autocommit=False)으로 열어
    # 스키마 변경과 버전 기록을 한 트랜잭션에 묶는다. 외래 키 검사는 batch 연산이 표를 지우고
    # 새로 만들 때 걸리므로 앱 연결(repositories/db.py)과 달리 켜지 않는다.
    connect_args = {"autocommit": False} if url.get_backend_name() == "sqlite" else {}
    engine = create_engine(url, poolclass=pool.NullPool, connect_args=connect_args)
    with engine.connect() as connection:
        # SQLite는 ALTER TABLE을 일부만 지원한다. 열을 고치는 마이그레이션은
        # 표를 새로 만들어 옮기는 batch 연산으로 자동 생성되게 한다.
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
