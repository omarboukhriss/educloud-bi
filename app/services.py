"""Cross-cutting services: audit log, notifications, validation and list queries."""
import csv
import io
import json

from flask import Response, g, request
from pydantic import BaseModel, ConfigDict

from .db import db
from .errors import ApiError
from .security import client_ip
from .util import marks, now


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def body(model, partial=False):
    """Validate the JSON body. partial=True (PATCH) returns only the fields that were sent."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(422, "A JSON object is required")
    return model.model_validate(data).model_dump(exclude_unset=partial)


def merged(model, row, partial_data):
    """Validate a PATCH against the full model by merging with the stored row."""
    full = {k: row.get(k) for k in model.model_fields}
    full.update(partial_data)
    clean = model.model_validate(full).model_dump()
    return {k: clean[k] for k in partial_data if k in clean}


def patch(model, row):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        raise ApiError(422, "A JSON object with changes is required")
    unknown = set(data) - set(model.model_fields)
    if unknown:
        raise ApiError(422, "Unknown field", {k: "Unknown field" for k in unknown})
    return merged(model, row, data)


def audit(action, entity, entity_id=None, details=None, user=None, school_id=None):
    user = user or g.get("user")
    db().insert("audit_logs", {
        "school_id": school_id if school_id is not None else g.get("school_id", user and user.get("school_id")),
        "user_id": user and user["id"], "user_name": user and user["full_name"], "role": user and user["role"],
        "action": action, "entity": entity, "entity_id": entity_id,
        "details": details if isinstance(details, (str, type(None))) else json.dumps(details),
        "ip": client_ip(), "created_at": now()})


def notify(user_ids, kind, title, text="", link="", key=None, school_id=None):
    school_id = school_id or g.school_id
    for uid in {u for u in user_ids if u}:
        db().execute("""INSERT INTO notifications (school_id, user_id, type, title, body, link, dedupe_key, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (user_id, dedupe_key) DO NOTHING""",
                     (school_id, uid, kind, title, text, link, key, now()))


def users_with_role(*roles, school_id=None):
    rows = db().query(f"SELECT id FROM users WHERE school_id = ? AND status = 'active' AND role IN ({marks(roles)})",
                      (school_id or g.school_id, *roles))
    return [r["id"] for r in rows]


def list_response(select, where, params, *, search=(), filters=None, sorts=None, default_sort="id", export=None, group=""):
    """Shared search / filter / sort / pagination / CSV export for every list endpoint.
    `filters` maps query-string keys to SQL expressions; `sorts` maps keys to ORDER BY columns."""
    where, params = list(where), list(params)
    q = (request.args.get("q") or "").strip()[:100]
    if q and search:
        for word in q.split()[:4]:
            where.append("(" + " OR ".join(f"LOWER(CAST({c} AS TEXT)) LIKE ?" for c in search) + ")")
            params += [f"%{word.lower()}%"] * len(search)
    for key, expr in (filters or {}).items():
        value = request.args.get(key)
        if value not in (None, ""):
            where.append(expr)
            if "?" in expr:
                params.append(int(value) if value.lstrip("-").isdigit() and key.endswith("_id") else value)
    sorts = sorts or {}
    sort = request.args.get("sort", "")
    desc = sort.startswith("-")
    column = sorts.get(sort.lstrip("-"))
    order = f"{column} {'DESC' if desc else 'ASC'}" if column else default_sort
    sql = f"{select} WHERE {' AND '.join(where) or '1 = 1'} {group}"
    if export and request.args.get("format") == "csv":
        rows = db().query(f"{sql} ORDER BY {order} LIMIT 10000", params)
        audit("exported", export[0])
        return csv_response(f"{export[0]}.csv", export[1], rows)
    page = max(request.args.get("page", 1, type=int), 1)
    size = min(max(request.args.get("page_size", 15, type=int), 1), 500)
    total = db().scalar(f"SELECT COUNT(*) FROM ({sql}) AS counted", params)
    rows = db().query(f"{sql} ORDER BY {order} LIMIT ? OFFSET ?", [*params, size, (page - 1) * size])
    return {"items": rows, "total": total, "page": page, "page_size": size}


def csv_safe(value):
    """Prevent spreadsheet formula injection in exported files."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def csv_response(filename, columns, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([csv_safe(row.get(c)) for c in columns])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
