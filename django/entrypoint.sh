#!/usr/bin/env bash
set -euo pipefail

DB_HOST="${DJANGO_DB_HOST:-db}"
DB_PORT="${DJANGO_DB_PORT:-5432}"

echo "Waiting for PostgreSQL at ${DB_HOST}:${DB_PORT}..."
python - <<PY
import os, socket, time

host = os.environ.get("DJANGO_DB_HOST", "db")
port = int(os.environ.get("DJANGO_DB_PORT", "5432"))
deadline = time.time() + 60

while True:
    try:
        with socket.create_connection((host, port), timeout=2):
            break
    except OSError:
        if time.time() >= deadline:
            raise SystemExit(f"Timed out waiting for PostgreSQL at {host}:{port}")
        time.sleep(1)
PY
echo "PostgreSQL is ready."

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  echo "Applying database migrations..."
  python manage.py migrate --noinput
fi

exec "$@"
