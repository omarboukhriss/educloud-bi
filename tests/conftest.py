"""Each test gets a fresh copy of the seeded demo database.
SQLite by default. For PostgreSQL set TEST_PG_URL to a server URL, e.g.
postgresql://user:pass@localhost:5432/postgres (the role needs CREATEDB)."""
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PG = os.environ.get("TEST_PG_URL")
if PG:
    try:
        import psycopg  # noqa: F401
    except ImportError:
        sys.path.insert(0, str(Path(__file__).parent / "pg_shim"))

from app import create_app  # noqa: E402
from seed import DEMO_PASSWORD, seed  # noqa: E402

TODAY = "2026-11-28"  # fixed so that demo data and expectations are reproducible
HEADERS = {"X-Requested-With": "educloud"}


def make(url):
    return create_app({"DATABASE_URL": url, "APP_TODAY": TODAY, "AUTH_SECRET": "test-secret-" * 4, "APP_ENV": "test"})


def pg_admin(sql):
    import psycopg
    conn = psycopg.connect(PG, autocommit=True)
    conn.cursor().execute(sql)
    conn.close()


def pg_url(name):
    return PG.rsplit("/", 1)[0] + "/" + name


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    if PG:
        pg_admin("DROP DATABASE IF EXISTS ec_template")
        pg_admin("CREATE DATABASE ec_template")
        url = pg_url("ec_template")
    else:
        path = tmp_path_factory.mktemp("db") / "template.db"
        url = f"sqlite:///{path}"
    app = make(url)
    app.extensions["db"].create_schema()
    seed(app)
    if not PG:
        conn = app.extensions["db"].connect()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()
        return path
    return url


@pytest.fixture
def app(template, tmp_path):
    if PG:
        pg_admin("DROP DATABASE IF EXISTS ec_test")
        pg_admin("CREATE DATABASE ec_test TEMPLATE ec_template")
        return make(pg_url("ec_test"))
    copy = tmp_path / "test.db"
    shutil.copy(template, copy)
    return make(f"sqlite:///{copy}")


class Client:
    def __init__(self, app):
        self.c = app.test_client()

    def request(self, method, url, json=None, headers=None):
        return self.c.open("/api" + url, method=method, json=json, headers={**HEADERS, **(headers or {})})

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, json=None, **kw):
        return self.request("POST", url, json={} if json is None else json, **kw)

    def put(self, url, json=None, **kw):
        return self.request("PUT", url, json=json, **kw)

    def patch(self, url, json=None, **kw):
        return self.request("PATCH", url, json=json, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)

    def ok(self, url):
        r = self.get(url)
        assert r.status_code == 200, (url, r.status_code, r.get_data(as_text=True)[:400])
        return r.get_json()


@pytest.fixture
def login(app):
    def _login(who, password=DEMO_PASSWORD):
        client = Client(app)
        email = who if "@" in who else f"{who}@demo.edu"
        r = client.post("/auth/login", {"email": email, "password": password})
        assert r.status_code == 200, r.get_json()
        return client
    return _login


@pytest.fixture
def sql(app):
    def _sql(query, params=()):
        conn = app.extensions["db"].connect()
        try:
            return conn.query(query, params)
        finally:
            conn.close()
    return _sql
