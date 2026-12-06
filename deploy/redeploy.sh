#!/usr/bin/env bash

set -euo pipefail

PROJECT_DIR="/home/django_user/apps/uae_crtn"
PYTHON_BIN="$PROJECT_DIR/venv/bin/python"

cd "$PROJECT_DIR"

echo "Backing up database..."
"$PYTHON_BIN" deploy/backup_database.py

echo "Running migrations..."
"$PYTHON_BIN" manage.py migrate --noinput

echo "Collecting static files..."
"$PYTHON_BIN" manage.py collectstatic --noinput

echo "Restarting Gunicorn..."
sudo systemctl restart curtain_master_gunicorn.service

echo "Reloading Nginx..."
sudo systemctl reload nginx

git rev-parse HEAD > "$PROJECT_DIR/.deployed-revision"
echo "Checking application health..."
"$PYTHON_BIN" - <<'PY'
import json
import time
import urllib.request
for attempt in range(30):
    try:
        with urllib.request.urlopen('http://127.0.0.1:8111/api/health/', timeout=3) as response:
            if json.load(response).get('status') == 'ok':
                break
    except Exception:
        pass
    time.sleep(1)
else:
    raise SystemExit('Backend health check failed after restart.')
print('Backend is healthy.')
PY

echo "Done."
