#!/bin/sh
# Start-up for the web container: apply migrations, gather static files, run gunicorn.
set -e

python manage.py migrate --noinput
python manage.py collectstatic --noinput --verbosity 0

exec gunicorn mhews_database.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout "${GUNICORN_TIMEOUT:-120}" \
    --access-logfile - \
    --error-logfile -
