"""Timetable (with conflict detection) and attendance."""
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from ..analytics.metrics import REPEATED_ABSENCE_THRESHOLD, attendance_by_student, timetable_conflicts, timetable_slots
from ..db import db
from ..errors import ApiError, forbidden, invalid
from ..permissions import can
from ..scope import (active_year, check_refs, get_owned, student_condition, teacher_class_ids, teacher_id,
                     visible_class_ids, year_from_request)
from ..security import require
from ..services import Schema, audit, body, list_response, notify, patch
from ..util import marks, now, today
from .types import Date, Time

bp = Blueprint("operations", __name__)


class Slot(Schema):
    class_id: int
    subject_id: int
    teacher_id: int
    room_id: int
    day: int = Field(ge=1, le=6)
    start_time: Time
    end_time: Time


@bp.get("/timetable")
@require("timetable:read")
def timetable():
    year = year_from_request()
    role = g.user["role"]
    filters = {k: request.args.get(k, type=int) for k in ("class_id", "teacher_id", "room_id")}
    slots = timetable_slots(year["id"])
    if role == "teacher":
        mine, classes = teacher_id(), teacher_class_ids(year["id"])
        slots_visible = [s for s in slots if s["teacher_id"] == mine or s["class_id"] in classes]
        if not any(filters.values()):
            filters["teacher_id"] = mine
    elif role in ("parent", "student"):
        classes = visible_class_ids(year["id"])
        slots_visible = [s for s in slots if s["class_id"] in classes]
        if filters["class_id"] and filters["class_id"] not in classes:
            raise forbidden("You do not have access to this class")
    else:
        slots_visible = slots
    shown = [s for s in slots_visible if all(v is None or s[k] == v for k, v in filters.items())]
    conflicts = timetable_conflicts(slots) if can(role, "teachers:read") else []
    return {"items": shown, "conflicts": conflicts, "year": year, "filters": filters}


def save_slot(data, year_id, slot_id=None):
    check_refs(data, class_id="classes", subject_id="subjects", teacher_id="teachers", room_id="rooms")
    if data["start_time"] >= data["end_time"]:
        raise invalid("End time must be after the start time", "end_time")
    others = [s for s in timetable_slots(year_id) if s["id"] != slot_id]
    candidate = {**data, "id": slot_id or 0}
    names = {"teacher": "teacher_id", "class": "class_id", "room": "room_id"}
    clashes = [f"{kind} already booked {s['start_time']}-{s['end_time']} ({s['class_name']}, {s['subject']})"
               for s in others if s["day"] == candidate["day"] and s["start_time"] < candidate["end_time"] and candidate["start_time"] < s["end_time"]
               for kind, col in names.items() if s[col] == candidate[col]]
    if clashes and request.args.get("force") != "true":
        raise ApiError(409, "Schedule conflict: " + "; ".join(clashes), extra={"conflicts": clashes})
    return clashes


def flag_conflicts(clashes):
    if clashes:
        from ..services import users_with_role
        notify(users_with_role("school_admin"), "schedule_conflict", "Schedule conflict saved", clashes[0], "/timetable")


@bp.post("/timetable")
@require("timetable:write")
def create_slot():
    data = body(Slot)
    year = year_from_request()
    clashes = save_slot(data, year["id"])
    sid = db().insert("timetables", {**data, "school_id": g.school_id, "academic_year_id": year["id"]})
    flag_conflicts(clashes)
    audit("created timetable slot", "timetable", sid, data)
    return {"id": sid, "conflicts": clashes}, 201


@bp.patch("/timetable/<int:sid>")
@require("timetable:write")
def edit_slot(sid):
    row = get_owned("timetables", sid, "Timetable slot")
    data = patch(Slot, row)
    clashes = save_slot({**{k: row[k] for k in Slot.model_fields}, **data}, row["academic_year_id"], sid)
    db().update("timetables", data, id=sid, school_id=g.school_id)
    flag_conflicts(clashes)
    audit("updated timetable slot", "timetable", sid, data)
    return {"id": sid, "conflicts": clashes}


@bp.delete("/timetable/<int:sid>")
@require("timetable:write")
def delete_slot(sid):
    get_owned("timetables", sid, "Timetable slot")
    db().delete("timetables", id=sid, school_id=g.school_id)
    audit("deleted timetable slot", "timetable", sid)
    return {"ok": True}


# ---------------------------------------------------------------- attendance
Status = Literal["present", "absent", "late", "excused"]


class Mark(Schema):
    student_id: int
    status: Status
    note: str | None = Field(None, max_length=200)


class Register(Schema):
    class_id: int
    date: Date
    records: list[Mark] = Field(min_length=1, max_length=300)


def check_class_access(class_id, year_id):
    get_owned("classes", class_id, "Class")
    if g.user["role"] == "teacher" and class_id not in teacher_class_ids(year_id):
        raise forbidden("This class is not assigned to you")


def roster(class_id, year_id):
    return db().query("""SELECT s.id AS student_id, s.first_name, s.last_name FROM enrollments e JOIN students s ON s.id = e.student_id
        WHERE e.school_id = ? AND e.class_id = ? AND e.academic_year_id = ? AND e.withdrawn_on IS NULL AND s.status = 'active'
        ORDER BY s.last_name, s.first_name""", (g.school_id, class_id, year_id))


@bp.get("/attendance/roster")
@require("attendance:write")
def attendance_roster():
    class_id = request.args.get("class_id", type=int)
    day = request.args.get("date") or today()
    if not class_id:
        raise invalid("Choose a class", "class_id")
    year = active_year()
    check_class_access(class_id, year["id"])
    existing = {r["student_id"]: r for r in db().query(
        "SELECT student_id, status, note FROM attendance WHERE school_id = ? AND class_id = ? AND date = ?", (g.school_id, class_id, day))}
    items = [{**s, "status": existing.get(s["student_id"], {}).get("status"), "note": existing.get(s["student_id"], {}).get("note")}
             for s in roster(class_id, year["id"])]
    return {"items": items, "date": day, "recorded": bool(existing)}


@bp.post("/attendance")
@require("attendance:write")
def record_attendance():
    data = body(Register)
    year = active_year()
    check_class_access(data["class_id"], year["id"])
    day = data["date"]
    if day > today() or not year["start_date"] <= day <= year["end_date"]:
        raise invalid("Choose a school day in the active year that is not in the future", "date")
    allowed = {s["student_id"] for s in roster(data["class_id"], year["id"])}
    parents = {r["id"]: r for r in db().query("""SELECT s.id, s.first_name, p.user_id FROM students s JOIN parents p ON p.id = s.parent_id
                                                 WHERE s.school_id = ?""", (g.school_id,))}
    for rec in data["records"]:
        if rec["student_id"] not in allowed:
            raise invalid("A student in this register does not belong to the class", "records")
        db().execute("""INSERT INTO attendance (school_id, student_id, class_id, academic_year_id, date, status, note, recorded_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (student_id, date) DO UPDATE SET status = excluded.status,
            note = excluded.note, class_id = excluded.class_id, recorded_by = excluded.recorded_by""",
                     (g.school_id, rec["student_id"], data["class_id"], year["id"], day, rec["status"], rec["note"],
                      g.user["id"] if g.user["school_id"] else None))
        child = parents.get(rec["student_id"])
        if rec["status"] == "absent" and child and child["user_id"]:
            notify([child["user_id"]], "absence", f"{child['first_name']} was marked absent", f"Date: {day}", "/attendance",
                   key=f"absence:{rec['student_id']}:{day}")
    audit("recorded attendance", "attendance", data["class_id"], f"{day}: {len(data['records'])} students")
    return {"saved": len(data["records"])}


def date_filters():
    return {"class_id": "a.class_id = ?", "status": "a.status = ?", "student_id": "a.student_id = ?",
            "from": "a.date >= ?", "to": "a.date <= ?"}


@bp.get("/attendance")
@require("attendance:read")
def attendance_records():
    year = year_from_request()
    cond, ids = student_condition("a.student_id")
    return list_response(
        """SELECT a.id, a.date, a.status, a.note, a.student_id, s.first_name || ' ' || s.last_name AS student, c.name AS class_name
           FROM attendance a JOIN students s ON s.id = a.student_id JOIN classes c ON c.id = a.class_id""",
        ["a.school_id = ?", "a.academic_year_id = ?", cond], [g.school_id, year["id"], *ids],
        search=("s.first_name", "s.last_name"), filters=date_filters(),
        sorts={"date": "a.date", "student": "s.last_name", "status": "a.status"}, default_sort="a.date DESC, s.last_name",
        export=("attendance", ["date", "student", "class_name", "status", "note"]))


@bp.get("/attendance/summary")
@require("attendance:read")
def attendance_summary():
    year = year_from_request()
    cond, ids = student_condition()
    where, params = ["s.school_id = ?", cond], [g.school_id, *ids]
    class_id = request.args.get("class_id", type=int)
    if class_id:
        where.append("e.class_id = ?")
        params.append(class_id)
    for word in (request.args.get("q") or "").lower().split()[:4]:
        where.append("(LOWER(s.first_name) LIKE ? OR LOWER(s.last_name) LIKE ?)")
        params += [f"%{word}%"] * 2
    students = db().query(f"""SELECT s.id, s.first_name || ' ' || s.last_name AS student, c.name AS class_name FROM students s
        JOIN enrollments e ON e.student_id = s.id AND e.academic_year_id = ? JOIN classes c ON c.id = e.class_id
        WHERE {' AND '.join(where)} ORDER BY s.last_name, s.id""", [year["id"], *params])
    stats = attendance_by_student(year["id"], student_ids=[s["id"] for s in students],
                                  date_from=request.args.get("from"), date_to=request.args.get("to"))
    rows = [{**s, **stats[s["id"]], "repeated": stats[s["id"]]["absent"] >= REPEATED_ABSENCE_THRESHOLD} for s in students if s["id"] in stats]
    if request.args.get("repeated") == "true":
        rows = [r for r in rows if r["repeated"]]
    sort = request.args.get("sort") or "student"
    key = sort.lstrip("-")
    if key in ("student", "rate", "absent", "late", "present", "excused", "class_name"):
        rows.sort(key=lambda r: r[key], reverse=sort.startswith("-"))
    if request.args.get("format") == "csv":
        from ..services import csv_response
        audit("exported", "attendance-report")
        return csv_response("attendance-report.csv", ["student", "class_name", "present", "absent", "late", "excused", "total", "rate"], rows)
    page = max(request.args.get("page", 1, type=int), 1)
    size = min(max(request.args.get("page_size", 15, type=int), 1), 100)
    return {"items": rows[(page - 1) * size: page * size], "total": len(rows), "page": page, "page_size": size}
