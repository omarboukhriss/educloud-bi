# Architecture
```
Browser (React SPA, SVG charts)  --HTTPS/JSON, cookie + X-Requested-With-->  Flask REST API (gunicorn)
                                                                              |-- api/*      blueprints (auth, people, academics, operations, grades, finance, communication, analytics, system)
                                                                              |-- analytics/ metrics, dashboards, risk, forecasting, recommendations, alerts, etl
                                                                              |-- security / permissions / scope (authN, RBAC, row-level scope, tenant)
                                                                              `-- db.py  ->  SQLite (dev) | PostgreSQL 16 (cloud)
```
- **Single container**: Flask serves `frontend/dist`; the SPA can also be hosted separately (`API_URL`, `CORS_ORIGINS`).
- **Request lifecycle**: `before_request` CSRF check -> `@require(permission)` resolves user + tenant -> handler -> `after_request` commits, bumps `schools.data_version` on writes (invalidates the analytics cache of that school), sets security headers.
- **Layers**: api (HTTP + validation with pydantic) -> services (audit, notifications, list queries) -> db (portable SQL with `?` placeholders).
- **Frontend**: generic `ListPage` (search/filter/page/CSV/CRUD modals) and a structure-driven dashboard renderer (KPIs -> cards, `{label,value}` lists -> bar/line/donut, matrices -> heatmap, `{x,y}` -> scatter, other lists -> tables). Menu items are filtered by the permission list returned by `/auth/me`.
