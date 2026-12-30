"""Alembic environment for the isolated audit & consent store (AUDIT_DATABASE_URL).

Usage (from v2/backend):  alembic -n audit upgrade head | downgrade base | check
"""
from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

import app.models.entities  # noqa: F401
from alembic import context
from app.core.config import get_settings
from app.core.database import AuditBase

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
_db_url = settings.AUDIT_DATABASE_URL
config.set_main_option("sqlalchemy.url", _db_url.replace("%", "%%"))

target_metadata = AuditBase.metadata
VERSION_TABLE = "alembic_version_audit"


def include_object(obj, name, type_, reflected, compare_to):
    """Only compare the audit/consent tables, so a shared clinical database does not show
    its clinical tables as differences."""
    if type_ == "table":
        return name in target_metadata.tables
    table = getattr(obj, "table", None)
    if table is not None:
        return table.name in target_metadata.tables
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=_db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=_db_url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=include_object,
            version_table=VERSION_TABLE,
            render_as_batch=_db_url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
