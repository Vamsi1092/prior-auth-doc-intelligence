"""Alembic environment.

- The URL comes from `sqlalchemy.url` if a caller set it programmatically (tests), otherwise
  from `DATABASE_URL` in the application settings. It is never written to alembic.ini.
- Only the default (public) schema is managed here. The `langgraph` schema belongs to the
  LangGraph checkpointer and is excluded (plan §4.8).
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import Connection

from priorauth.config import get_settings
from priorauth.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

EXCLUDED_SCHEMAS = frozenset({"langgraph"})


def _database_url() -> str:
    url = config.get_main_option("sqlalchemy.url")
    return url or get_settings().database_url.get_secret_value()


def _include_name(name: str | None, type_: str, _parent_names: object) -> bool:
    if type_ == "schema":
        return name not in EXCLUDED_SCHEMAS
    return True


def _configure(**kwargs: object) -> None:
    context.configure(
        target_metadata=target_metadata,
        include_name=_include_name,
        compare_type=True,
        compare_server_default=True,
        **kwargs,  # type: ignore[arg-type]
    )


def run_migrations_offline() -> None:
    _configure(url=_database_url(), literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _database_url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        _run_with_connection(connection)


def _run_with_connection(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
