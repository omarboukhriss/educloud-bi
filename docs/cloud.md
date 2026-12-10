# Cloud deployment
**Render (render.yaml)**: push the repo, create a Blueprint; it builds the Dockerfile, provisions PostgreSQL, generates `AUTH_SECRET`. Set `APP_URL` to the public URL. First run: `python manage.py init-db` runs automatically at container start; load demo data once from the shell with `python manage.py seed --reset`. Create the production super admin with `python manage.py create-superadmin`.

**Any Docker host**: `docker compose up --build` (PostgreSQL + app). Put a TLS-terminating proxy in front, set `COOKIE_SECURE=true` and `TRUST_PROXY=true`.

**Scaling**: the app is stateless (sessions in the database) -> add gunicorn workers/instances behind a load balancer. The analytics cache is per process and keyed by `data_version`, so it is always invalidated correctly after writes. **Backups**: managed PostgreSQL snapshots; `manage.py export-facts` for analytical copies. **Config**: environment variables only (see `.env.example`).
