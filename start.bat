@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  EduCloud BI - local development launcher
echo ============================================

where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python is not on PATH. Install Python 3.10+ and tick "Add Python to PATH".
  exit /b 1
)
where node >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Node.js is not on PATH. Install Node 20+ or 22 LTS recommended.
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/5] Creating virtual environment...
  python -m venv .venv
)
call .venv\Scripts\activate.bat

echo [2/5] Installing Python dependencies...
python -m pip install --disable-pip-version-check -r backend\requirements-dev.txt
if errorlevel 1 exit /b 1

echo [3/5] Building the React frontend...
pushd frontend >nul
if not exist "node_modules" call npm install --no-audit --no-fund
call npm run build
if errorlevel 1 (popd >nul & exit /b 1)
popd >nul

echo [4/5] Preparing the demo database...
pushd backend >nul
if not exist "educloud.db" (
  python manage.py seed --reset
) else (
  python manage.py seed --if-empty
)
if errorlevel 1 (popd >nul & exit /b 1)
popd >nul

echo [5/5] Starting the server at http://localhost:5000  (Ctrl+C to stop)
pushd backend >nul
python manage.py run
set CODE=%ERRORLEVEL%
popd >nul
exit /b %CODE%
