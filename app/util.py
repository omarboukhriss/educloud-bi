from datetime import date, datetime, timedelta, timezone

from flask import current_app, has_app_context


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def later(**kw):
    return (datetime.now(timezone.utc) + timedelta(**kw)).strftime("%Y-%m-%d %H:%M:%S")


def today():
    fixed = current_app.config["EC"].TODAY if has_app_context() else None
    return fixed or date.today().isoformat()


def pct(part, whole, digits=1):
    return round(100.0 * part / whole, digits) if whole else None


def r2(value, digits=2):
    return None if value is None else round(float(value), digits)


def marks(items):
    """Placeholders for an IN (...) list; an empty list matches nothing."""
    return ", ".join("?" * len(items)) if items else "NULL"
