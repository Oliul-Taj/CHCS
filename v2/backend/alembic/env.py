from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool, text

import app.models.entities  # noqa: F401
from alembic import context
from app.core.config import get_settings
from app.core.database import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()

# Clinical database (DATABASE_URL), models on Base.
# The isolated audit & consent store has its own migration tree: alembic -n audit <command>.
_db_url = settings.DATABASE_URL
# ConfigParser interpolation treats '%' specially (e.g. URL-encoded passwords).
config.set_main_option("sqlalchemy.url", _db_url.replace("%", "%%"))

target_metadata = Base.metadata

# Tables managed outside SQLAlchemy models: PostGIS catalogs and the boundary tables
# created by app.services.geo_service.init_postgis_boundaries.
EXTERNAL_TABLES = {
    "spatial_ref_sys",
    "geometry_columns",
    "geography_columns",
    "raster_columns",
    "raster_overviews",
    "bd_districts",
    "bd_upazilas",
}
# Legacy v2.0 kept consent and audit tables inside the clinical database. They now live in the
# audit store; the old copies are left untouched (never dropped by migrations).
LEGACY_CLINICAL_TABLES = {"consent_tokens", "audit_events"}
# PostGIS geometry columns added at runtime by init_postgis_boundaries.
RUNTIME_COLUMNS = {("epidemic_outbreaks", "geom"), ("ambulances", "geom")}


_postgis_extension_tables: set[str] = set()


def include_name(name, type_, parent_names):
    # The PostGIS Docker image exposes tiger and topology tables through the search path.
    if type_ == "table" and name in _postgis_extension_tables:
        return False
    return True


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table":
        if name in EXTERNAL_TABLES or name.startswith("alembic_version"):
            return False
        if name in LEGACY_CLINICAL_TABLES:
            return False
    if type_ == "index" and reflected and getattr(obj, "table", None) is not None:
        if obj.table.name in EXTERNAL_TABLES or name in {"ix_ambulances_geom", "ix_outbreaks_geom"}:
            return False
    if type_ == "column" and reflected:
        table = getattr(obj, "table", None)
        if table is not None and (table.name, name) in RUNTIME_COLUMNS:
            return False
    return True


def _configure_kwargs() -> dict:
    return {
        "target_metadata": target_metadata,
        "include_object": include_object,
        "compare_type": True,
        "render_as_batch": _db_url.startswith("sqlite"),
    }


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, literal_binds=True, dialect_opts={"paramstyle": "named"}, **_configure_kwargs())
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        kwargs = _configure_kwargs()
        if connection.dialect.name == "postgresql":
            rows = connection.execute(text("""
                SELECT DISTINCT c.relname
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname IN ('tiger', 'tiger_data', 'topology')
                  AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
                  AND NOT EXISTS (
                      SELECT 1 FROM pg_class own
                      JOIN pg_namespace own_ns ON own_ns.oid = own.relnamespace
                      WHERE own_ns.nspname = current_schema()
                        AND own.relname = c.relname
                        AND own.relkind IN ('r', 'p')
                  )
            """)).scalars()
            _postgis_extension_tables.clear()
            _postgis_extension_tables.update(name for name in rows if name not in target_metadata.tables)
            connection.commit()
            kwargs["include_name"] = include_name
        context.configure(connection=connection, **kwargs)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
