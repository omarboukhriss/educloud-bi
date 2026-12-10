"""Messages (including parent requests and complaints) and announcements."""
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from ..db import db
from ..errors import forbidden, invalid, not_found
from ..permissions import can
from ..scope import check_refs, get_owned, teacher_class_ids, visible_class_ids
from ..security import require
from ..services import Schema, audit, body, list_response, notify
from ..util import marks, now
from .types import Name

bp = Blueprint("communication", __name__)

STAFF = ("school_admin", "director", "teacher", "accountant")


def require_member():
    if not g.user["school_id"]:
        raise forbidden("Messaging belongs to school accounts. Sign in with a school user.")


def allowed_recipients():
    """Who the current user may write to (checked again server-side on send)."""
    role, sid, uid = g.user["role"], g.school_id, g.user["id"]
    base = "SELECT DISTINCT u.id, u.full_name, u.role FROM users u"
    if role in ("school_admin", "director"):
        where, params = "u.role <> 'student'", []
    elif role == "accountant":
        where, params = "u.role IN ('parent','school_admin','director')", []
    elif role == "teacher":
        classes = teacher_class_ids()
        where = f"""(u.role IN ('school_admin','director','teacher') OR u.id IN (SELECT p.user_id FROM parents p JOIN students s ON s.parent_id = p.id
                    WHERE s.class_id IN ({marks(classes)}) AND p.user_id IS NOT NULL))"""
        params = classes
    else:  # parent
        classes = visible_class_ids()
        where = f"""(u.role IN ('school_admin','director','accountant') OR u.id IN (SELECT t.user_id FROM teachers t
                    JOIN teacher_assignments a ON a.teacher_id = t.id JOIN academic_years y ON y.id = a.academic_year_id AND y.is_active = 1
                    WHERE a.class_id IN ({marks(classes)}) AND t.user_id IS NOT NULL))"""
        params = classes
    return db().query(f"{base} WHERE u.school_id = ? AND u.status = 'active' AND u.id <> ? AND {where} ORDER BY u.full_name",
                      [sid, uid, *params])


@bp.get("/messages/recipients")
@require("messages:use")
def recipients():
    require_member()
    return {"items": allowed_recipients()}


@bp.get("/messages")
@require("messages:use")
def messages():
    require_member()
    box = request.args.get("box", "inbox")
    column = "m.sender_id" if box == "sent" else "m.recipient_id"
    return list_response(
        """SELECT m.id, m.kind, m.subject, m.body, m.created_at, m.read_at, m.resolved, m.sender_id, m.recipient_id,
           s.full_name AS sender, s.role AS sender_role, r.full_name AS recipient FROM messages m
           JOIN users s ON s.id = m.sender_id JOIN users r ON r.id = m.recipient_id""",
        ["m.school_id = ?", f"{column} = ?"], [g.school_id, g.user["id"]], search=("m.subject", "m.body", "s.full_name", "r.full_name"),
        filters={"kind": "m.kind = ?"}, sorts={"created_at": "m.created_at", "subject": "m.subject"}, default_sort="m.created_at DESC, m.id DESC")


class Message(Schema):
    recipient_id: int
    subject: Name
    body: str = Field(min_length=1, max_length=4000)
    kind: Literal["message", "request", "complaint"] = "message"
    reply_to: int | None = None


@bp.post("/messages")
@require("messages:use")
def send_message():
    require_member()
    data = body(Message)
    allowed = {r["id"] for r in allowed_recipients()}
    if data["reply_to"]:
        original = db().one("SELECT sender_id FROM messages WHERE id = ? AND school_id = ? AND recipient_id = ?",
                            (data["reply_to"], g.school_id, g.user["id"]))
        if not original:
            raise not_found("Original message")
        allowed.add(original["sender_id"])
    if data["recipient_id"] not in allowed:
        raise forbidden("You cannot send a message to this person")
    if data["kind"] != "message" and g.user["role"] != "parent":
        raise invalid("Only parents file requests and complaints", "kind")
    mid = db().insert("messages", {**data, "school_id": g.school_id, "sender_id": g.user["id"], "created_at": now()})
    notify([data["recipient_id"]], "message", f"New {data['kind']} from {g.user['full_name']}", data["subject"], "/messages", key=f"msg:{mid}")
    audit("sent message", "message", mid, data["subject"])
    return {"id": mid}, 201


def own_message(mid):
    row = db().one("SELECT * FROM messages WHERE id = ? AND school_id = ? AND (recipient_id = ? OR sender_id = ?)",
                   (mid, g.school_id, g.user["id"], g.user["id"]))
    if not row:
        raise not_found("Message")
    return row


@bp.post("/messages/<int:mid>/read")
@require("messages:use")
def mark_read(mid):
    row = own_message(mid)
    if row["recipient_id"] == g.user["id"] and not row["read_at"]:
        db().update("messages", {"read_at": now()}, id=mid)
        db().execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND dedupe_key = ? AND read_at IS NULL",
                     (now(), g.user["id"], f"msg:{mid}"))
    return {"ok": True}


@bp.post("/messages/<int:mid>/resolve")
@require("messages:use")
def resolve(mid):
    row = own_message(mid)
    if g.user["role"] not in STAFF or row["recipient_id"] != g.user["id"] or row["kind"] == "message":
        raise forbidden()
    db().update("messages", {"resolved": 1, "read_at": row["read_at"] or now()}, id=mid)
    audit("resolved " + row["kind"], "message", mid, row["subject"])
    return {"ok": True}


def announcement_scope():
    role = g.user["role"]
    audience = {"parent": "parents", "student": "students", "teacher": "teachers"}.get(role)
    if not audience:
        return "1 = 1", []
    classes = visible_class_ids() or []
    return (f"a.audience IN ('all', ?) AND (a.class_id IS NULL OR a.class_id IN ({marks(classes)}))", [audience, *classes])


@bp.get("/announcements")
@require("announcements:read")
def announcements():
    cond, params = announcement_scope()
    return list_response(
        """SELECT a.id, a.title, a.body, a.audience, a.class_id, a.created_at, u.full_name AS author, c.name AS class_name,
           (SELECT r.read_at FROM announcement_reads r WHERE r.announcement_id = a.id AND r.user_id = ?) AS read_at,
           (SELECT COUNT(*) FROM announcement_reads r WHERE r.announcement_id = a.id) AS readers
           FROM announcements a LEFT JOIN users u ON u.id = a.author_id LEFT JOIN classes c ON c.id = a.class_id""",
        ["a.school_id = ?", cond], [g.user["id"], g.school_id, *params], search=("a.title", "a.body"),
        filters={"audience": "a.audience = ?"}, sorts={"created_at": "a.created_at", "title": "a.title"}, default_sort="a.created_at DESC, a.id DESC")


class Announcement(Schema):
    title: Name
    body: str = Field(min_length=1, max_length=4000)
    audience: Literal["all", "parents", "students", "teachers"]
    class_id: int | None = None


@bp.post("/announcements")
@require("announcements:write")
def create_announcement():
    data = body(Announcement)
    check_refs(data, class_id="classes")
    aid = db().insert("announcements", {**data, "school_id": g.school_id, "created_at": now(),
                                        "author_id": g.user["id"] if g.user["school_id"] else None})
    roles = {"all": ["parent", "student", "teacher", "director", "accountant"], "parents": ["parent"], "students": ["student"], "teachers": ["teacher"]}[data["audience"]]
    where, params = "", []
    if data["class_id"]:
        where = """ AND (u.id IN (SELECT user_id FROM students WHERE class_id = ? AND user_id IS NOT NULL)
                   OR u.id IN (SELECT p.user_id FROM parents p JOIN students s ON s.parent_id = p.id WHERE s.class_id = ? AND p.user_id IS NOT NULL)
                   OR u.id IN (SELECT t.user_id FROM teachers t JOIN teacher_assignments a ON a.teacher_id = t.id WHERE a.class_id = ? AND t.user_id IS NOT NULL))"""
        params = [data["class_id"]] * 3
    users = db().query(f"SELECT u.id FROM users u WHERE u.school_id = ? AND u.status = 'active' AND u.role IN ({marks(roles)}){where}",
                       [g.school_id, *roles, *params])
    notify([u["id"] for u in users], "announcement", f"Announcement: {data['title']}", data["body"][:140], "/announcements", key=f"ann:{aid}")
    audit("published announcement", "announcement", aid, data["title"])
    return {"id": aid}, 201


@bp.post("/announcements/<int:aid>/read")
@require("announcements:read")
def read_announcement(aid):
    cond, params = announcement_scope()
    if not db().one(f"SELECT a.id FROM announcements a WHERE a.school_id = ? AND a.id = ? AND {cond}", [g.school_id, aid, *params]):
        raise not_found("Announcement")
    if g.user["school_id"]:
        db().execute("""INSERT INTO announcement_reads (school_id, announcement_id, user_id, read_at) VALUES (?, ?, ?, ?)
                        ON CONFLICT (announcement_id, user_id) DO NOTHING""", (g.school_id, aid, g.user["id"], now()))
        db().execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND dedupe_key = ? AND read_at IS NULL", (now(), g.user["id"], f"ann:{aid}"))
    return {"ok": True}


@bp.delete("/announcements/<int:aid>")
@require("announcements:write")
def delete_announcement(aid):
    row = get_owned("announcements", aid, "Announcement")
    db().delete("announcements", id=aid, school_id=g.school_id)
    audit("deleted announcement", "announcement", aid, row["title"])
    return {"ok": True}
