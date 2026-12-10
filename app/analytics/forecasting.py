"""Explainable forecasting: ordinary least-squares trend, seasonal estimate and capacity simulation.
All outputs are estimates and are labelled as such in the interface."""
import math

from flask import g

from ..db import db
from ..util import pct, r2, today
from .metrics import ROOM_HOURS_PER_WEEK, class_occupancy


def linear_fit(values):
    """Least-squares line through (0, v0), (1, v1)... Returns None with fewer than two points."""
    n = len(values)
    if n < 2:
        return None
    mx, my = (n - 1) / 2, sum(values) / n
    sxx = sum((x - mx) ** 2 for x in range(n))
    slope = sum((x - mx) * (y - my) for x, y in enumerate(values)) / sxx
    intercept = my - slope * mx
    ss_tot = sum((y - my) ** 2 for y in values)
    ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in enumerate(values))
    return {"slope": slope, "intercept": intercept, "r2": 1 - ss_res / ss_tot if ss_tot else 1.0,
            "predict": lambda x: intercept + slope * x}


def enrollment_history():
    return db().query("""SELECT y.id AS year_id, y.name AS label, COUNT(e.id) AS value FROM academic_years y
        LEFT JOIN enrollments e ON e.academic_year_id = y.id AND e.withdrawn_on IS NULL
        WHERE y.school_id = ? AND y.start_date <= ? GROUP BY y.id, y.name, y.start_date HAVING COUNT(e.id) > 0 ORDER BY y.start_date""",
                      (g.school_id, today()))


def next_label(label, step):
    try:
        a, b = (int(p) for p in label.replace("–", "-").split("-"))
        return f"{a + step}-{b + step}"
    except ValueError:
        return f"Year +{step}"


def enrollment_forecast(horizon=2):
    history = enrollment_history()
    fit = linear_fit([h["value"] for h in history])
    forecast = []
    if fit:
        n = len(history)
        forecast = [{"label": next_label(history[-1]["label"], i + 1), "value": max(0, round(fit["predict"](n + i)))} for i in range(horizon)]
    return {"history": history, "forecast": forecast, "r2": fit and r2(fit["r2"]),
            "method": "Least-squares linear trend over yearly enrolments (estimate)." if fit else "At least two years of data are needed."}


def revenue_by_year():
    return db().query("""SELECT y.id AS year_id, y.name AS label, y.is_active, COALESCE(SUM(i.amount), 0) AS expected,
        COALESCE(SUM(p.paid), 0) AS collected, COUNT(DISTINCT i.student_id) AS billed_students
        FROM academic_years y LEFT JOIN invoices i ON i.academic_year_id = y.id
        LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM payments WHERE school_id = ? GROUP BY invoice_id) p ON p.invoice_id = i.id
        WHERE y.school_id = ? AND y.start_date <= ? GROUP BY y.id, y.name, y.is_active, y.start_date
        HAVING COUNT(i.id) > 0 ORDER BY y.start_date""", (g.school_id, g.school_id, today()))


def monthly_collections():
    return {r["month"]: r["value"] for r in db().query(
        """SELECT substr(paid_on, 1, 7) AS month, SUM(amount) AS value FROM payments WHERE school_id = ?
           GROUP BY substr(paid_on, 1, 7) ORDER BY 1""", (g.school_id,))}


def shift_month(month, delta):
    y, m = int(month[:4]), int(month[5:7]) - 1 + delta
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def revenue_forecast():
    years = revenue_by_year()
    enrol = enrollment_forecast(1)
    completed = [y for y in years if not y["is_active"]]
    next_year = None
    if completed and enrol["forecast"]:
        ref = completed[-1]
        per_student = ref["expected"] / ref["billed_students"]
        rate = ref["collected"] / ref["expected"]
        expected = per_student * enrol["forecast"][0]["value"]
        next_year = {"label": enrol["forecast"][0]["label"], "expected": round(expected), "collected": round(expected * rate),
                     "method": f"Forecast enrolment x {per_student:,.0f} DT billed per student in {ref['label']} x its {rate:.0%} collection rate."}
    monthly = monthly_collections()
    current = today()[:7]
    target = shift_month(current, 1)
    recent = [monthly.get(shift_month(current, -i), 0) for i in (1, 2, 3)]
    moving = sum(recent) / 3
    seasonal = None
    last_same, active = monthly.get(shift_month(target, -12)), next((y for y in years if y["is_active"]), None)
    if last_same and completed and active and enrol["history"] and len(enrol["history"]) > 1:
        growth = enrol["history"][-1]["value"] / enrol["history"][-2]["value"]
        seasonal = last_same * growth
    estimate = (seasonal + moving) / 2 if seasonal is not None else moving
    return {"by_year": years, "next_year": next_year,
            "next_month": {"month": target, "value": round(estimate), "moving_average": round(moving),
                           "seasonal": seasonal and round(seasonal),
                           "method": "Average of the 3-month moving average and last year's same month adjusted for enrolment growth (estimate)."
                           if seasonal is not None else "3-month moving average (estimate)."}}


def capacity_baseline(year_id):
    classes = class_occupancy(year_id)
    q = db().scalar
    hours = q("""SELECT AVG(total) FROM (SELECT class_id, SUM(weekly_hours) AS total FROM class_subjects WHERE school_id = ?
                 GROUP BY class_id) AS t""", (g.school_id,))
    teacher_hours = q("SELECT AVG(target_hours) FROM teachers WHERE school_id = ? AND status = 'active'", (g.school_id,))
    capacity = sum(c["capacity"] for c in classes)
    return {"students": sum(c["students"] for c in classes), "classes": len(classes), "capacity": capacity,
            "occupancy": pct(sum(c["students"] for c in classes), capacity),
            "teachers": q("SELECT COUNT(*) FROM teachers WHERE school_id = ? AND status = 'active'", (g.school_id,)),
            "rooms": q("SELECT COUNT(*) FROM rooms WHERE school_id = ? AND kind = 'classroom'", (g.school_id,)),
            "class_size": round(capacity / len(classes)) if classes else 30,
            "weekly_hours_per_class": r2(hours or 24, 1), "teacher_hours": r2(teacher_hours or 18, 1),
            "room_hours": ROOM_HOURS_PER_WEEK}


def simulate(base, change, class_size=None, teacher_hours=None):
    class_size = class_size or base["class_size"]
    teacher_hours = teacher_hours or base["teacher_hours"]
    students = max(0, base["students"] + change)
    classes = math.ceil(students / class_size)
    load = classes * base["weekly_hours_per_class"]
    teachers = math.ceil(load / teacher_hours)
    # Each class needs a home room, and total teaching hours must fit the weekly room supply.
    rooms = max(classes, math.ceil(load / base["room_hours"]))
    return {"change": change, "students": students, "required_classes": classes, "estimated_teachers": teachers,
            "required_rooms": rooms, "extra_classes": classes - base["classes"], "extra_teachers": teachers - base["teachers"],
            "extra_rooms": rooms - base["rooms"]}
