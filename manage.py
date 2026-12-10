"""Command line: python manage.py <init-db|seed|run|etl|export-facts|create-superadmin>"""
import argparse
import getpass
import os

from app import create_app


def main():
    parser = argparse.ArgumentParser(description="EduCloud BI management")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="create the tables (idempotent)")
    p = sub.add_parser("seed", help="load fictional demo data")
    p.add_argument("--reset", action="store_true", help="DROP all tables first")
    p.add_argument("--if-empty", action="store_true", help="do nothing when data already exists")
    p = sub.add_parser("run", help="start the development server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 5000)))
    sub.add_parser("etl", help="batch job: KPI snapshots, risk scores and alerts")
    p = sub.add_parser("export-facts", help="export fact tables as CSV for a data warehouse")
    p.add_argument("folder")
    p = sub.add_parser("create-superadmin", help="create the first platform administrator")
    p.add_argument("email")
    args = parser.parse_args()
    app = create_app()
    database = app.extensions["db"]

    if args.command == "init-db":
        database.create_schema()
        ensure_roles(app)
        print("Database ready.")
    elif args.command == "seed":
        if args.reset and app.config["EC"].ENV == "production":
            raise SystemExit("Refusing to drop tables when APP_ENV=production")
        database.create_schema(drop=args.reset)
        from app.db import db
        from seed import DEMO_PASSWORD, seed
        with app.app_context():
            filled = db().scalar("SELECT COUNT(*) FROM schools")
        if filled and args.if_empty:
            print("Data already present; seeding skipped.")
            return
        seed(app)
        print(f"Demo data loaded. Password for every demo account: {DEMO_PASSWORD}")
    elif args.command == "run":
        app.run(host=args.host, port=args.port)
    elif args.command == "etl":
        from app.analytics.etl import snapshot_school
        from app.db import db
        with app.app_context():
            ids = [r["id"] for r in db().query("SELECT id FROM schools WHERE status = 'active'")]
        for sid in ids:
            print(sid, snapshot_school(app, sid))
    elif args.command == "export-facts":
        from app.analytics.etl import export_facts
        print(export_facts(app, args.folder))
    elif args.command == "create-superadmin":
        from app.db import db
        from app.security import hash_password
        from app.util import now
        password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Password (10+ characters): ")
        if len(password) < 10:
            raise SystemExit("Password too short")
        ensure_roles(app)
        with app.app_context():
            db().insert("users", {"role": "super_admin", "email": args.email.lower(), "password_hash": hash_password(password),
                                  "full_name": "Platform Administrator", "created_at": now()})
            db().commit()
        print("Super administrator created.")


def ensure_roles(app):
    from app.db import db
    from app.permissions import ROLES
    with app.app_context():
        for code, name in ROLES.items():
            db().execute("INSERT INTO roles (code, name) VALUES (?, ?) ON CONFLICT (code) DO NOTHING", (code, name))
        db().commit()


if __name__ == "__main__":
    main()
