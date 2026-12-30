#!/usr/bin/env bash
set -euo pipefail

echo "Running Alembic migrations..."
alembic upgrade head
echo "Running Alembic migrations for the audit & consent store..."
alembic -n audit upgrade head

if [[ "${DATABASE_URL:-}" == postgresql* ]] && [[ -f /app/infra/schema_rls.sql ]]; then
  echo "Applying PostgreSQL RLS and audit immutability rules..."
  python - <<'PY'
import os
import psycopg

db_url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
with open("/app/infra/schema_rls.sql", "r", encoding="utf-8") as fh:
    sql = fh.read()
with psycopg.connect(db_url, autocommit=True) as conn:
    conn.execute(sql)
print("PostgreSQL RLS applied successfully.")
PY
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${UVICORN_WORKERS:-2}"
