"""Alembic 실행 환경. 모델(vamos.repositories.models)을 기준으로 마이그레이션한다."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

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
    engine = create_engine(database_url(), poolclass=pool.NullPool)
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
