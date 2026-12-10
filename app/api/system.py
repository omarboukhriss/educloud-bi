"""Platform administration, school users, settings, lookups, notifications and audit log."""
from typing import Literal

from flask import Blueprint, g
from pydantic import Field

from ..db import db
from ..errors import forbidden, invalid, not_found
from ..permissions import ROLES, can
from ..scope import active_year, visible_class_ids, visible_student_ids
from ..security import hash_password, require
from ..services import Schema, audit, body, list_response, patch
from ..util import marks, now, today
from .auth import check_strength

bp = Blueprint("system", __name__)

SCHOOL_ROLES = ("school_admin", "director", "teacher", "accountant", "parent", "student")


class School(Schema):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Za-z0-9-]+$")
    address: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=80)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=200)
    logo: str | None = Field(None, max_length=8)
    status: Literal["active", "disabled"] = "active"


class NewUser(Schema):
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=120)
    role: Literal["school_admin", "director", "teacher", "accountant", "parent", "student"]
    password: str = Field(max_length=200)
    phone: str | None = Field(None, max_length=40)
    record_id: int | None = None  # teacher / parent / student record to link


class EditUser(Schema):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = None
    status: Literal["active", "disabled"]
    password: str | None = Field(None, max_length=200)


@bp.get("/schools")
@require("schools:manage", school=False)
def schools():
    return list_response(
        """SELECT s.*, (SELECT COUNT(*) FROM students x WHERE x.school_id = s.id AND x.status = 'active') AS students,
           (SELECT COUNT(*) FROM teachers t WHERE t.school_id = s.id AND t.status = 'active') AS teachers,
           (SELECT COUNT(*) FROM users u WHERE u.school_id = s.id) AS users FROM schools s""",
        [], [], search=("s.name", "s.code", "s.city"), filters={"status": "s.status = ?"},
        sorts={"name": "s.name", "created_at": "s.created_at"}, default_sort="s.name")


@bp.post("/schools")
@require("schools:manage", school=False)
def create_school():
    data = body(School)
    sid = db().insert("schools", {**data, "created_at": now()})
    # A new tenant starts with a current academic year so it is usable immediately.
    y = int(today()[:4]) - (0 if today()[5:] >= "08-01" else 1)
    db().insert("academic_years", {"school_id": sid, "name": f"{y}-{y + 1}", "start_date": f"{y}-09-01",
                                   "end_date": f"{y + 1}-06-30", "is_active": 1})
    audit("created school", "school", sid, data["name"], school_id=sid)
    return {"id": sid}, 201


@bp.patch("/schools/<int:sid>")
@require("schools:manage", school=False)
def edit_school(sid):
    row = db().one("SELECT * FROM schools WHERE id = ?", (sid,))
    if not row:
        raise not_found("School")
    data = patch(School, row)
    db().update("schools", data, id=sid)
    audit("updated school", "school", sid, data, school_id=sid)
    return {"id": sid}


class SchoolSettings(Schema):
    name: str = Field(min_length=2, max_length=120)
    address: str | None = None
    city: str | None = None
    phone: str | None = None
    email: str | None = None
    logo: str | None = Field(None, max_length=8)
    show_rank: int = Field(1, ge=0, le=1)


@bp.get("/school")
@require()
def my_school():
    return db().one("SELECT id, name, code, address, city, phone, email, logo, status, show_rank, created_at FROM schools WHERE id = ?",
                    (g.school_id,))


@bp.patch("/school")
@require("settings:write")
def edit_my_school():
    data = patch(SchoolSettings, my_school.__wrapped__())
    db().update("schools", data, id=g.school_id)
    audit("updated school settings", "school", g.school_id, data)
    return {"id": g.school_id}


@bp.get("/users")
@require("users:manage")
def users():
    return list_response("SELECT id, email, full_name, role, phone, status, last_login_at, created_at FROM users",
                         ["school_id = ?"], [g.school_id], search=("full_name", "email"),
                         filters={"role": "role = ?", "status": "status = ?"},
                         sorts={"name": "full_name", "role": "role", "last_login_at": "last_login_at"}, default_sort="full_name")


@bp.post("/users")
@require("users:manage")
def create_user():
    data = body(NewUser)
    check_strength(data["password"])
    record_id = data.pop("record_id")
    table = {"teacher": "teachers", "parent": "parents", "student": "students"}.get(data["role"])
    if table:
        record = record_id and db().one(f"SELECT id, user_id FROM {table} WHERE school_id = ? AND id = ?", (g.school_id, record_id))
        if not record:
            raise invalid(f"Choose the {data['role']} record this account belongs to", "record_id")
        if record["user_id"]:
            raise invalid("That record already has an account", "record_id")
    password = data.pop("password")
    uid = db().insert("users", {**data, "email": data["email"].lower(), "school_id": g.school_id,
                                "password_hash": hash_password(password), "created_at": now()})
    if table:
        db().update(table, {"user_id": uid}, id=record_id, school_id=g.school_id)
    audit("created user", "user", uid, f"{data['email']} ({data['role']})")
    return {"id": uid}, 201


@bp.patch("/users/<int:uid>")
@require("users:manage")
def edit_user(uid):
    row = db().one("SELECT * FROM users WHERE id = ? AND school_id = ?", (uid, g.school_id))
    if not row:
        raise not_found("User")
    data = patch(EditUser, {**row, "password": None})
    if uid == g.user["id"] and data.get("status") == "disabled":
        raise forbidden("You cannot disable your own account")
    password = data.pop("password", None)
    if password:
        check_strength(password)
        data["password_hash"] = hash_password(password)
    db().update("users", data, id=uid, school_id=g.school_id)
    if password or data.get("status") == "disabled":
        db().delete("sessions", user_id=uid)
    audit("updated user", "user", uid, row["email"])
    return {"id": uid}


@bp.get("/meta")
@require()
def meta():
    """Lookup lists for forms and filters, limited to what the role may see."""
    sid, role = g.school_id, g.user["role"]
    q = db().query
    year = active_year()
    cids = visible_class_ids(year["id"])
    where, params = ("", []) if cids is None else (f" AND id IN ({marks(cids)})", cids)
    classes = q(f"SELECT id, name, level, capacity, room_id FROM classes WHERE school_id = ?{where} ORDER BY level, name", (sid, *params))
    out = {"today": today(), "roles": {r: ROLES[r] for r in SCHOOL_ROLES},
           "years": q("SELECT * FROM academic_years WHERE school_id = ? ORDER BY start_date DESC", (sid,)),
           "active_year_id": year["id"], "classes": classes, "levels": sorted({c["level"] for c in classes}),
           "subjects": q("SELECT id, name, code, coefficient FROM subjects WHERE school_id = ? ORDER BY name", (sid,))}
    ids = visible_student_ids()
    if ids is not None:
        out["students"] = q(f"""SELECT s.id, s.first_name, s.last_name, s.class_id, c.name AS class_name FROM students s
                               LEFT JOIN classes c ON c.id = s.class_id WHERE s.id IN ({marks(ids)}) ORDER BY s.first_name""", ids)
    if can(role, "teachers:read") or role == "accountant":
        out["teachers"] = q("SELECT id, first_name, last_name FROM teachers WHERE school_id = ? AND status = 'active' ORDER BY last_name", (sid,)) if can(role, "teachers:read") else []
        out["rooms"] = q("SELECT id, name, capacity, kind FROM rooms WHERE school_id = ? ORDER BY name", (sid,))
    if can(role, "parents:read"):
        out["parents"] = q("SELECT id, first_name, last_name, user_id FROM parents WHERE school_id = ? ORDER BY last_name", (sid,))
    if role == "teacher":
        out["assignments"] = q("""SELECT a.class_id, a.subject_id, a.teacher_id FROM teacher_assignments a JOIN teachers t ON t.id = a.teacher_id
                                  WHERE a.school_id = ? AND t.user_id = ? AND a.academic_year_id = ?""", (sid, g.user["id"], year["id"]))
    return out


@bp.get("/notifications")
@require(school=False)
def notifications():
    if g.user["school_id"]:
        from ..analytics.alerts import sync_alerts
        g.school_id = g.user["school_id"]
        sync_alerts(g.school_id)
    uid = g.user["id"]
    result = {
        "items": db().query("""SELECT id, type, title, body, link, created_at, read_at FROM notifications WHERE user_id = ?
                              ORDER BY CASE WHEN read_at IS NULL THEN 0 ELSE 1 END, created_at DESC, id DESC LIMIT 40""", (uid,)),
        "unread": db().scalar("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL", (uid,)),
        "unread_messages": db().scalar("SELECT COUNT(*) FROM messages WHERE recipient_id = ? AND read_at IS NULL", (uid,))}
    g.pop("school_id", None)  # a read must not invalidate cached analytics
    return result


@bp.post("/notifications/read")
@require(school=False)
def read_all():
    db().execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", (now(), g.user["id"]))
    return {"ok": True}


@bp.post("/notifications/<int:nid>/read")
@require(school=False)
def read_one(nid):
    if not db().update("notifications", {"read_at": now()}, id=nid, user_id=g.user["id"]):
        raise not_found("Notification")
    return {"ok": True}


AUDIT_SORT = {"created_at": "created_at", "user": "user_name", "action": "action"}


@bp.get("/audit-logs")
@require("audit:read", school=False)
def audit_logs():
    from ..security import resolve_school
    sid = resolve_school(g.user)
    where, params = (["school_id = ?"], [sid]) if sid else ([], [])
    return list_response("SELECT * FROM audit_logs", where, params, search=("user_name", "action", "entity", "details"),
                         filters={"entity": "entity = ?", "role": "role = ?", "from": "created_at >= ?"},
                         sorts=AUDIT_SORT, default_sort="id DESC",
                         export=("audit-log", ["created_at", "user_name", "role", "action", "entity", "entity_id", "details", "ip"]))


@bp.get("/platform/stats")
@require("platform:read", school=False)
def platform_stats():
    s = db().scalar
    return {"schools": s("SELECT COUNT(*) FROM schools"), "active_schools": s("SELECT COUNT(*) FROM schools WHERE status = 'active'"),
            "users": s("SELECT COUNT(*) FROM users"), "students": s("SELECT COUNT(*) FROM students WHERE status = 'active'"),
            "teachers": s("SELECT COUNT(*) FROM teachers WHERE status = 'active'"),
            "by_school": db().query("""SELECT s.name AS label, COUNT(x.id) AS value FROM schools s
                                       LEFT JOIN students x ON x.school_id = s.id AND x.status = 'active' GROUP BY s.id, s.name ORDER BY s.name"""),
            "by_role": db().query("SELECT role AS label, COUNT(*) AS value FROM users GROUP BY role ORDER BY role"),
            "recent": db().query("""SELECT a.created_at, a.user_name, a.action, a.entity, s.name AS school FROM audit_logs a
                                    LEFT JOIN schools s ON s.id = a.school_id ORDER BY a.id DESC LIMIT 12""")}
