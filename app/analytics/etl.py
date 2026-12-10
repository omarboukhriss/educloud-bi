"""Batch job: daily KPI snapshots (history for trend analysis) and fact-table exports for a data warehouse."""
import csv
from pathlib import Path

from flask import g

from ..db import db
from ..util import today

SNAPSHOT_KEYS = ("students", "teachers", "classes", "average_grade", "attendance_rate", "collection_rate", "outstanding", "revenue")


def snapshot_school(app, school_id):
    from .alerts import sync_alerts
    from .dashboards import Filters, general
    with app.test_request_context():
        g.school_id = school_id
        f = Filters()
        kpis = general(f)["kpis"]
        for key in SNAPSHOT_KEYS:
            db().execute("""INSERT INTO analytics_snapshots (school_id, academic_year_id, snapshot_date, metric, value)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT (school_id, academic_year_id, snapshot_date, metric) DO UPDATE SET value = excluded.value""",
                         (school_id, f.year["id"], today(), key, kpis[key]))
        sync_alerts(school_id)
        db().commit()
        return kpis


FACTS = {
    "fact_attendance": "SELECT school_id, academic_year_id, class_id, student_id, date, status FROM attendance",
    "fact_grades": """SELECT g.school_id, e.academic_year_id, e.term, e.class_id, e.subject_id, g.student_id, e.date, g.score, e.coefficient
                      FROM grades g JOIN evaluations e ON e.id = g.evaluation_id""",
    "fact_payments": """SELECT p.school_id, i.academic_year_id, i.student_id, p.invoice_id, p.paid_on, p.amount, p.method
                        FROM payments p JOIN invoices i ON i.id = p.invoice_id""",
    "fact_enrollments": "SELECT school_id, academic_year_id, class_id, student_id, enrolled_on, withdrawn_on FROM enrollments",
}


def export_facts(app, folder):
    """Streams pseudonymous fact tables (ids only, no names) in batches - ready for Spark, DuckDB or BigQuery."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    counts = {}
    with app.app_context():
        for name, sql in FACTS.items():
            cur = db().execute(sql)
            with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow([d[0] for d in cur.description])
                total = 0
                while batch := cur.fetchmany(5000):
                    writer.writerows(batch)
                    total += len(batch)
            counts[name] = total
    return counts
