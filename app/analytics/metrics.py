"""Canonical metric definitions. Every screen uses these, so numbers agree everywhere."""
from flask import current_app, g

from ..db import db
from ..util import marks, pct, today

PASS_MARK = 10.0
REPEATED_ABSENCE_THRESHOLD = 5      # unexcused absences in a year
OVERLOAD_MARGIN, UNDERLOAD_MARGIN = 2, 4  # weekly hours around the teacher's target
ROOM_HOURS_PER_WEEK = 30
UNDERUSED_ROOM_PCT = 25

# Parameters: (academic_year_id, school_id)
WORKLOAD_SQL = f"""SELECT w.*, CASE WHEN w.hours > w.target_hours + {OVERLOAD_MARGIN} THEN 'overloaded'
  WHEN w.hours < w.target_hours - {UNDERLOAD_MARGIN} THEN 'underloaded' ELSE 'normal' END AS workload
  FROM (SELECT t.id, t.user_id, t.first_name, t.last_name, t.email, t.phone, t.hire_date, t.target_hours, t.status,
    COALESCE((SELECT SUM(cs.weekly_hours) FROM teacher_assignments a JOIN class_subjects cs
       ON cs.class_id = a.class_id AND cs.subject_id = a.subject_id WHERE a.teacher_id = t.id AND a.academic_year_id = y.id), 0) AS hours,
    (SELECT COUNT(DISTINCT a.class_id) FROM teacher_assignments a WHERE a.teacher_id = t.id AND a.academic_year_id = y.id) AS classes,
    (SELECT COUNT(*) FROM teacher_absences x WHERE x.teacher_id = t.id AND x.date >= y.start_date AND x.date <= y.end_date) AS absences
  FROM teachers t JOIN academic_years y ON y.id = ? WHERE t.school_id = ?) AS w"""


def cached(key, compute):
    """Per-process cache, invalidated by schools.data_version (bumped on every write, so it
    stays correct with several server processes)."""
    version = db().scalar("SELECT data_version FROM schools WHERE id = ?", (g.school_id,))
    store = current_app.extensions["cache"]
    full = (g.school_id, *key)
    hit = store.get(full)
    if hit and hit[0] == (version, today()):
        return hit[1]
    value = compute()
    if len(store) > 500:
        store.clear()
    store[full] = ((version, today()), value)
    return value


def attendance_condition(year_id, *, student_ids=None, class_ids=None, date_from=None, date_to=None, alias="a"):
    where = [f"{alias}.school_id = ?", f"{alias}.academic_year_id = ?"]
    params = [g.school_id, year_id]
    for column, ids in (("student_id", student_ids), ("class_id", class_ids)):
        if ids is not None:
            where.append(f"{alias}.{column} IN ({marks(ids)})")
            params += ids
    if date_from:
        where.append(f"{alias}.date >= ?")
        params.append(date_from)
    if date_to:
        where.append(f"{alias}.date <= ?")
        params.append(date_to)
    return " AND ".join(where), params


COUNTS = """SUM(CASE WHEN a.status = 'present' THEN 1 ELSE 0 END) AS present,
 SUM(CASE WHEN a.status = 'absent' THEN 1 ELSE 0 END) AS absent,
 SUM(CASE WHEN a.status = 'late' THEN 1 ELSE 0 END) AS late,
 SUM(CASE WHEN a.status = 'excused' THEN 1 ELSE 0 END) AS excused, COUNT(*) AS total"""


def with_rate(row):
    """Attendance rate = days attended (present + late) / recorded school days x 100."""
    for key in ("present", "absent", "late", "excused", "total"):
        row[key] = row[key] or 0
    row["rate"] = pct(row["present"] + row["late"], row["total"])
    return row


def attendance_grouped(group, year_id, **filters):
    """group: dict alias -> SQL expression."""
    cond, params = attendance_condition(year_id, **filters)
    cols = ", ".join(f"{expr} AS {name}" for name, expr in group.items())
    exprs = ", ".join(group.values())
    rows = db().query(f"SELECT {cols}, {COUNTS} FROM attendance a WHERE {cond} GROUP BY {exprs} ORDER BY {exprs}", params)
    return [with_rate(r) for r in rows]


def attendance_by_student(year_id, **filters):
    return {r["student_id"]: r for r in attendance_grouped({"student_id": "a.student_id"}, year_id, **filters)}


def attendance_totals(year_id, **filters):
    cond, params = attendance_condition(year_id, **filters)
    return with_rate(db().one(f"SELECT {COUNTS} FROM attendance a WHERE {cond}", params))


def class_occupancy(year_id, class_ids=None):
    where, params = ["c.school_id = ?"], [year_id, g.school_id]
    if class_ids is not None:
        where.append(f"c.id IN ({marks(class_ids)})")
        params += class_ids
    rows = db().query(f"""SELECT c.id, c.name, c.level, c.capacity, c.room_id, c.homeroom_teacher_id, r.name AS room,
        t.first_name || ' ' || t.last_name AS homeroom_teacher,
        (SELECT COUNT(*) FROM enrollments e WHERE e.class_id = c.id AND e.academic_year_id = ? AND e.withdrawn_on IS NULL) AS students
        FROM classes c LEFT JOIN rooms r ON r.id = c.room_id LEFT JOIN teachers t ON t.id = c.homeroom_teacher_id
        WHERE {' AND '.join(where)} ORDER BY c.level, c.name""", params)
    for row in rows:
        row["occupancy"] = pct(row["students"], row["capacity"], 0)
        row["status"] = "overloaded" if row["students"] > row["capacity"] else "underfilled" if row["students"] < row["capacity"] / 2 else "normal"
    return rows


def timetable_slots(year_id):
    return db().query("""SELECT tt.id, tt.class_id, tt.subject_id, tt.teacher_id, tt.room_id, tt.day, tt.start_time, tt.end_time,
        c.name AS class_name, s.name AS subject, r.name AS room, t.first_name || ' ' || t.last_name AS teacher
        FROM timetables tt JOIN classes c ON c.id = tt.class_id JOIN subjects s ON s.id = tt.subject_id
        JOIN rooms r ON r.id = tt.room_id JOIN teachers t ON t.id = tt.teacher_id
        WHERE tt.school_id = ? AND tt.academic_year_id = ? ORDER BY tt.day, tt.start_time, c.name""", (g.school_id, year_id))


DAYS = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def timetable_conflicts(slots):
    conflicts = []
    ordered = sorted(slots, key=lambda s: (s["day"], s["start_time"]))
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            if b["day"] != a["day"] or b["start_time"] >= a["end_time"]:
                break
            for kind, key, label in (("Teacher", "teacher_id", "teacher"), ("Room", "room_id", "room"), ("Class", "class_id", "class_name")):
                if a[key] == b[key]:
                    conflicts.append({"type": kind, "who": a[label], "day": DAYS[a["day"]], "time": b["start_time"],
                                      "slot_ids": [a["id"], b["id"]],
                                      "detail": f"{a['class_name']} {a['subject']} / {b['class_name']} {b['subject']}"})
    return conflicts
