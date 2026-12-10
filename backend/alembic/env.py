import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import DATABASE_URL
from app.database.database import Base, create_database_engine
from app import models  # Register all ORM tables in Base.metadata.

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _require_database_url() -> str:
    if not DATABASE_URL:
        raise RuntimeError(
            "Set DATABASE_URL or SUPABASE_DATABASE_URL before running Alembic."
        )
    return DATABASE_URL


def run_migrations_offline() -> None:
    context.configure(
        url=_require_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    _require_database_url()
    engine = create_database_engine()
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
