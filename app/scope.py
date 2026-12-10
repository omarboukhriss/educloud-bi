"""Row-level scoping inside a tenant: teachers see assigned classes, parents their children,
students themselves. Every function assumes g.school_id is already enforced."""
from flask import g, request

from .db import db
from .errors import forbidden, invalid, not_found
from .util import marks


def active_year():
    row = db().one("SELECT * FROM academic_years WHERE school_id = ? ORDER BY is_active DESC, start_date DESC LIMIT 1",
                   (g.school_id,))
    if not row:
        raise invalid("Create an academic year first")
    return row


def year_from_request():
    yid = request.args.get("year_id", type=int)
    if not yid:
        return active_year()
    row = db().one("SELECT * FROM academic_years WHERE school_id = ? AND id = ?", (g.school_id, yid))
    if not row:
        raise not_found("Academic year")
    return row


def get_owned(table, row_id, what=None):
    """Fetch a row only if it belongs to the current school (otherwise 404, revealing nothing)."""
    row = db().one(f"SELECT * FROM {table} WHERE school_id = ? AND id = ?", (g.school_id, row_id))
    if not row:
        raise not_found(what or table.rstrip("s").replace("_", " ").title())
    return row


def check_refs(data, **refs):
    """Reject references to rows of another school: check_refs(data, class_id='classes')."""
    for field, table in refs.items():
        value = data.get(field)
        if value is not None and not db().one(f"SELECT id FROM {table} WHERE school_id = ? AND id = ?", (g.school_id, value)):
            raise invalid("Selected item does not exist in this school", field)


def teacher_id():
    row = db().one("SELECT id FROM teachers WHERE school_id = ? AND user_id = ?", (g.school_id, g.user["id"]))
    return row["id"] if row else -1


def teacher_class_ids(year_id=None):
    year_id = year_id or active_year()["id"]
    rows = db().query("SELECT DISTINCT class_id FROM teacher_assignments WHERE school_id = ? AND teacher_id = ? AND academic_year_id = ?",
                      (g.school_id, teacher_id(), year_id))
    return [r["class_id"] for r in rows]


def teaches(class_id, subject_id, year_id):
    return bool(db().one("""SELECT id FROM teacher_assignments WHERE school_id = ? AND teacher_id = ? AND class_id = ?
                            AND subject_id = ? AND academic_year_id = ?""",
                         (g.school_id, teacher_id(), class_id, subject_id, year_id)))


def visible_student_ids():
    """None means 'every student of the school'; otherwise the exact allowed ids."""
    role = g.user["role"]
    if role == "teacher":
        classes = teacher_class_ids()
        rows = db().query(f"SELECT id FROM students WHERE school_id = ? AND class_id IN ({marks(classes)})", (g.school_id, *classes))
    elif role == "parent":
        rows = db().query("""SELECT s.id FROM students s JOIN parents p ON p.id = s.parent_id
                             WHERE s.school_id = ? AND p.user_id = ?""", (g.school_id, g.user["id"]))
    elif role == "student":
        rows = db().query("SELECT id FROM students WHERE school_id = ? AND user_id = ?", (g.school_id, g.user["id"]))
    else:
        return None
    return [r["id"] for r in rows]


def student_condition(column="s.id"):
    """SQL fragment + params restricting a query to visible students."""
    ids = visible_student_ids()
    if ids is None:
        return "1 = 1", []
    return f"{column} IN ({marks(ids)})", ids


def get_student(student_id):
    student = get_owned("students", student_id, "Student")
    ids = visible_student_ids()
    if ids is not None and student_id not in ids:
        raise forbidden("You do not have access to this student")
    return student


def visible_class_ids(year_id=None):
    role = g.user["role"]
    if role == "teacher":
        return teacher_class_ids(year_id)
    if role in ("parent", "student"):
        ids = visible_student_ids()
        rows = db().query(f"SELECT DISTINCT class_id FROM students WHERE id IN ({marks(ids)}) AND class_id IS NOT NULL", ids)
        return [r["class_id"] for r in rows]
    return None
