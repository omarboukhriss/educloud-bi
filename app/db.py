"""Small data-access layer over SQLite (local) and PostgreSQL (cloud).

All SQL is written once with `?` placeholders and portable syntax.
Values are always passed as parameters; identifiers come only from code.
"""
import sqlite3
from decimal import Decimal
from pathlib import Path

from flask import current_app, g

SCHEMA = Path(__file__).with_name("schema.sql")


class Connection:
    def __init__(self, raw, dialect):
        self.raw, self.dialect = raw, dialect

    def execute(self, sql, params=()):
        if self.dialect == "postgres":
            sql = sql.replace("%", "%%").replace("?", "%s")
        cur = self.raw.cursor()
        cur.execute(sql, tuple(params))
        return cur

    def query(self, sql, params=()):
        cur = self.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return [{c: (float(v) if isinstance(v, Decimal) else v) for c, v in zip(cols, row)} for row in cur.fetchall()]

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=()):
        row = self.one(sql, params)
        return next(iter(row.values())) if row else None

    def insert(self, table, data):
        cols = ", ".join(data)
        marks = ", ".join("?" * len(data))
        return self.scalar(f"INSERT INTO {table} ({cols}) VALUES ({marks}) RETURNING id", list(data.values()))

    def insert_many(self, table, cols, rows, chunk=80):
        """Multi-row inserts: fast on both engines (used for bulk loads)."""
        for i in range(0, len(rows), chunk):
            part = rows[i:i + chunk]
            marks = ", ".join(["(" + ", ".join("?" * len(cols)) + ")"] * len(part))
            self.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES {marks}", [v for r in part for v in r])

    def update(self, table, data, **where):
        if not data:
            return 0
        sets = ", ".join(f"{k} = ?" for k in data)
        cond = " AND ".join(f"{k} = ?" for k in where)
        return self.execute(f"UPDATE {table} SET {sets} WHERE {cond}", [*data.values(), *where.values()]).rowcount

    def delete(self, table, **where):
        cond = " AND ".join(f"{k} = ?" for k in where)
        return self.execute(f"DELETE FROM {table} WHERE {cond}", list(where.values())).rowcount

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


class Database:
    def __init__(self, url):
        self.url = url
        if url.startswith("sqlite:///"):
            self.dialect = "sqlite"
        elif url.startswith(("postgres://", "postgresql://")):
            self.dialect = "postgres"
        else:
            raise ValueError("DATABASE_URL must start with sqlite:/// or postgresql://")

    def connect(self):
        if self.dialect == "sqlite":
            raw = sqlite3.connect(self.url[len("sqlite:///"):], timeout=15)
            raw.execute("PRAGMA foreign_keys = ON")
            raw.execute("PRAGMA journal_mode = WAL")
        else:
            import psycopg  # installed in the cloud image (requirements-prod.txt)
            raw = psycopg.connect(self.url)
        return Connection(raw, self.dialect)

    def schema_statements(self):
        pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if self.dialect == "sqlite" else "SERIAL PRIMARY KEY"
        num = "REAL" if self.dialect == "sqlite" else "DOUBLE PRECISION"
        text = "\n".join(l for l in SCHEMA.read_text().splitlines() if not l.strip().startswith("--"))
        text = text.replace("{PK}", pk).replace("{NUM}", num)
        return [s.strip() for s in text.split(";") if s.strip()]

    def create_schema(self, drop=False):
        conn = self.connect()
        try:
            stmts = self.schema_statements()
            if drop:
                names = [s.split()[5] for s in stmts if s.startswith("CREATE TABLE IF NOT EXISTS")]
                for name in reversed(names):
                    conn.execute(f"DROP TABLE IF EXISTS {name}")
            for stmt in stmts:
                conn.execute(stmt)
            conn.commit()
        finally:
            conn.close()


def db():
    """Request-scoped connection (one transaction per request)."""
    if "conn" not in g:
        g.conn = current_app.extensions["db"].connect()
    return g.conn
