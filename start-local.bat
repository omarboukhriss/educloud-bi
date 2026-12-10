@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  EduCloud BI - local launcher (this folder)
echo ============================================
echo.

REM --- Python environment -------------------------------------------------
if not exist ".venv\Scripts\python.exe" (
  echo [1/4] Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 goto :fail
)
call .venv\Scripts\python.exe -m pip --version >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python is not available. Install Python 3.10+ and add it to PATH.
  goto :fail
)

if not exist ".venv\Lib\site-packages\flask" (
  echo [2/4] Installing Python dependencies...
  .venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto :fail
) else (
  echo [2/4] Python dependencies: OK
)

REM --- Frontend ----------------------------------------------------------
if not exist "node_modules" (
  echo [3/4] Installing frontend dependencies...
  npm install --no-audit --no-fund
  if errorlevel 1 goto :fail
)
echo [3/4] Building the interface...
call npm run build
if errorlevel 1 goto :fail

REM --- Demo data ---------------------------------------------------------
echo [4/4] Preparing demo data...
.venv\Scripts\python.exe manage.py seed --if-empty
if errorlevel 1 goto :fail

REM --- Serve the built frontend from THIS folder -------------------------
set "FRONTEND_DIST=%~dp0dist"

echo.
echo Starting at http://localhost:5000
echo Demo login: admin@demo.edu  /  EduDemo#2026
echo Press Ctrl+C to stop.
echo.

start "" powershell -NoProfile -Command "Start-Sleep -Seconds 3; Start-Process 'http://localhost:5000'"

.venv\Scripts\python.exe manage.py run
set CODE=%ERRORLEVEL%
endlocal & exit /b %CODE%

:fail
echo.
echo [ERROR] Startup failed. See the messages above.
endlocal & exit /b 1
