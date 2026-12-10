"""Early Warning System: a transparent, additive student risk score (0-100).

It is an educational analytics indicator that helps staff decide whom to check on.
It is not a medical, legal or definitive prediction.
"""
from flask import g

from ..db import db
from ..util import marks, r2, today
from .averages import grade_sums, student_averages
from .metrics import PASS_MARK, attendance_by_student

WEIGHTS = {"academic": 40, "attendance": 25, "repeated_absence": 10, "trend": 15, "late": 10}


def clamp(value, top):
    return max(0.0, min(float(top), value))


def level_of(score):
    return "low" if score <= 30 else "medium" if score <= 60 else "high"


def score_student(average, attendance_rate, unexcused, lates, recent, baseline):
    """Pure function (unit-tested). Missing data contributes 0 points and is reported."""
    points = dict.fromkeys(WEIGHTS, 0.0)
    reasons, missing = [], []
    if average is None:
        missing.append("grades")
    else:  # 0 points at 12/20 or above, full points at 8/20 or below
        points["academic"] = clamp((12 - average) / 4 * 40, 40)
        if average < PASS_MARK:
            reasons.append(f"Average grade {average:.1f}/20 is below the pass mark")
        elif average < 12:
            reasons.append(f"Average grade {average:.1f}/20 is close to the pass mark")
    if attendance_rate is None:
        missing.append("attendance")
    else:  # 0 points at 95% or above, full points at 75% or below
        points["attendance"] = clamp((95 - attendance_rate) / 20 * 25, 25)
        if attendance_rate < 90:
            reasons.append(f"Attendance rate is {attendance_rate:.0f}%")
    points["repeated_absence"] = clamp((unexcused - 2) * 1.5, 10)
    if unexcused > 2:
        reasons.append(f"{unexcused} unexcused absences")
    if recent is None or baseline is None:
        missing.append("grade trend")
    else:  # full points for a drop of 3 grade points or more
        drop = baseline - recent
        points["trend"] = clamp(drop / 3 * 15, 15)
        if drop >= 0.75:
            reasons.append(f"Average grade decreasing ({baseline:.1f} to {recent:.1f})")
    points["late"] = clamp((lates - 1) * 2, 10)
    if lates >= 3:
        reasons.append(f"{lates} late arrivals")
    total = round(sum(points.values()))
    return {"score": total, "level": level_of(total), "components": {k: round(v, 1) for k, v in points.items()},
            "reasons": reasons, "missing": missing}


def indicators(components, overdue_ratio, overdue_days):
    share = {k: components[k] / WEIGHTS[k] * 100 for k in WEIGHTS}
    payment = clamp(70 * overdue_ratio + min(30, overdue_days / 3), 100) if overdue_ratio > 0 else 0
    values = {
        "academic_failure": 0.7 * share["academic"] + 0.3 * share["trend"],
        "dropout": 0.45 * share["attendance"] + 0.25 * share["repeated_absence"] + 0.15 * share["trend"] + 0.15 * payment,
        "payment": payment}
    return {k: {"score": round(v), "level": level_of(round(v))} for k, v in values.items()}


def previous_year(year):
    return db().one("SELECT * FROM academic_years WHERE school_id = ? AND start_date < ? ORDER BY start_date DESC LIMIT 1",
                    (g.school_id, year["start_date"]))


def compute_risks(year, student_ids=None, class_ids=None):
    """Scores for every (visible) student enrolled in the year, highest risk first."""
    where = ["e.school_id = ?", "e.academic_year_id = ?", "e.withdrawn_on IS NULL"]
    params = [g.school_id, year["id"]]
    for column, ids in (("e.student_id", student_ids), ("e.class_id", class_ids)):
        if ids is not None:
            where.append(f"{column} IN ({marks(ids)})")
            params += ids
    students = db().query(f"""SELECT s.id, s.first_name, s.last_name, c.id AS class_id, c.name AS class_name, c.level AS grade_level
        FROM enrollments e JOIN students s ON s.id = e.student_id JOIN classes c ON c.id = e.class_id
        WHERE {' AND '.join(where)}""", params)
    if not students:
        return []
    ids = [s["id"] for s in students]
    current = student_averages(grade_sums(year["id"], student_ids=ids))
    prev = previous_year(year)
    older = student_averages(grade_sums(prev["id"], student_ids=ids)) if prev else {}
    attendance = attendance_by_student(year["id"], student_ids=ids)
    money = {r["student_id"]: r for r in db().query(
        f"""SELECT i.student_id, SUM(i.amount) AS billed,
              SUM(CASE WHEN i.due_date < ? THEN i.amount - COALESCE(p.paid, 0) ELSE 0 END) AS overdue,
              MIN(CASE WHEN i.due_date < ? AND i.amount - COALESCE(p.paid, 0) > 0.0005 THEN i.due_date END) AS oldest
            FROM invoices i LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM payments WHERE school_id = ? GROUP BY invoice_id) p
              ON p.invoice_id = i.id
            WHERE i.school_id = ? AND i.academic_year_id = ? AND i.student_id IN ({marks(ids)}) GROUP BY i.student_id""",
        [today(), today(), g.school_id, g.school_id, year["id"], *ids])}
    from datetime import date
    results = []
    for s in students:
        avg = current.get(s["id"])
        att = attendance.get(s["id"])
        recent = baseline = None
        if avg:
            terms = list(avg["terms"].values())
            recent = terms[-1]
            if len(terms) > 1:
                baseline = terms[-2]
            elif s["id"] in older:
                baseline = list(older[s["id"]]["terms"].values())[-1]
        result = score_student(avg and avg["general"], att and att["rate"], att["absent"] if att else 0,
                               att["late"] if att else 0, recent, baseline)
        m = money.get(s["id"])
        ratio, days = 0, 0
        if m and m["overdue"] > 0.0005:
            ratio = m["overdue"] / m["billed"]
            days = (date.fromisoformat(today()) - date.fromisoformat(m["oldest"])).days
        results.append({"student_id": s["id"], "student": f"{s['first_name']} {s['last_name']}", "class_id": s["class_id"],
                        "class_name": s["class_name"], "grade_level": s["grade_level"], "average": avg and avg["general"],
                        "recent_average": r2(recent), "previous_average": r2(baseline),
                        "attendance_rate": att and att["rate"], "absences": att["absent"] if att else 0,
                        "lates": att["late"] if att else 0, "overdue_amount": r2(m["overdue"] if m else 0, 3),
                        **result, "indicators": indicators(result["components"], ratio, days)})
    return sorted(results, key=lambda r: (-r["score"], r["student"]))
