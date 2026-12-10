# EduCloud BI

Multi-tenant school management platform with a business-intelligence layer (dashboards, early warning, forecasting, decision support).
Flask REST API + React SPA (esbuild, no UI/chart libraries), SQLite locally and PostgreSQL in the cloud.

## Launch from the VS Code terminal (Windows)

Open the **educloud** folder in VS Code, open a **PowerShell** terminal (`Ctrl+`` `), then:

```powershell
.\start.bat
```

That single command creates `.venv`, installs the Python packages, installs the npm packages if needed, builds the frontend, seeds the demo database on first run, and starts the server. Open **http://localhost:5000** in your browser. Press **Ctrl+C** in the terminal to stop it.

> If PowerShell blocks the script, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` once, or use `cmd /c start.bat`.
> A harmless `npm warn cli ... does not support Node.js v25` message may appear; the build still succeeds. Node 22 LTS is the recommended version.

### Manual steps (equivalent, cross-platform)

```bash
# 1. Backend dependencies (from the project root)
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

# 2. Demo data (two schools)
python manage.py seed --reset

# 3. Frontend build (Flask serves frontend/dist)
cd ../frontend
npm install
npm run build

# 4. Start the app
cd ../backend
python manage.py run        # http://localhost:5000
```

For live frontend rebuilding while you edit: in a second terminal run `cd frontend && npm run dev`.

Demo accounts (password `EduDemo#2026`): `admin|director|teacher|accountant|parent|student|superadmin@demo.edu`

## Tests

```bash
cd backend && pytest        # 61 tests; SQLite by default, PostgreSQL via the pg shim / DATABASE_URL
```

## Docker / cloud

```bash
cp .env.example .env   # set AUTH_SECRET (32+ random chars)
docker compose up --build
```

`render.yaml` deploys the same image plus a managed PostgreSQL on Render (see `docs/cloud.md`).

## Documentation

`docs/architecture.md` · `erd.md` · `security.md` · `cloud.md` · `big-data.md` · `bi.md` · `early-warning.md` · `decision-support.md` · `demo-guide.md`
