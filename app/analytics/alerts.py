"""Turns analytics findings into stored risk scores and notifications."""
import json

from flask import current_app, g

from ..api.finance import invoices_view
from ..db import db
from ..scope import active_year
from ..services import notify, users_with_role
from ..util import now, today
from .metrics import class_occupancy, timetable_conflicts, timetable_slots
from .risk import compute_risks


def store_risks(year, risks):
    for r in risks:
        db().execute("""INSERT INTO risk_scores (school_id, student_id, academic_year_id, score, level, details, computed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (student_id, academic_year_id) DO UPDATE SET score = excluded.score,
            level = excluded.level, details = excluded.details, computed_at = excluded.computed_at""",
                     (g.school_id, r["student_id"], year["id"], r["score"], r["level"],
                      json.dumps({"components": r["components"], "reasons": r["reasons"], "indicators": r["indicators"]}), now()))


def sync_alerts(school_id):
    """Runs only when the school's data (or the date) changed since the last run."""
    if not db().one("SELECT id FROM academic_years WHERE school_id = ?", (school_id,)):
        return
    version = db().scalar("SELECT data_version FROM schools WHERE id = ?", (school_id,))
    marker = (school_id, "alerts-sync")
    store = current_app.extensions["cache"]
    if store.get(marker) == (version, today()):
        return
    year = active_year()
    leaders = users_with_role("school_admin", "director")
    risks = compute_risks(year)
    store_risks(year, risks)
    for r in (r for r in risks if r["level"] == "high"):
        notify(leaders, "risk", f"High risk: {r['student']} ({r['class_name']})", "; ".join(r["reasons"]), "/bi/early-warning",
               key=f"risk:{r['student_id']}:{year['id']}")
    for c in (c for c in class_occupancy(year["id"]) if c["status"] == "overloaded"):
        notify(leaders, "class", f"Class {c['name']} exceeds capacity", f"{c['students']} students for {c['capacity']} places",
               "/classes", key=f"class:{c['id']}:{year['id']}:{c['students']}")
    for x in timetable_conflicts(timetable_slots(year["id"])):
        notify(users_with_role("school_admin"), "schedule_conflict", f"{x['type']} conflict: {x['who']}",
               f"{x['day']} {x['time']} - {x['detail']}", "/timetable", key="conflict:" + "-".join(map(str, x["slot_ids"])))
    sql, params = invoices_view()
    overdue = db().query(f"""{sql.rstrip()} WHERE v.status = 'overdue'""", params)
    if overdue:
        total = sum(i["balance"] for i in overdue)
        notify(users_with_role("school_admin", "accountant"), "payment_overdue", f"{len(overdue)} overdue invoices",
               f"{total:,.3f} DT outstanding past the due date", "/finance", key=f"overdue:{len(overdue)}:{round(total)}")
        parents = {r["id"]: r["user_id"] for r in db().query(
            "SELECT s.id, p.user_id FROM students s JOIN parents p ON p.id = s.parent_id WHERE s.school_id = ? AND p.user_id IS NOT NULL", (school_id,))}
        for inv in overdue:
            if inv["student_id"] in parents:
                notify([parents[inv["student_id"]]], "payment_overdue", f"Payment overdue for {inv['student']}",
                       f"{inv['fee']}: {inv['balance']:.3f} DT, due {inv['due_date']}", "/finance", key=f"invoice-overdue:{inv['id']}")
    store[marker] = (version, today())
