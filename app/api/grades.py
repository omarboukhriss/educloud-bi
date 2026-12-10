"""Evaluations, grades and report cards."""
import json
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from ..analytics.averages import coefficients, grade_sums, mean, student_averages
from ..analytics.metrics import attendance_by_student
from ..db import db
from ..errors import forbidden, invalid, not_found
from ..pdf import pdf_response
from ..permissions import can
from ..scope import (active_year, check_refs, get_owned, get_student, student_condition, teacher_id, teaches,
                     year_from_request)
from ..security import require
from ..services import Schema, audit, body, list_response, notify, patch
from ..util import marks, now, r2
from .types import Date, Name

bp = Blueprint("grades", __name__)


class Evaluation(Schema):
    class_id: int
    subject_id: int
    teacher_id: int | None = None
    term: int = Field(ge=1, le=3)
    title: Name
    kind: Literal["test", "exam", "homework", "project", "oral"] = "test"
    date: Date
    coefficient: float = Field(1, gt=0, le=10)
    locked: int = Field(0, ge=0, le=1)


def check_editable(ev):
    """Teachers may only touch their own assigned class/subject, and only while not locked or closed."""
    if g.user["role"] != "teacher":
        return
    if not teaches(ev["class_id"], ev["subject_id"], ev["academic_year_id"]):
        raise forbidden("This class and subject are not assigned to you")
    year = get_owned("academic_years", ev["academic_year_id"], "Academic year")
    if ev.get("locked") or ev["term"] <= year["closed_terms"]:
        raise forbidden("This evaluation is locked. Ask an administrator to reopen it.")


def check_evaluation(data, year):
    check_refs(data, class_id="classes", subject_id="subjects", teacher_id="teachers")
    if not year["start_date"] <= data["date"] <= year["end_date"]:
        raise invalid(f"The date must fall within {year['name']}", "date")


def teacher_scope(column_class="e.class_id", column_subject="e.subject_id", year_column="e.academic_year_id"):
    if g.user["role"] != "teacher":
        return "1 = 1", []
    return (f"""EXISTS (SELECT 1 FROM teacher_assignments a WHERE a.teacher_id = ? AND a.class_id = {column_class}
                AND a.subject_id = {column_subject} AND a.academic_year_id = {year_column})""", [teacher_id()])


@bp.get("/evaluations")
@require("grades:read")
def evaluations():
    if g.user["role"] in ("parent", "student"):
        raise forbidden()
    year = year_from_request()
    cond, extra = teacher_scope()
    return list_response(
        """SELECT e.*, c.name AS class_name, s.name AS subject, t.first_name || ' ' || t.last_name AS teacher,
           (SELECT COUNT(*) FROM grades g WHERE g.evaluation_id = e.id) AS graded,
           (SELECT AVG(g.score) FROM grades g WHERE g.evaluation_id = e.id) AS average
           FROM evaluations e JOIN classes c ON c.id = e.class_id JOIN subjects s ON s.id = e.subject_id JOIN teachers t ON t.id = e.teacher_id""",
        ["e.school_id = ?", "e.academic_year_id = ?", cond], [g.school_id, year["id"], *extra],
        search=("e.title", "s.name", "c.name"),
        filters={"class_id": "e.class_id = ?", "subject_id": "e.subject_id = ?", "term": "e.term = ?"},
        sorts={"date": "e.date", "class": "c.name", "subject": "s.name", "title": "e.title"}, default_sort="e.date DESC, e.id DESC")


@bp.post("/evaluations")
@require("grades:write")
def create_evaluation():
    data = body(Evaluation)
    year = active_year()
    check_evaluation(data, year)
    if g.user["role"] == "teacher":
        data["teacher_id"], data["locked"] = teacher_id(), 0
    elif not data["teacher_id"]:
        row = db().one("SELECT teacher_id FROM teacher_assignments WHERE school_id = ? AND class_id = ? AND subject_id = ? AND academic_year_id = ?",
                       (g.school_id, data["class_id"], data["subject_id"], year["id"]))
        if not row:
            raise invalid("No teacher is assigned to this class and subject", "teacher_id")
        data["teacher_id"] = row["teacher_id"]
    check_editable({**data, "academic_year_id": year["id"]})
    eid = db().insert("evaluations", {**data, "school_id": g.school_id, "academic_year_id": year["id"]})
    audit("created evaluation", "evaluation", eid, data["title"])
    return {"id": eid}, 201


@bp.patch("/evaluations/<int:eid>")
@require("grades:write")
def edit_evaluation(eid):
    row = get_owned("evaluations", eid, "Evaluation")
    check_editable(row)
    data = patch(Evaluation, row)
    if g.user["role"] == "teacher":
        data.pop("teacher_id", None)
        data.pop("locked", None)
    new = {**row, **data}
    check_evaluation(new, get_owned("academic_years", row["academic_year_id"], "Academic year"))
    check_editable({**new, "locked": row["locked"]})
    if (new["class_id"] != row["class_id"]) and db().scalar("SELECT COUNT(*) FROM grades WHERE evaluation_id = ?", (eid,)):
        raise invalid("The class cannot change once grades exist", "class_id")
    db().update("evaluations", data, id=eid, school_id=g.school_id)
    audit("updated evaluation", "evaluation", eid, data)
    return {"id": eid}


@bp.delete("/evaluations/<int:eid>")
@require("grades:write")
def delete_evaluation(eid):
    row = get_owned("evaluations", eid, "Evaluation")
    check_editable(row)
    db().delete("evaluations", id=eid, school_id=g.school_id)
    audit("deleted evaluation", "evaluation", eid, row["title"])
    return {"ok": True}


def gradebook(ev):
    return db().query("""SELECT s.id AS student_id, s.first_name, s.last_name, g.score, g.comment FROM enrollments en
        JOIN students s ON s.id = en.student_id LEFT JOIN grades g ON g.student_id = s.id AND g.evaluation_id = ?
        WHERE en.school_id = ? AND en.class_id = ? AND en.academic_year_id = ? AND (en.withdrawn_on IS NULL OR g.id IS NOT NULL)
        ORDER BY s.last_name, s.first_name""", (ev["id"], g.school_id, ev["class_id"], ev["academic_year_id"]))


@bp.get("/evaluations/<int:eid>/grades")
@require("grades:read")
def evaluation_grades(eid):
    ev = get_owned("evaluations", eid, "Evaluation")
    if g.user["role"] in ("parent", "student") or (
            g.user["role"] == "teacher" and not teaches(ev["class_id"], ev["subject_id"], ev["academic_year_id"])):
        raise forbidden()
    editable = can(g.user["role"], "grades:write")
    if editable:
        try:
            check_editable(ev)
        except Exception:
            editable = False
    return {"evaluation": ev, "items": gradebook(ev), "editable": editable}


class Score(Schema):
    student_id: int
    score: float | None = Field(ge=0, le=20)  # null removes the grade
    comment: str | None = Field(None, max_length=300)


class Scores(Schema):
    grades: list[Score] = Field(min_length=1, max_length=300)


@bp.put("/evaluations/<int:eid>/grades")
@require("grades:write")
def save_grades(eid):
    ev = get_owned("evaluations", eid, "Evaluation")
    check_editable(ev)
    data = body(Scores)
    allowed = {r["student_id"] for r in gradebook(ev)}
    changed = []
    for item in data["grades"]:
        if item["student_id"] not in allowed:
            raise invalid("A student is not enrolled in this class", "grades")
        old = db().one("SELECT score, comment FROM grades WHERE evaluation_id = ? AND student_id = ?", (eid, item["student_id"]))
        if item["score"] is None:
            if old:
                db().delete("grades", evaluation_id=eid, student_id=item["student_id"], school_id=g.school_id)
                changed.append(item["student_id"])
            continue
        if old and old["score"] == item["score"] and old["comment"] == item["comment"]:
            continue
        db().execute("""INSERT INTO grades (school_id, evaluation_id, student_id, score, comment, updated_at) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (evaluation_id, student_id) DO UPDATE SET score = excluded.score, comment = excluded.comment, updated_at = excluded.updated_at""",
                     (g.school_id, eid, item["student_id"], item["score"], item["comment"], now()))
        changed.append(item["student_id"])
    if changed:
        subject = db().scalar("SELECT name FROM subjects WHERE id = ?", (ev["subject_id"],))
        for row in db().query(f"""SELECT s.id, s.first_name, s.user_id, p.user_id AS parent_user FROM students s
                LEFT JOIN parents p ON p.id = s.parent_id WHERE s.id IN ({marks(changed)})""", changed):
            notify([row["user_id"], row["parent_user"]], "grade", f"New grade in {subject} for {row['first_name']}", ev["title"],
                   "/grades", key=f"grade:{eid}:{row['id']}:{now()}")
        audit("entered grades", "evaluation", eid, f"{len(changed)} grade(s) in {ev['title']}")
    return {"saved": len(changed)}


GRADE_SELECT = """SELECT g.id, g.score, g.comment, g.student_id, st.first_name || ' ' || st.last_name AS student, c.name AS class_name,
  s.name AS subject, e.title AS assessment, e.coefficient, e.date, e.term, t.first_name || ' ' || t.last_name AS teacher
  FROM grades g JOIN evaluations e ON e.id = g.evaluation_id JOIN students st ON st.id = g.student_id
  JOIN classes c ON c.id = e.class_id JOIN subjects s ON s.id = e.subject_id JOIN teachers t ON t.id = e.teacher_id"""


@bp.get("/grades")
@require("grades:read")
def grades():
    year = year_from_request()
    cond, ids = student_condition("g.student_id")
    tcond, textra = teacher_scope()
    return list_response(
        GRADE_SELECT, ["g.school_id = ?", "e.academic_year_id = ?", cond, tcond], [g.school_id, year["id"], *ids, *textra],
        search=("st.first_name", "st.last_name", "e.title"),
        filters={"class_id": "e.class_id = ?", "subject_id": "e.subject_id = ?", "term": "e.term = ?", "student_id": "g.student_id = ?"},
        sorts={"date": "e.date", "student": "st.last_name", "score": "g.score", "subject": "s.name"}, default_sort="e.date DESC, st.last_name, g.id",
        export=("grades", ["student", "class_name", "subject", "assessment", "term", "date", "score", "coefficient", "teacher", "comment"]))


# ---------------------------------------------------------------- report cards
def build_report(student_id, year, term):
    student = get_student(student_id)
    enrol = db().one("""SELECT e.class_id, c.name AS class_name, c.level FROM enrollments e JOIN classes c ON c.id = e.class_id
                        WHERE e.school_id = ? AND e.student_id = ? AND e.academic_year_id = ?""", (g.school_id, student_id, year["id"]))
    if not enrol:
        raise not_found("Enrolment for this academic year")
    card = db().one("SELECT * FROM report_cards WHERE school_id = ? AND student_id = ? AND academic_year_id = ? AND term = ?",
                    (g.school_id, student_id, year["id"], term))
    if g.user["role"] in ("parent", "student") and not (card and card["published"]):
        raise forbidden("This report card has not been published yet")
    coefs = coefficients()
    averages = student_averages(grade_sums(year["id"], class_id=enrol["class_id"], term=term), coefs)
    mine = averages.get(student_id, {"general": None, "subjects": {}})
    comments = json.loads(card["subject_comments"] or "{}") if card else {}
    names = {r["id"]: r["name"] for r in db().query("SELECT id, name FROM subjects WHERE school_id = ?", (g.school_id,))}
    subjects = [{"subject_id": sid, "subject": names[sid], "coefficient": coefs[sid], "average": value,
                 "class_average": r2(mean(a["subjects"].get(sid) for a in averages.values())),
                 "comment": comments.get(str(sid), "")}
                for sid, value in sorted(mine["subjects"].items(), key=lambda kv: names[kv[0]])]
    evaluations = db().query("""SELECT e.subject_id, e.title, e.date, e.coefficient, g.score, t.first_name || ' ' || t.last_name AS teacher
        FROM grades g JOIN evaluations e ON e.id = g.evaluation_id JOIN teachers t ON t.id = e.teacher_id
        WHERE g.school_id = ? AND g.student_id = ? AND e.academic_year_id = ? AND e.term = ? ORDER BY e.date""",
                             (g.school_id, student_id, year["id"], term))
    school = db().one("SELECT name, show_rank, address, city FROM schools WHERE id = ?", (g.school_id,))
    rank = None
    if school["show_rank"] and mine["general"] is not None:
        scores = [a["general"] for a in averages.values() if a["general"] is not None]
        rank = {"position": 1 + sum(1 for s in scores if s > mine["general"]), "of": len(scores)}
    # Term window for attendance: Sep-Dec, Jan-Mar, Apr-Jun.
    y0, y1 = year["start_date"][:4], year["end_date"][:4]
    start, end = {1: (year["start_date"], f"{y0}-12-31"), 2: (f"{y1}-01-01", f"{y1}-03-31"), 3: (f"{y1}-04-01", year["end_date"])}[term]
    att = attendance_by_student(year["id"], student_ids=[student_id], date_from=start, date_to=end).get(student_id)
    return {"school": school, "student": {k: student[k] for k in ("id", "first_name", "last_name", "date_of_birth")},
            "class": enrol, "year": year, "term": term, "subjects": subjects, "evaluations": evaluations,
            "general_average": mine["general"], "class_average": r2(mean(a["general"] for a in averages.values())), "rank": rank,
            "attendance": att, "general_comment": (card or {}).get("general_comment") or "", "published": bool(card and card["published"])}


def term_arg():
    term = request.args.get("term", 1, type=int)
    if term not in (1, 2, 3):
        raise invalid("Term must be 1, 2 or 3", "term")
    return term


@bp.get("/report-cards/<int:sid>")
@require("reportcards:read")
def report_card(sid):
    return build_report(sid, year_from_request(), term_arg())


@bp.get("/report-cards/<int:sid>/pdf")
@require("reportcards:read")
def report_card_pdf(sid):
    r = build_report(sid, year_from_request(), term_arg())
    st, att = r["student"], r["attendance"]
    blocks = [("p", r["school"]["name"]),
              ("p", f"Student: {st['first_name']} {st['last_name']}  |  Class: {r['class']['class_name']}  |  Year: {r['year']['name']}  |  Term {r['term']}"),
              ("table", [["Subject", "Coefficient", "Average /20", "Class average", "Teacher comment"]] +
               [[s["subject"], s["coefficient"], s["average"], s["class_average"], s["comment"]] for s in r["subjects"]]),
              ("h", f"General average: {r['general_average'] if r['general_average'] is not None else '-'} / 20"),
              ("p", f"Class average: {r['class_average'] or '-'}" + (f"  |  Rank: {r['rank']['position']} of {r['rank']['of']}" if r["rank"] else ""))]
    if att:
        blocks.append(("p", f"Attendance: {att['rate']}% (present {att['present']}, late {att['late']}, absent {att['absent']}, excused {att['excused']})"))
    blocks.append(("p", f"General comment: {r['general_comment'] or '-'}"))
    if not r["published"]:
        blocks.append(("p", "DRAFT - not yet published"))
    audit("exported report card", "student", sid, f"term {r['term']}")
    return pdf_response(f"report-card-{sid}-T{r['term']}.pdf", "Report Card", blocks)


class Card(Schema):
    term: int = Field(ge=1, le=3)
    general_comment: str | None = Field(None, max_length=1000)
    subject_comments: dict[str, str] | None = None
    published: bool | None = None


@bp.put("/report-cards/<int:sid>")
@require("reportcards:read")
def save_report_card(sid):
    role = g.user["role"]
    if not (can(role, "reportcards:write") or can(role, "reportcards:comment")):
        raise forbidden()
    get_student(sid)
    data = body(Card)
    year = year_from_request()
    card = db().one("SELECT * FROM report_cards WHERE school_id = ? AND student_id = ? AND academic_year_id = ? AND term = ?",
                    (g.school_id, sid, year["id"], data["term"]))
    comments = json.loads(card["subject_comments"] or "{}") if card else {}
    if role == "teacher":
        if data["published"] is not None or data["general_comment"] is not None:
            raise forbidden("Only an administrator can publish or write the general comment")
        if card and card["published"]:
            raise forbidden("This report card is already published")
    for key, text in (data["subject_comments"] or {}).items():
        if role == "teacher":
            allowed = db().one("""SELECT a.id FROM teacher_assignments a JOIN enrollments e ON e.class_id = a.class_id AND e.academic_year_id = a.academic_year_id
                WHERE a.teacher_id = ? AND e.student_id = ? AND a.academic_year_id = ? AND a.subject_id = ?""",
                               (teacher_id(), sid, year["id"], int(key) if key.isdigit() else -1))
            if not allowed:
                raise forbidden("You can only comment on subjects you teach")
        comments[key] = text[:300]
    values = {"subject_comments": json.dumps(comments), "updated_at": now()}
    if data["general_comment"] is not None:
        values["general_comment"] = data["general_comment"]
    if data["published"] is not None:
        values["published"] = int(data["published"])
    if card:
        db().update("report_cards", values, id=card["id"], school_id=g.school_id)
    else:
        db().insert("report_cards", {**values, "school_id": g.school_id, "student_id": sid, "academic_year_id": year["id"], "term": data["term"]})
    if data["published"]:
        row = db().one("SELECT s.user_id, p.user_id AS parent_user, s.first_name FROM students s LEFT JOIN parents p ON p.id = s.parent_id WHERE s.id = ?", (sid,))
        notify([row["user_id"], row["parent_user"]], "report_card", f"Report card published for {row['first_name']}",
               f"Term {data['term']}, {year['name']}", "/report-cards", key=f"card:{sid}:{year['id']}:{data['term']}")
    audit("saved report card", "student", sid, {"term": data["term"], "published": data["published"]})
    return {"ok": True}
