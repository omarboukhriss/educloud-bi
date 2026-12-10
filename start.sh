#!/usr/bin/env bash
# EduCloud BI - local development launcher (macOS / Linux / Git Bash)
set -euo pipefail
cd "$(dirname "$0")"

echo "============================================"
echo " EduCloud BI - local development launcher"
echo "============================================"

command -v python3 >/dev/null || { echo "[ERROR] python3 not found"; exit 1; }
command -v node >/dev/null || { echo "[ERROR] node not found"; exit 1; }

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/5] Creating virtual environment..."
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "[2/5] Installing Python dependencies..."
python -m pip install --disable-pip-version-check -r backend/requirements-dev.txt

echo "[3/5] Building the React frontend..."
( cd frontend && [ -d node_modules ] || npm install --no-audit --no-fund; npm run build )

echo "[4/5] Preparing the demo database..."
(
  cd backend
  if [ -f educloud.db ]; then python manage.py seed --if-empty; else python manage.py seed --reset; fi
)

echo "[5/5] Starting the server at http://localhost:5000  (Ctrl+C to stop)"
cd backend
exec python manage.py run
