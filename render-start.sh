#!/usr/bin/env bash
set -e
python manage.py init-db
python manage.py seed --if-empty
exec gunicorn -b "0.0.0.0:${PORT:-5000}" -w 2 --access-logfile - 'app:create_app()'
