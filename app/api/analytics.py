"""BI, early warning, forecasting and role home dashboards."""
from flask import Blueprint, g, request
from pydantic import Field

from ..analytics import dashboards as d
from ..analytics.averages import grade_sums, student_averages
from ..analytics.forecasting import capacity_baseline, enrollment_forecast, revenue_forecast, simulate
from ..analytics.metrics import attendance_by_student, cached, timetable_slots
from ..analytics.recommendations import recommendations
from ..analytics.risk import compute_risks
from ..db import db
from ..errors import forbidden, not_found
from ..pdf import pdf_response
from ..permissions import can
from ..scope import active_year, student_condition, teacher_class_ids, teacher_id, visible_student_ids, year_from_request
from ..security import require
from ..services import Schema, audit, body, csv_response
from ..util import marks, today
from .finance import invoices_view

bp = Blueprint("analytics", __name__)


def check_access(name):
    role = g.user["role"]
    if not (can(role, "bi:read") or (name == "financial" and can(role, "bi:finance"))):
        raise forbidden()
    if name not in d.BUILDERS:
        raise not_found("Dashboard")


def build(name):
    check_access(name)
    f = d.Filters()
    extra = tuple(request.args.get(k) for k in ("risk_level", "indicator", "q", "page", "page_size"))
    return cached((name, *f.key, *extra), lambda: d.BUILDERS[name](f))


@bp.get("/analytics/<name>")
@require()
def analytics(name):
    data = build(name)
    if request.args.get("log") == "1":
        audit("viewed analytics", "dashboard", details=name)
    return data


def tables_of(data):
    """Flattens a dashboard payload into printable / exportable tables."""
    tables = []
    for key, value in data.items():
        if isinstance(value, dict):
            flat = [[k, v] for k, v in value.items() if not isinstance(v, (list, dict))]
            if flat:
                tables.append((key, ["metric", "value"], flat))
            tables += [(f"{key} - {n}", c, r) for n, c, r in tables_of({k: v for k, v in value.items() if isinstance(v, (list, dict))})]
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            cols = [k for k, v in value[0].items() if not isinstance(v, (list, dict))]
            tables.append((key, cols, [[row.get(c) for c in cols] for row in value]))
    return tables


@bp.get("/analytics/<name>/export")
@require()
def export(name):
    data = build(name)
    fmt = request.args.get("format", "pdf")
    audit("exported", "bi-report", details=f"{name} ({fmt})")
    if fmt == "csv":
        rows = [{"section": section, "row": i + 1, "field": c, "value": v}
                for section, cols, body_rows in tables_of(data) for i, r in enumerate(body_rows) for c, v in zip(cols, r)]
        return csv_response(f"bi-{name}.csv", ["section", "row", "field", "value"], rows)
    school = db().scalar("SELECT name FROM schools WHERE id = ?", (g.school_id,))
    blocks = [("p", f"{school} - generated {today()}")]
    for section, cols, rows in tables_of(data):
        cols, rows = cols[:6], [r[:6] for r in rows[:40]]
        blocks += [("h", section.replace("_", " ").title()),
                   ("table", [[c.replace("_", " ").title() for c in cols], *rows])]
    return pdf_response(f"bi-{name}.pdf", f"{name.replace('-', ' ').title()} report", blocks)


@bp.get("/risk")
@require("risk:read")
def risk():
    year = year_from_request()
    ids = visible_student_ids()
    items = compute_risks(year, student_ids=ids)
    level, class_id = request.args.get("level"), request.args.get("class_id", type=int)
    items = [r for r in items if (not level or r["level"] == level) and (not class_id or r["class_id"] == class_id)]
    page = max(request.args.get("page", 1, type=int), 1)
    size = min(max(request.args.get("page_size", 15, type=int), 1), 500)
    return {"items": items[(page - 1) * size: page * size], "total": len(items), "page": page, "page_size": size}


@bp.get("/forecasts")
@require("bi:read")
def forecasts():
    year = year_from_request()
    return {"enrollment": enrollment_forecast(), "revenue": revenue_forecast(), "capacity": capacity_baseline(year["id"])}


class Simulation(Schema):
    changes: list[int] = Field([50, 100, -50], min_length=1, max_length=6)
    class_size: int | None = Field(None, ge=5, le=60)
    teacher_hours: float | None = Field(None, ge=5, le=40)


@bp.post("/forecasts/simulate")
@require("bi:read")
def simulation():
    data = body(Simulation)
    base = capacity_baseline(year_from_request()["id"])
    result = {"base": base, "scenarios": [simulate(base, max(-100000, min(c, 100000)), data["class_size"], data["teacher_hours"])
                                          for c in data["changes"]]}
    g.pop("school_id")  # a simulation changes no data
    return result


@bp.get("/recommendations")
@require("bi:read")
def recommendation_list():
    return {"items": recommendations(d.Filters())}


@bp.get("/dashboard")
@require()
def home():
    """Personal home page for teachers, parents and students."""
    role, year = g.user["role"], active_year()
    if role not in ("teacher", "parent", "student"):
        raise forbidden("Use the analytics dashboards for this role")
    cond, ids = student_condition()
    students = db().query(f"""SELECT s.id, s.first_name, s.last_name, s.class_id, c.name AS class_name FROM students s
        LEFT JOIN classes c ON c.id = s.class_id WHERE s.school_id = ? AND s.status = 'active' AND {cond} ORDER BY s.first_name""",
                          [g.school_id, *ids])
    sids = [s["id"] for s in students]
    slots = timetable_slots(year["id"])
    weekday = __import__("datetime").date.fromisoformat(today()).isoweekday()
    if role == "teacher":
        classes = teacher_class_ids(year["id"])
        mine = [s for s in slots if s["teacher_id"] == teacher_id()]
        evaluations = db().query("""SELECT e.id, e.title, e.date, c.name AS class_name, s.name AS subject,
            (SELECT COUNT(*) FROM grades g WHERE g.evaluation_id = e.id) AS graded FROM evaluations e JOIN classes c ON c.id = e.class_id
            JOIN subjects s ON s.id = e.subject_id WHERE e.school_id = ? AND e.teacher_id = ? AND e.academic_year_id = ?
            ORDER BY e.date DESC, e.id DESC LIMIT 6""", (g.school_id, teacher_id(), year["id"]))
        risks = compute_risks(year, student_ids=sids)
        return {"kpis": {"classes": len(classes), "students": len(sids),
                         "weekly_sessions": len(mine), "at_risk": sum(r["level"] != "low" for r in risks)},
                "today": [s for s in mine if s["day"] == weekday], "evaluations": evaluations,
                "at_risk": [r for r in risks if r["level"] != "low"][:8],
                "class_sizes": db().query(f"""SELECT c.id, c.name, COUNT(s.id) AS students FROM classes c LEFT JOIN students s
                    ON s.class_id = c.id AND s.status = 'active' WHERE c.id IN ({marks(classes)}) GROUP BY c.id, c.name ORDER BY c.name""", classes)}
    averages = student_averages(grade_sums(year["id"], student_ids=sids))
    att = attendance_by_student(year["id"], student_ids=sids)
    money = {}
    if role == "parent":
        sql, params = invoices_view()
        for r in db().query(f"""SELECT student_id, SUM(balance) AS outstanding, SUM(CASE WHEN status = 'overdue' THEN balance ELSE 0 END) AS overdue
                FROM ({sql} WHERE v.academic_year_id = ? AND v.student_id IN ({marks(sids)})) AS t GROUP BY student_id""", [*params, year["id"], *sids]):
            money[r["student_id"]] = r
    for s in students:
        a = averages.get(s["id"])
        s.update(average=a and a["general"], attendance=att.get(s["id"]), money=money.get(s["id"]),
                 today=[x for x in slots if x["class_id"] == s["class_id"] and x["day"] == weekday],
                 recent_grades=db().query("""SELECT e.date, sj.name AS subject, e.title, g.score FROM grades g JOIN evaluations e ON e.id = g.evaluation_id
                     JOIN subjects sj ON sj.id = e.subject_id WHERE g.student_id = ? AND e.academic_year_id = ? ORDER BY e.date DESC, e.id DESC LIMIT 5""",
                                          (s["id"], year["id"])))
    return {"children": students}
