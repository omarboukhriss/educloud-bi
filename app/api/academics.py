"""Academic years, classes, rooms, subjects and teaching assignments."""
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from ..analytics.metrics import class_occupancy
from ..db import db
from ..errors import forbidden, invalid
from ..permissions import can
from ..scope import check_refs, get_owned, student_condition, visible_class_ids, year_from_request
from ..security import require
from ..services import Schema, audit, body, list_response, patch
from ..util import marks
from .types import Date, Name

bp = Blueprint("academics", __name__)


class Year(Schema):
    name: str = Field(min_length=4, max_length=20)
    start_date: Date
    end_date: Date


class Activate(Schema):
    carry_over: bool = False


@bp.get("/academic-years")
@require()
def years():
    return {"items": db().query("""SELECT y.*, (SELECT COUNT(*) FROM enrollments e WHERE e.academic_year_id = y.id) AS enrollments
                                   FROM academic_years y WHERE y.school_id = ? ORDER BY y.start_date DESC""", (g.school_id,))}


@bp.post("/academic-years")
@require("years:write")
def create_year():
    data = body(Year)
    if data["end_date"] <= data["start_date"]:
        raise invalid("The end date must be after the start date", "end_date")
    yid = db().insert("academic_years", {**data, "school_id": g.school_id})
    audit("created academic year", "academic_year", yid, data["name"])
    return {"id": yid}, 201


class YearPatch(Schema):
    closed_terms: int = Field(ge=0, le=3)


@bp.patch("/academic-years/<int:yid>")
@require("years:write")
def edit_year(yid):
    data = patch(YearPatch, get_owned("academic_years", yid, "Academic year"))
    db().update("academic_years", data, id=yid, school_id=g.school_id)
    audit("updated academic year", "academic_year", yid, data)
    return {"id": yid}


@bp.post("/academic-years/<int:yid>/activate")
@require("years:write")
def activate_year(yid):
    year = get_owned("academic_years", yid, "Academic year")
    data = body(Activate)
    db().update("academic_years", {"is_active": 0}, school_id=g.school_id)
    db().update("academic_years", {"is_active": 1}, id=yid, school_id=g.school_id)
    if data["carry_over"]:
        db().execute("""INSERT INTO enrollments (school_id, student_id, class_id, academic_year_id, enrolled_on)
            SELECT school_id, id, class_id, ?, ? FROM students s WHERE school_id = ? AND status = 'active' AND class_id IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM enrollments e WHERE e.student_id = s.id AND e.academic_year_id = ?)""",
                     (yid, year["start_date"], g.school_id, yid))
    # A student's current class always mirrors the active year's enrolment.
    db().execute("""UPDATE students SET class_id = (SELECT e.class_id FROM enrollments e WHERE e.student_id = students.id
                    AND e.academic_year_id = ?) WHERE school_id = ?""", (yid, g.school_id))
    audit("activated academic year", "academic_year", yid, year["name"])
    return {"id": yid}


class ClassRoom(Schema):
    name: Name
    level: Name
    capacity: int = Field(ge=1, le=200)
    room_id: int | None = None
    homeroom_teacher_id: int | None = None


@bp.get("/classes")
@require("classes:read")
def classes():
    year = year_from_request()
    cids = visible_class_ids(year["id"])
    rows = class_occupancy(year["id"], class_ids=cids)
    q = (request.args.get("q") or "").lower()
    rows = [r for r in rows if q in r["name"].lower()
            and request.args.get("level") in (None, "", r["level"]) and request.args.get("status") in (None, "", r["status"])]
    sort = request.args.get("sort") or "name"
    key = sort.lstrip("-")
    if key in ("name", "level", "capacity", "students", "occupancy"):
        rows.sort(key=lambda r: r[key] or 0, reverse=sort.startswith("-"))
    page = max(request.args.get("page", 1, type=int), 1)
    size = min(max(request.args.get("page_size", 15, type=int), 1), 100)
    return {"items": rows[(page - 1) * size: page * size], "total": len(rows), "page": page, "page_size": size}


@bp.get("/classes/<int:cid>")
@require("classes:read")
def class_detail(cid):
    get_owned("classes", cid, "Class")
    year = year_from_request()
    cids = visible_class_ids(year["id"])
    if cids is not None and cid not in cids:
        raise forbidden("This class is not assigned to you")
    out = {"class": class_occupancy(year["id"], class_ids=[cid])[0], "year": year}
    cond, ids = student_condition()
    out["students"] = db().query(f"""SELECT s.id, s.first_name, s.last_name, s.gender, s.status FROM enrollments e JOIN students s ON s.id = e.student_id
        WHERE e.school_id = ? AND e.class_id = ? AND e.academic_year_id = ? AND e.withdrawn_on IS NULL AND {cond} ORDER BY s.last_name""",
                                 (g.school_id, cid, year["id"], *ids))
    out["subjects"] = db().query("""SELECT cs.subject_id, s.name AS subject, cs.weekly_hours, a.teacher_id,
        t.first_name || ' ' || t.last_name AS teacher FROM class_subjects cs JOIN subjects s ON s.id = cs.subject_id
        LEFT JOIN teacher_assignments a ON a.class_id = cs.class_id AND a.subject_id = cs.subject_id AND a.academic_year_id = ?
        LEFT JOIN teachers t ON t.id = a.teacher_id WHERE cs.school_id = ? AND cs.class_id = ? ORDER BY s.name""",
                                 (year["id"], g.school_id, cid))
    return out


@bp.post("/classes")
@require("classes:write")
def create_class():
    data = body(ClassRoom)
    check_refs(data, room_id="rooms", homeroom_teacher_id="teachers")
    cid = db().insert("classes", {**data, "school_id": g.school_id})
    audit("created class", "class", cid, data["name"])
    return {"id": cid}, 201


@bp.patch("/classes/<int:cid>")
@require("classes:write")
def edit_class(cid):
    data = patch(ClassRoom, get_owned("classes", cid, "Class"))
    check_refs(data, room_id="rooms", homeroom_teacher_id="teachers")
    db().update("classes", data, id=cid, school_id=g.school_id)
    audit("updated class", "class", cid, data)
    return {"id": cid}


@bp.delete("/classes/<int:cid>")
@require("classes:write")
def delete_class(cid):
    row = get_owned("classes", cid, "Class")
    db().delete("classes", id=cid, school_id=g.school_id)  # refused (409) while students or records use it
    audit("deleted class", "class", cid, row["name"])
    return {"ok": True}


class Assign(Schema):
    student_ids: list[int] = Field(min_length=1, max_length=200)


@bp.post("/classes/<int:cid>/students")
@require("classes:write")
def assign_students(cid):
    from .people import sync_enrollment
    get_owned("classes", cid, "Class")
    ids = body(Assign)["student_ids"]
    for sid in ids:
        get_owned("students", sid, "Student")
        db().update("students", {"class_id": cid, "status": "active"}, id=sid, school_id=g.school_id)
        sync_enrollment(sid)
    audit("assigned students to class", "class", cid, f"{len(ids)} students")
    return {"assigned": len(ids)}


class ClassSubject(Schema):
    subject_id: int
    weekly_hours: float = Field(gt=0, le=20)
    teacher_id: int | None = None


@bp.put("/classes/<int:cid>/subjects")
@require("classes:write")
def set_class_subject(cid):
    get_owned("classes", cid, "Class")
    data = body(ClassSubject)
    check_refs(data, subject_id="subjects", teacher_id="teachers")
    year = year_from_request()
    db().execute("""INSERT INTO class_subjects (school_id, class_id, subject_id, weekly_hours) VALUES (?, ?, ?, ?)
        ON CONFLICT (class_id, subject_id) DO UPDATE SET weekly_hours = excluded.weekly_hours""",
                 (g.school_id, cid, data["subject_id"], data["weekly_hours"]))
    db().delete("teacher_assignments", school_id=g.school_id, class_id=cid, subject_id=data["subject_id"], academic_year_id=year["id"])
    if data["teacher_id"]:
        db().insert("teacher_assignments", {"school_id": g.school_id, "teacher_id": data["teacher_id"], "class_id": cid,
                                            "subject_id": data["subject_id"], "academic_year_id": year["id"]})
    audit("assigned subject and teacher", "class", cid, data)
    return {"ok": True}


@bp.delete("/classes/<int:cid>/subjects/<int:subject_id>")
@require("classes:write")
def remove_class_subject(cid, subject_id):
    get_owned("classes", cid, "Class")
    year = year_from_request()
    db().delete("class_subjects", school_id=g.school_id, class_id=cid, subject_id=subject_id)
    db().delete("teacher_assignments", school_id=g.school_id, class_id=cid, subject_id=subject_id, academic_year_id=year["id"])
    audit("removed subject from class", "class", cid, {"subject_id": subject_id})
    return {"ok": True}


class Subject(Schema):
    name: Name
    code: str = Field(min_length=1, max_length=12)
    coefficient: float = Field(1, gt=0, le=10)


@bp.get("/subjects")
@require("subjects:read")
def subjects():
    year = year_from_request()
    params = [year["id"], g.school_id]
    where = ["s.school_id = ?"]
    if g.user["role"] in ("parent", "student"):
        cids = visible_class_ids(year["id"])
        where.append(f"s.id IN (SELECT subject_id FROM class_subjects WHERE class_id IN ({marks(cids)}))")
        params += cids
    return list_response(
        """SELECT s.id, s.name, s.code, s.coefficient,
           (SELECT COUNT(*) FROM class_subjects c WHERE c.subject_id = s.id) AS classes,
           (SELECT COUNT(DISTINCT a.teacher_id) FROM teacher_assignments a WHERE a.subject_id = s.id AND a.academic_year_id = ?) AS teachers
           FROM subjects s""", where, params, search=("s.name", "s.code"),
        sorts={"name": "s.name", "code": "s.code", "coefficient": "s.coefficient"}, default_sort="s.name")


@bp.post("/subjects")
@require("subjects:write")
def create_subject():
    data = body(Subject)
    sid = db().insert("subjects", {**data, "school_id": g.school_id})
    audit("created subject", "subject", sid, data["name"])
    return {"id": sid}, 201


@bp.patch("/subjects/<int:sid>")
@require("subjects:write")
def edit_subject(sid):
    data = patch(Subject, get_owned("subjects", sid, "Subject"))
    db().update("subjects", data, id=sid, school_id=g.school_id)
    audit("updated subject", "subject", sid, data)
    return {"id": sid}


@bp.delete("/subjects/<int:sid>")
@require("subjects:write")
def delete_subject(sid):
    row = get_owned("subjects", sid, "Subject")
    db().delete("subjects", id=sid, school_id=g.school_id)
    audit("deleted subject", "subject", sid, row["name"])
    return {"ok": True}


class Room(Schema):
    name: Name
    capacity: int = Field(ge=1, le=500)
    kind: Literal["classroom", "laboratory", "computer_room", "hall"] = "classroom"


@bp.get("/rooms")
@require("timetable:read")
def rooms():
    if not can(g.user["role"], "teachers:read"):
        raise forbidden()
    return list_response("SELECT id, name, capacity, kind FROM rooms", ["school_id = ?"], [g.school_id], search=("name",),
                         filters={"kind": "kind = ?"}, sorts={"name": "name", "capacity": "capacity"}, default_sort="name")


@bp.post("/rooms")
@require("timetable:write")
def create_room():
    data = body(Room)
    rid = db().insert("rooms", {**data, "school_id": g.school_id})
    audit("created room", "room", rid, data["name"])
    return {"id": rid}, 201


@bp.patch("/rooms/<int:rid>")
@require("timetable:write")
def edit_room(rid):
    data = patch(Room, get_owned("rooms", rid, "Room"))
    db().update("rooms", data, id=rid, school_id=g.school_id)
    audit("updated room", "room", rid, data)
    return {"id": rid}


@bp.delete("/rooms/<int:rid>")
@require("timetable:write")
def delete_room(rid):
    get_owned("rooms", rid, "Room")
    db().delete("rooms", id=rid, school_id=g.school_id)
    audit("deleted room", "room", rid)
    return {"ok": True}
