"""Students, teachers and parents."""
import csv
import io
import json
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field, ValidationError

from ..analytics.averages import grade_sums, student_averages
from ..analytics.metrics import WORKLOAD_SQL, attendance_by_student
from ..analytics.risk import compute_risks
from ..db import db
from ..errors import ApiError, invalid
from ..permissions import can
from ..scope import active_year, check_refs, get_owned, get_student, student_condition, year_from_request
from ..security import require
from ..services import Schema, audit, body, list_response, patch
from ..util import now, today
from .finance import invoices_view
from .types import Date, Email, Name

bp = Blueprint("people", __name__)


class Student(Schema):
    first_name: Name
    last_name: Name
    date_of_birth: Date
    gender: Literal["F", "M"]
    address: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=80)
    class_id: int | None = None
    parent_id: int | None = None
    enrollment_date: Date
    status: Literal["active", "inactive", "withdrawn", "graduated"] = "active"


def check_student(data):
    check_refs(data, class_id="classes", parent_id="parents")
    if data.get("date_of_birth") and data["date_of_birth"] >= today():
        raise invalid("Date of birth must be in the past", "date_of_birth")


def sync_enrollment(student_id):
    """Keep the active-year enrolment (the historical fact table) consistent with the student record."""
    s = get_owned("students", student_id, "Student")
    year = active_year()
    row = db().one("SELECT * FROM enrollments WHERE student_id = ? AND academic_year_id = ?", (student_id, year["id"]))
    left = s["status"] in ("withdrawn", "inactive")
    if row:
        db().update("enrollments", {"class_id": s["class_id"] or row["class_id"],
                                    "withdrawn_on": (row["withdrawn_on"] or today()) if left else None}, id=row["id"])
    elif s["class_id"] and not left:
        db().insert("enrollments", {"school_id": g.school_id, "student_id": student_id, "class_id": s["class_id"],
                                    "academic_year_id": year["id"], "enrolled_on": max(s["enrollment_date"], year["start_date"])})


STUDENT_SELECT = """SELECT s.id, s.first_name, s.last_name, s.gender, s.date_of_birth, s.city, s.enrollment_date, s.status,
  s.class_id, s.parent_id, s.address, c.name AS class_name, c.level, p.first_name || ' ' || p.last_name AS parent_name
  FROM students s LEFT JOIN classes c ON c.id = s.class_id LEFT JOIN parents p ON p.id = s.parent_id"""


@bp.get("/students")
@require("students:read")
def students():
    cond, ids = student_condition()
    return list_response(
        STUDENT_SELECT, ["s.school_id = ?", cond], [g.school_id, *ids],
        search=("s.first_name", "s.last_name"),
        filters={"class_id": "s.class_id = ?", "level": "c.level = ?", "status": "s.status = ?",
                 "gender": "s.gender = ?", "parent_id": "s.parent_id = ?"},
        sorts={"name": "s.last_name", "class": "c.name", "enrollment_date": "s.enrollment_date", "status": "s.status"},
        default_sort="s.last_name, s.first_name, s.id",
        export=("students", ["id", "first_name", "last_name", "gender", "date_of_birth", "class_name", "level",
                             "parent_name", "city", "address", "enrollment_date", "status"]))


@bp.get("/students/<int:sid>")
@require("students:read")
def student_profile(sid):
    get_student(sid)
    role = g.user["role"]
    year = year_from_request()
    out = {"student": db().one(STUDENT_SELECT + " WHERE s.school_id = ? AND s.id = ?", (g.school_id, sid)), "year": year}
    s = out["student"]
    if s["parent_id"]:
        out["parent"] = db().one("SELECT id, first_name, last_name, email, phone FROM parents WHERE id = ?", (s["parent_id"],))
    out["history"] = db().query("""SELECT y.name AS year, c.name AS class_name, e.enrolled_on, e.withdrawn_on FROM enrollments e
        JOIN academic_years y ON y.id = e.academic_year_id JOIN classes c ON c.id = e.class_id
        WHERE e.school_id = ? AND e.student_id = ? ORDER BY y.start_date DESC""", (g.school_id, sid))
    if can(role, "attendance:read"):
        out["attendance"] = attendance_by_student(year["id"], student_ids=[sid]).get(sid)
        out["recent_attendance"] = db().query("""SELECT date, status, note FROM attendance WHERE school_id = ? AND student_id = ?
            AND academic_year_id = ? AND status <> 'present' ORDER BY date DESC LIMIT 15""", (g.school_id, sid, year["id"]))
    if can(role, "grades:read"):
        avg = student_averages(grade_sums(year["id"], student_ids=[sid])).get(sid)
        names = {r["id"]: r["name"] for r in db().query("SELECT id, name FROM subjects WHERE school_id = ?", (g.school_id,))}
        out["grades"] = avg and {"general": avg["general"], "terms": avg["terms"],
                                 "subjects": sorted(({"subject": names[k], "average": v} for k, v in avg["subjects"].items()), key=lambda x: x["subject"])}
        out["recent_grades"] = db().query("""SELECT e.date, sj.name AS subject, e.title, g.score, e.coefficient, e.term FROM grades g
            JOIN evaluations e ON e.id = g.evaluation_id JOIN subjects sj ON sj.id = e.subject_id
            WHERE g.school_id = ? AND g.student_id = ? AND e.academic_year_id = ? ORDER BY e.date DESC, e.id DESC LIMIT 30""",
                                          (g.school_id, sid, year["id"]))
    if can(role, "finance:read"):
        sql, params = invoices_view()
        out["invoices"] = db().query(f"{sql} WHERE v.student_id = ? ORDER BY v.due_date DESC", [*params, sid])
    if can(role, "reportcards:read"):
        extra = " AND r.published = 1" if role in ("parent", "student") else ""
        out["report_cards"] = db().query(f"""SELECT r.academic_year_id, r.term, r.published, y.name AS year FROM report_cards r
            JOIN academic_years y ON y.id = r.academic_year_id WHERE r.school_id = ? AND r.student_id = ?{extra}
            ORDER BY y.start_date DESC, r.term DESC""", (g.school_id, sid))
    if can(role, "risk:read"):
        out["risk"] = next(iter(compute_risks(year, student_ids=[sid])), None)
    return out


@bp.post("/students")
@require("students:write")
def create_student():
    data = body(Student)
    check_student(data)
    sid = db().insert("students", {**data, "school_id": g.school_id})
    sync_enrollment(sid)
    audit("created student", "student", sid, f"{data['first_name']} {data['last_name']}")
    return {"id": sid}, 201


@bp.patch("/students/<int:sid>")
@require("students:write")
def edit_student(sid):
    row = get_owned("students", sid, "Student")
    data = patch(Student, row)
    check_student(data)
    db().update("students", data, id=sid, school_id=g.school_id)
    sync_enrollment(sid)
    audit("updated student", "student", sid, data)
    return {"id": sid}


@bp.delete("/students/<int:sid>")
@require("students:write")
def deactivate_student(sid):
    row = get_owned("students", sid, "Student")
    db().update("students", {"status": "inactive"}, id=sid, school_id=g.school_id)
    if row["user_id"]:
        db().update("users", {"status": "disabled"}, id=row["user_id"], school_id=g.school_id)
        db().delete("sessions", user_id=row["user_id"])
    sync_enrollment(sid)
    audit("deactivated student", "student", sid, f"{row['first_name']} {row['last_name']}")
    return {"id": sid}


class Import(Schema):
    csv: str = Field(min_length=10, max_length=500_000)


@bp.post("/students/import")
@require("students:write")
def import_students():
    """All-or-nothing import. Columns: first_name,last_name,date_of_birth,gender[,class_name,city,address]."""
    reader = csv.DictReader(io.StringIO(body(Import)["csv"].lstrip("﻿")))
    required = {"first_name", "last_name", "date_of_birth", "gender"}
    if not required <= set(reader.fieldnames or []):
        raise invalid("The first line must contain: " + ", ".join(sorted(required)), "csv")
    classes = {c["name"].lower(): c["id"] for c in db().query("SELECT id, name FROM classes WHERE school_id = ?", (g.school_id,))}
    rows, errors = [], []
    for line, raw in enumerate(reader, start=2):
        if line > 1001:
            raise invalid("Import at most 1000 students at a time", "csv")
        name = (raw.get("class_name") or "").strip()
        if name and name.lower() not in classes:
            errors.append(f"Line {line}: unknown class '{name}'")
            continue
        try:
            data = Student.model_validate({
                **{k: raw.get(k) for k in required}, "city": raw.get("city") or None, "address": raw.get("address") or None,
                "class_id": classes.get(name.lower()), "enrollment_date": raw.get("enrollment_date") or today()}).model_dump()
            check_student(data)
            rows.append(data)
        except ValidationError as e:
            errors.append(f"Line {line}: " + "; ".join(f"{x['loc'][0]} {x['msg']}" for x in e.errors()))
        except ApiError as e:
            errors.append(f"Line {line}: {e.message}")
    if errors or not rows:
        raise ApiError(422, "Nothing was imported. " + (" | ".join(errors[:8]) or "The file has no rows."))
    for data in rows:
        sync_enrollment(db().insert("students", {**data, "school_id": g.school_id}))
    audit("imported students", "student", details=f"{len(rows)} rows")
    return {"imported": len(rows)}, 201


# ---------------------------------------------------------------- teachers
class Teacher(Schema):
    first_name: Name
    last_name: Name
    email: Email | None = None
    phone: str | None = Field(None, max_length=40)
    hire_date: Date | None = None
    target_hours: float = Field(18, gt=0, le=40)
    status: Literal["active", "inactive"] = "active"
    subject_ids: list[int] = []


def set_subjects(tid, ids):
    db().delete("teacher_subjects", teacher_id=tid, school_id=g.school_id)
    for sid in set(ids):
        check_refs({"subject_ids": sid}, subject_ids="subjects")
        db().execute("INSERT INTO teacher_subjects (school_id, teacher_id, subject_id) VALUES (?, ?, ?)", (g.school_id, tid, sid))


def teacher_subject_map():
    out = {}
    for r in db().query("""SELECT ts.teacher_id, s.id, s.name FROM teacher_subjects ts JOIN subjects s ON s.id = ts.subject_id
                           WHERE ts.school_id = ? ORDER BY s.name""", (g.school_id,)):
        out.setdefault(r["teacher_id"], []).append({"id": r["id"], "name": r["name"]})
    return out


@bp.get("/teachers")
@require("teachers:read")
def teachers():
    year = year_from_request()
    where, params = ["1 = 1"], [year["id"], g.school_id]
    subject = request.args.get("subject_id", type=int)
    if subject:
        where.append("t.id IN (SELECT teacher_id FROM teacher_subjects WHERE school_id = ? AND subject_id = ?)")
        params += [g.school_id, subject]
    result = list_response(
        f"SELECT * FROM ({WORKLOAD_SQL}) AS t", where, params, search=("t.first_name", "t.last_name", "t.email"),
        filters={"workload": "t.workload = ?", "status": "t.status = ?"},
        sorts={"name": "t.last_name", "hours": "t.hours", "absences": "t.absences"}, default_sort="t.last_name, t.id",
        export=("teachers", ["id", "first_name", "last_name", "email", "phone", "hours", "target_hours", "workload", "classes", "absences", "status"]))
    if isinstance(result, dict):
        subjects = teacher_subject_map()
        for t in result["items"]:
            t["subjects"] = subjects.get(t["id"], [])
    return result


@bp.get("/teachers/<int:tid>")
@require("teachers:read")
def teacher_profile(tid):
    get_owned("teachers", tid, "Teacher")
    year = year_from_request()
    t = db().one(f"SELECT * FROM ({WORKLOAD_SQL}) AS t WHERE t.id = ?", (year["id"], g.school_id, tid))
    return {
        "teacher": t, "year": year, "subjects": teacher_subject_map().get(tid, []),
        "assignments": db().query("""SELECT a.id, c.id AS class_id, c.name AS class_name, s.name AS subject, COALESCE(cs.weekly_hours, 0) AS weekly_hours
            FROM teacher_assignments a JOIN classes c ON c.id = a.class_id JOIN subjects s ON s.id = a.subject_id
            LEFT JOIN class_subjects cs ON cs.class_id = a.class_id AND cs.subject_id = a.subject_id
            WHERE a.school_id = ? AND a.teacher_id = ? AND a.academic_year_id = ? ORDER BY c.name, s.name""", (g.school_id, tid, year["id"])),
        "absences": db().query("""SELECT x.id, x.date, x.reason, x.replacement_teacher_id, r.first_name || ' ' || r.last_name AS replacement
            FROM teacher_absences x LEFT JOIN teachers r ON r.id = x.replacement_teacher_id
            WHERE x.school_id = ? AND x.teacher_id = ? ORDER BY x.date DESC""", (g.school_id, tid))}


@bp.post("/teachers")
@require("teachers:write")
def create_teacher():
    data = body(Teacher)
    subjects = data.pop("subject_ids")
    tid = db().insert("teachers", {**data, "school_id": g.school_id})
    set_subjects(tid, subjects)
    audit("created teacher", "teacher", tid, f"{data['first_name']} {data['last_name']}")
    return {"id": tid}, 201


@bp.patch("/teachers/<int:tid>")
@require("teachers:write")
def edit_teacher(tid):
    row = get_owned("teachers", tid, "Teacher")
    row["subject_ids"] = [s["id"] for s in teacher_subject_map().get(tid, [])]
    data = patch(Teacher, row)
    subjects = data.pop("subject_ids", None)
    db().update("teachers", data, id=tid, school_id=g.school_id)
    if subjects is not None:
        set_subjects(tid, subjects)
    audit("updated teacher", "teacher", tid, data)
    return {"id": tid}


class Absence(Schema):
    date: Date
    reason: str | None = Field(None, max_length=200)
    replacement_teacher_id: int | None = None


@bp.post("/teachers/<int:tid>/absences")
@require("teachers:write")
def add_absence(tid):
    get_owned("teachers", tid, "Teacher")
    data = body(Absence)
    check_refs(data, replacement_teacher_id="teachers")
    if data["replacement_teacher_id"] == tid:
        raise invalid("A teacher cannot replace themselves", "replacement_teacher_id")
    aid = db().insert("teacher_absences", {**data, "school_id": g.school_id, "teacher_id": tid})
    audit("recorded teacher absence", "teacher", tid, data)
    return {"id": aid}, 201


@bp.delete("/teacher-absences/<int:aid>")
@require("teachers:write")
def delete_absence(aid):
    get_owned("teacher_absences", aid, "Absence")
    db().delete("teacher_absences", id=aid, school_id=g.school_id)
    audit("deleted teacher absence", "teacher", aid)
    return {"ok": True}


# ---------------------------------------------------------------- parents
class Parent(Schema):
    first_name: Name
    last_name: Name
    email: Email | None = None
    phone: str | None = Field(None, max_length=40)
    address: str | None = Field(None, max_length=200)
    occupation: str | None = Field(None, max_length=100)


@bp.get("/parents")
@require("parents:read")
def parents():
    result = list_response(
        """SELECT p.*, (SELECT COUNT(*) FROM students s WHERE s.parent_id = p.id) AS children FROM parents p""",
        ["p.school_id = ?"], [g.school_id], search=("p.first_name", "p.last_name", "p.email"),
        sorts={"name": "p.last_name", "children": "children"}, default_sort="p.last_name, p.id",
        export=("parents", ["id", "first_name", "last_name", "email", "phone", "children"]))
    return result


@bp.post("/parents")
@require("parents:write")
def create_parent():
    data = body(Parent)
    pid = db().insert("parents", {**data, "school_id": g.school_id})
    audit("created parent", "parent", pid, f"{data['first_name']} {data['last_name']}")
    return {"id": pid}, 201


@bp.patch("/parents/<int:pid>")
@require("parents:write")
def edit_parent(pid):
    data = patch(Parent, get_owned("parents", pid, "Parent"))
    db().update("parents", data, id=pid, school_id=g.school_id)
    audit("updated parent", "parent", pid, data)
    return {"id": pid}


@bp.delete("/parents/<int:pid>")
@require("parents:write")
def delete_parent(pid):
    get_owned("parents", pid, "Parent")
    db().delete("parents", id=pid, school_id=g.school_id)
    audit("deleted parent", "parent", pid)
    return {"ok": True}
