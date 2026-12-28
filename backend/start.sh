#!/bin/sh
# One process, so there is exactly one job supervisor. Threads serve requests side by side.
set -e
python manage.py migrate --noinput
# A storage problem is written to the log but does not stop people reading saved books.
python manage.py setup_storage || true
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers 1 --threads 8 --timeout 150 --graceful-timeout 20 \
  --access-logfile - --access-logformat '{"path":"%(U)s","status":%(s)s,"ms":%(M)s,"method":"%(m)s"}'
