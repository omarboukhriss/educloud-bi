"""One builder per BI dashboard. All values are aggregated from operational tables at request time."""
from collections import defaultdict

from flask import g, request

from ..api.finance import invoices_view
from ..db import db
from ..errors import invalid, not_found
from ..scope import year_from_request
from ..util import marks, pct, r2, today
from .averages import coefficients, grade_sums, mean, student_averages
from .forecasting import (capacity_baseline, enrollment_forecast, enrollment_history, revenue_by_year, revenue_forecast, simulate)
from .metrics import (DAYS, PASS_MARK, REPEATED_ABSENCE_THRESHOLD, ROOM_HOURS_PER_WEEK, UNDERUSED_ROOM_PCT, WORKLOAD_SQL,
                      attendance_by_student, attendance_grouped, attendance_totals, class_occupancy, timetable_conflicts,
                      timetable_slots)
from .risk import compute_risks, previous_year


class Filters:
    """Global BI filters: academic year, term, class, level, subject and date range."""

    def __init__(self):
        a = request.args
        self.year = year_from_request()
        self.term = a.get("term", type=int)
        self.class_id = a.get("class_id", type=int)
        self.level = a.get("level") or None
        self.subject_id = a.get("subject_id", type=int)
        self.date_from = a.get("from") or None
        self.date_to = a.get("to") or None
        if self.term and self.term not in (1, 2, 3):
            raise invalid("Term must be 1, 2 or 3", "term")
        # A term narrows date-based facts (attendance, payments) to the term's months.
        if self.term:
            y0, y1 = self.year["start_date"][:4], self.year["end_date"][:4]
            start, end = {1: (self.year["start_date"], f"{y0}-12-31"), 2: (f"{y1}-01-01", f"{y1}-03-31"),
                          3: (f"{y1}-04-01", self.year["end_date"])}[self.term]
            self.date_from, self.date_to = max(start, self.date_from or start), min(end, self.date_to or end)
        self.classes = class_occupancy(self.year["id"])
        if self.class_id and not any(c["id"] == self.class_id for c in self.classes):
            raise not_found("Class")
        self.classes = [c for c in self.classes if (not self.class_id or c["id"] == self.class_id)
                        and (not self.level or c["level"] == self.level)]
        # None = no class restriction
        self.class_ids = [c["id"] for c in self.classes] if (self.class_id or self.level) else None
        self.names = {c["id"]: c["name"] for c in self.classes}

    @property
    def key(self):
        return (self.year["id"], self.term, self.class_id, self.level, self.subject_id, self.date_from, self.date_to)

    def attendance(self):
        return {"class_ids": self.class_ids, "date_from": self.date_from, "date_to": self.date_to}

    def grades(self, **extra):
        rows = grade_sums(self.year["id"], term=self.term, subject_id=self.subject_id, date_from=self.date_from, date_to=self.date_to,
                          student_ids=self.student_ids() if self.class_ids is not None else None, **extra)
        return rows

    def student_ids(self):
        ids = self.class_ids
        where, params = "", []
        if ids is not None:
            where, params = f" AND class_id IN ({marks(ids)})", ids
        return [r["student_id"] for r in db().query(
            f"SELECT student_id FROM enrollments WHERE school_id = ? AND academic_year_id = ? AND withdrawn_on IS NULL{where}",
            [g.school_id, self.year["id"], *params])]

    def invoices(self, extra="1 = 1", params=()):
        sql, base = invoices_view()
        where, values = ["v.academic_year_id = ?"], [self.year["id"]]
        if self.class_ids is not None:
            where.append(f"""v.student_id IN (SELECT student_id FROM enrollments WHERE academic_year_id = ? AND class_id IN ({marks(self.class_ids)}))""")
            values += [self.year["id"], *self.class_ids]
        # Date range / term applies to due dates for invoices.
        if self.date_from:
            where.append("v.due_date >= ?")
            values.append(self.date_from)
        if self.date_to:
            where.append("v.due_date <= ?")
            values.append(self.date_to)
        return f"{sql} WHERE {' AND '.join(where)} AND {extra}", [*base, *values, *params]


def finance_totals(f):
    sql, params = f.invoices()
    t = db().one(f"""SELECT COALESCE(SUM(amount), 0) AS expected, COALESCE(SUM(paid), 0) AS collected,
        COALESCE(SUM(balance), 0) AS outstanding, SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END) AS overdue_count,
        COALESCE(SUM(CASE WHEN status = 'overdue' THEN balance ELSE 0 END), 0) AS overdue_amount FROM ({sql}) AS t""", params)
    t["overdue_count"] = t["overdue_count"] or 0
    t["collection_rate"] = pct(t["collected"], t["expected"])
    return t


def monthly_payments(f):
    sql, params = f.invoices()
    return db().query(f"""SELECT substr(p.paid_on, 1, 7) AS label, SUM(p.amount) AS value FROM payments p
        JOIN ({sql}) AS v ON v.id = p.invoice_id GROUP BY substr(p.paid_on, 1, 7) ORDER BY 1""", params)


def month_attendance(f):
    return [{"label": r["month"], "value": r["rate"], "absent": r["absent"], "excused": r["excused"], "late": r["late"]}
            for r in attendance_grouped({"month": "substr(a.date, 1, 7)"}, f.year["id"], **f.attendance())]


def term_trend(f):
    """Average grade per term across all academic years."""
    where, params = ["e.school_id = ?", "y.start_date <= ?"], [g.school_id, f.year["start_date"]]
    if f.class_ids is not None:
        where.append(f"e.class_id IN ({marks(f.class_ids)})")
        params += f.class_ids
    if f.subject_id:
        where.append("e.subject_id = ?")
        params.append(f.subject_id)
    rows = db().query(f"""SELECT y.name, e.term, SUM(g.score * e.coefficient) / SUM(e.coefficient) AS value FROM grades g
        JOIN evaluations e ON e.id = g.evaluation_id JOIN academic_years y ON y.id = e.academic_year_id
        WHERE {' AND '.join(where)} GROUP BY y.name, y.start_date, e.term ORDER BY y.start_date, e.term""", params)
    return [{"label": f"{r['name'][2:4]}/{r['name'][-2:]} T{r['term']}", "value": r2(r["value"])} for r in rows]


def enrolled(f):
    return sum(c["students"] for c in f.classes)


def growth():
    h = enrollment_history()
    return h, (pct(h[-1]["value"] - h[-2]["value"], h[-2]["value"]) if len(h) > 1 else None)


def alerts(f, risks):
    out = []
    over = [c for c in f.classes if c["status"] == "overloaded"]
    if over:
        out.append({"severity": "high", "text": f"{len(over)} overloaded class(es): " + ", ".join(c["name"] for c in over), "link": "/classes"})
    high = sum(r["level"] == "high" for r in risks)
    watch = sum(r["indicators"]["academic_failure"]["level"] != "low" for r in risks)
    if high or watch:
        out.append({"severity": "high" if high else "medium", "text": f"{watch} student(s) at academic risk, {high} at high overall risk",
                    "link": "/bi/early-warning"})
    fin = finance_totals(f)
    if fin["overdue_count"]:
        out.append({"severity": "medium", "text": f"{fin['overdue_count']} overdue payments ({fin['overdue_amount']:,.0f} DT)", "link": "/bi/financial"})
    heavy = [t for t in workloads(f.year["id"]) if t["workload"] == "overloaded"]
    if heavy:
        out.append({"severity": "medium", "text": f"{len(heavy)} teacher(s) overloaded", "link": "/teachers"})
    conflicts = timetable_conflicts(timetable_slots(f.year["id"]))
    if conflicts:
        out.append({"severity": "high", "text": f"{len(conflicts)} timetable conflict(s)", "link": "/timetable"})
    return out


def workloads(year_id):
    return db().query(f"SELECT * FROM ({WORKLOAD_SQL}) AS t WHERE t.status = 'active' ORDER BY t.hours DESC, t.last_name", (year_id, g.school_id))


def by_level(classes):
    levels = defaultdict(int)
    for c in classes:
        levels[c["level"]] += c["students"]
    return [{"label": k, "value": v} for k, v in sorted(levels.items())]


def general(f):
    averages = student_averages(f.grades())
    att = attendance_totals(f.year["id"], **f.attendance())
    fin = finance_totals(f)
    history, rate = growth()
    risks = compute_risks(f.year, class_ids=f.class_ids)
    count = db().scalar
    return {
        "kpis": {"students": enrolled(f), "teachers": count("SELECT COUNT(*) FROM teachers WHERE school_id = ? AND status = 'active'", (g.school_id,)),
                 "classes": len(f.classes), "parents": count("SELECT COUNT(*) FROM parents WHERE school_id = ?", (g.school_id,)),
                 "average_grade": r2(mean(a["general"] for a in averages.values())), "attendance_rate": att["rate"],
                 "collection_rate": fin["collection_rate"], "revenue": fin["collected"], "outstanding": fin["outstanding"],
                 "enrollment_growth": rate},
        "students_by_level": by_level(f.classes),
        "students_by_class": [{"label": c["name"], "students": c["students"], "capacity": c["capacity"]} for c in f.classes],
        "enrollment_by_year": history, "attendance_by_month": month_attendance(f), "performance_by_term": term_trend(f),
        "payments_by_month": monthly_payments(f), "alerts": alerts(f, risks)}


def financial(f):
    sql, params = f.invoices()
    status = db().query(f"""SELECT status AS label, COUNT(*) AS count, SUM(amount) AS amount, SUM(balance) AS balance
        FROM ({sql}) AS t GROUP BY status ORDER BY status""", params)
    osql, oparams = f.invoices("v.status = 'overdue'")
    overdue = db().query(osql, oparams)
    from datetime import date
    now = date.fromisoformat(today())
    buckets = {"1-30 days": 0, "31-60 days": 0, "61-90 days": 0, "Over 90 days": 0}
    accounts = {}
    for i in overdue:
        days = (now - date.fromisoformat(i["due_date"])).days
        name = "1-30 days" if days <= 30 else "31-60 days" if days <= 60 else "61-90 days" if days <= 90 else "Over 90 days"
        buckets[name] += i["balance"]
        acc = accounts.setdefault(i["student_id"], {"student_id": i["student_id"], "student": i["student"], "parent": i["parent"],
                                                    "invoices": 0, "balance": 0, "days": 0})
        acc["invoices"] += 1
        acc["balance"] += i["balance"]
        acc["days"] = max(acc["days"], days)
    forecast = revenue_forecast()
    return {"kpis": finance_totals(f), "monthly_revenue": monthly_payments(f), "revenue_by_year": forecast["by_year"], "status": status,
            "overdue_aging": [{"label": k, "value": r2(v, 3)} for k, v in buckets.items()],
            "top_overdue": sorted(accounts.values(), key=lambda a: -a["balance"])[:10], "forecast": forecast}


def academic(f):
    rows = f.grades()
    coefs = coefficients()
    averages = student_averages(rows, coefs)
    generals = [a["general"] for a in averages.values() if a["general"] is not None]
    passed = sum(v >= PASS_MARK for v in generals)
    placement = {r["student_id"]: r["class_id"] for r in db().query(
        "SELECT student_id, class_id FROM enrollments WHERE school_id = ? AND academic_year_id = ?", (g.school_id, f.year["id"]))}
    per_class = defaultdict(list)
    per_subject = defaultdict(list)
    for sid, a in averages.items():
        per_class[placement.get(sid)].append(a["general"])
        for subject, value in a["subjects"].items():
            per_subject[subject].append(value)
    subjects = {r["id"]: r["name"] for r in db().query("SELECT id, name FROM subjects WHERE school_id = ?", (g.school_id,))}
    bands = [("0-8", 0, 8), ("8-10", 8, 10), ("10-12", 10, 12), ("12-14", 12, 14), ("14-16", 14, 16), ("16-20", 16, 20.01)]
    risks = compute_risks(f.year, class_ids=f.class_ids)
    declining = [r for r in risks if r["previous_average"] is not None and r["recent_average"] is not None
                 and r["previous_average"] - r["recent_average"] >= 1]
    return {"kpis": {"average_grade": r2(mean(generals)), "pass_rate": pct(passed, len(generals)),
                     "failure_rate": pct(len(generals) - passed, len(generals)), "graded_students": len(generals),
                     "students_at_risk": sum(r["indicators"]["academic_failure"]["level"] != "low" for r in risks)},
            "by_subject": sorted(({"label": subjects[k], "value": r2(mean(v))} for k, v in per_subject.items()), key=lambda x: -x["value"]),
            "by_class": sorted(({"label": f.names.get(k, "-"), "value": r2(mean(v))} for k, v in per_class.items() if k in f.names), key=lambda x: x["label"]),
            "by_term": term_trend(f),
            "pass_fail": [{"label": "Pass", "value": passed}, {"label": "Fail", "value": len(generals) - passed}],
            "distribution": [{"label": n, "value": sum(lo <= v < hi for v in generals)} for n, lo, hi in bands],
            "declining": sorted(declining, key=lambda r: r["recent_average"] - r["previous_average"])[:15]}


def correlation(points):
    if len(points) < 3:
        return None
    xs, ys = [p["x"] for p in points], [p["y"] for p in points]
    mx, my = mean(xs), mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    return r2(num / den) if den else None


def attendance(f):
    year = f.year["id"]
    totals = attendance_totals(year, **f.attendance())
    per_student = attendance_by_student(year, **f.attendance())
    names = {r["id"]: r for r in db().query("""SELECT s.id, s.first_name || ' ' || s.last_name AS student, c.name AS class_name FROM students s
        JOIN enrollments e ON e.student_id = s.id AND e.academic_year_id = ? JOIN classes c ON c.id = e.class_id WHERE s.school_id = ?""",
                                            (year, g.school_id))}
    worst = sorted(({**names[k], **v} for k, v in per_student.items() if k in names), key=lambda r: (-(r["absent"] + r["excused"]), r["student"]))
    by_class = [{**r, "label": f.names.get(r["class_id"], "-")} for r in attendance_grouped({"class_id": "a.class_id"}, year, **f.attendance())
                if r["class_id"] in f.names]
    heat = attendance_grouped({"class_id": "a.class_id", "month": "substr(a.date, 1, 7)"}, year, **f.attendance())
    averages = student_averages(f.grades())
    points = [{"x": v["rate"], "y": averages[k]["general"], "label": names.get(k, {}).get("student", "")}
              for k, v in per_student.items() if k in averages and averages[k]["general"] is not None]
    return {"kpis": {"attendance_rate": totals["rate"], "total_absences": totals["absent"] + totals["excused"],
                     "excused": totals["excused"], "unexcused": totals["absent"], "late": totals["late"],
                     "repeated_students": sum(v["absent"] >= REPEATED_ABSENCE_THRESHOLD for v in per_student.values())},
            "by_month": month_attendance(f), "by_class": by_class,
            "heatmap": [{"row": f.names[r["class_id"]], "col": r["month"], "value": r["rate"]} for r in heat if r["class_id"] in f.names],
            "top_students": worst[:15], "repeated": [r for r in worst if r["absent"] >= REPEATED_ABSENCE_THRESHOLD][:25],
            "vs_performance": points, "correlation": correlation(points)}


def teachers(f):
    rows = workloads(f.year["id"])
    if f.subject_id:
        keep = {r["teacher_id"] for r in db().query("SELECT teacher_id FROM teacher_subjects WHERE school_id = ? AND subject_id = ?",
                                                    (g.school_id, f.subject_id))}
        rows = [r for r in rows if r["id"] in keep]
    items = [{"id": t["id"], "label": f"{t['first_name'][0]}. {t['last_name']}", "name": f"{t['first_name']} {t['last_name']}",
              "hours": t["hours"], "target": t["target_hours"], "absences": t["absences"], "workload": t["workload"], "classes": t["classes"]}
             for t in rows]
    by_subject = db().query("""SELECT s.name AS label, COUNT(ts.teacher_id) AS value FROM subjects s
        LEFT JOIN teacher_subjects ts ON ts.subject_id = s.id WHERE s.school_id = ? GROUP BY s.id, s.name ORDER BY s.name""", (g.school_id,))
    dist = [{"label": k.title(), "value": sum(t["workload"] == k for t in items)} for k in ("underloaded", "normal", "overloaded")]
    return {"kpis": {"teachers": len(items), "average_hours": r2(mean(t["hours"] for t in items), 1),
                     "overloaded": dist[2]["value"], "underloaded": dist[0]["value"], "absences": sum(t["absences"] for t in items)},
            "teachers": items, "by_subject": by_subject, "distribution": dist}


def enrollment(f):
    year, prev = f.year, previous_year(f.year)

    def ids(y, withdrawn=None):
        extra = "" if withdrawn is None else f" AND withdrawn_on IS {'NOT ' if withdrawn else ''}NULL"
        where, params = "", []
        if f.class_ids is not None and y["id"] == year["id"]:
            where, params = f" AND class_id IN ({marks(f.class_ids)})", f.class_ids
        return {r["student_id"] for r in db().query(
            f"SELECT student_id FROM enrollments WHERE school_id = ? AND academic_year_id = ?{extra}{where}", [g.school_id, y["id"], *params])}

    current, gone = ids(year, False), ids(year, True)
    everyone = ids(year)
    before = ids(prev, False) if prev else set()
    returning = everyone & before
    cities = defaultdict(int)
    for r in db().query("SELECT id, city FROM students WHERE school_id = ?", (g.school_id,)):
        if r["id"] in current:
            cities[r["city"] or "Unknown"] += 1
    return {"kpis": {"enrolled": len(current), "new": len(current - before), "returning": len(current & before),
                     "withdrawals": len(gone), "renewal_rate": pct(len(returning), len(before))},
            "by_year": enrollment_history(), "by_level": by_level(f.classes),
            "by_city": sorted(({"label": k, "value": v} for k, v in cities.items()), key=lambda x: -x["value"]),
            "forecast": enrollment_forecast()}


def communication(f):
    where, params = ["school_id = ?", "created_at >= ?", "created_at <= ?"], [
        g.school_id, f.date_from or f.year["start_date"], (f.date_to or f.year["end_date"]) + " 23:59:59"]
    cond = " AND ".join(where)
    t = db().one(f"""SELECT COUNT(*) AS sent, SUM(CASE WHEN read_at IS NOT NULL THEN 1 ELSE 0 END) AS read,
        SUM(CASE WHEN kind = 'request' THEN 1 ELSE 0 END) AS requests, SUM(CASE WHEN kind = 'complaint' THEN 1 ELSE 0 END) AS complaints,
        SUM(CASE WHEN kind <> 'message' AND resolved = 0 THEN 1 ELSE 0 END) AS open_items FROM messages WHERE {cond}""", params)
    t = {k: v or 0 for k, v in t.items()}
    t["unread"], t["read_rate"] = t["sent"] - t["read"], pct(t["read"], t["sent"])
    months = db().query(f"""SELECT substr(created_at, 1, 7) AS label, COUNT(*) AS sent,
        SUM(CASE WHEN read_at IS NOT NULL THEN 1 ELSE 0 END) AS read FROM messages WHERE {cond}
        GROUP BY substr(created_at, 1, 7) ORDER BY 1""", params)
    # Parents who rarely read: private messages addressed to them plus announcements they should have seen.
    rows = db().query("""SELECT u.id, u.full_name AS parent,
        (SELECT COUNT(*) FROM messages m WHERE m.recipient_id = u.id) AS messages,
        (SELECT COUNT(*) FROM messages m WHERE m.recipient_id = u.id AND m.read_at IS NOT NULL) AS messages_read,
        (SELECT COUNT(*) FROM announcements a WHERE a.school_id = u.school_id AND a.audience IN ('all','parents') AND a.class_id IS NULL) AS announcements,
        (SELECT COUNT(*) FROM announcement_reads r JOIN announcements a ON a.id = r.announcement_id
           WHERE r.user_id = u.id AND a.audience IN ('all','parents') AND a.class_id IS NULL) AS announcements_read
        FROM users u WHERE u.school_id = ? AND u.role = 'parent' AND u.status = 'active'""", (g.school_id,))
    rare = []
    for r in rows:
        total = r["messages"] + r["announcements"]
        r["read_rate"] = pct(r["messages_read"] + r["announcements_read"], total)
        if total >= 3 and r["read_rate"] < 50:
            rare.append(r)
    return {"kpis": t, "by_month": months, "rare_readers": sorted(rare, key=lambda r: r["read_rate"])[:15]}


def resources(f):
    slots = timetable_slots(f.year["id"])

    def hours(s):
        h0, m0, h1, m1 = *map(int, s["start_time"].split(":")), *map(int, s["end_time"].split(":"))
        return (h1 * 60 + m1 - h0 * 60 - m0) / 60

    used, teaching, heat = defaultdict(float), defaultdict(float), defaultdict(set)
    for s in slots:
        used[s["room_id"]] += hours(s)
        teaching[s["teacher"]] += hours(s)
        heat[(s["day"], s["start_time"])].add(s["room_id"])
    rooms = db().query("SELECT id, name, kind, capacity FROM rooms WHERE school_id = ? ORDER BY name", (g.school_id,))
    for r in rooms:
        r["hours"] = round(used[r["id"]], 1)
        r["utilization"] = pct(r["hours"], ROOM_HOURS_PER_WEEK)
        r["label"] = r["name"]
    conflicts = timetable_conflicts(slots)
    return {"kpis": {"rooms": len(rooms), "average_utilization": r2(mean(r["utilization"] for r in rooms), 1),
                     "scheduled_hours": r2(sum(used.values()), 1), "conflicts": len(conflicts),
                     "underused": sum(r["utilization"] < UNDERUSED_ROOM_PCT for r in rooms)},
            "rooms": rooms, "teacher_hours": [{"label": k, "value": round(v, 1)} for k, v in sorted(teaching.items(), key=lambda x: -x[1])],
            "conflicts": conflicts,
            "heatmap": [{"row": DAYS[d], "col": t, "value": pct(len(v), len(rooms), 0)}
                        for (d, t), v in sorted(heat.items())]}


def early_warning(f):
    risks = compute_risks(f.year, class_ids=f.class_ids)
    count = lambda key, level: sum(r["indicators"][key]["level"] == level for r in risks)
    per_class = defaultdict(lambda: {"low": 0, "medium": 0, "high": 0})
    for r in risks:
        per_class[r["class_name"]][r["level"]] += 1
    level = request.args.get("risk_level")
    q = (request.args.get("q") or "").lower()
    shown = [r for r in risks if (not level or r["level"] == level) and q in r["student"].lower()]
    indicator = request.args.get("indicator")
    if indicator in ("academic_failure", "dropout", "payment"):
        shown = sorted((r for r in shown if r["indicators"][indicator]["level"] != "low"), key=lambda r: -r["indicators"][indicator]["score"])
    page = max(request.args.get("page", 1, type=int), 1)
    size = min(max(request.args.get("page_size", 12, type=int), 1), 500)
    return {"kpis": {"students": len(risks), **{k: sum(r["level"] == k for r in risks) for k in ("low", "medium", "high")},
                     **{f"{k}_flagged": count(k, "medium") + count(k, "high") for k in ("academic_failure", "dropout", "payment")}},
            "distribution": [{"label": k.title(), "value": sum(r["level"] == k for r in risks)} for k in ("low", "medium", "high")],
            "by_class": [{"label": k, **v} for k, v in sorted(per_class.items())],
            "items": shown[(page - 1) * size: page * size], "total": len(shown), "page": page, "page_size": size,
            "disclaimer": "Educational analytics indicator to support staff judgement. Not a medical, legal or definitive prediction."}


def strategic(f):
    from .recommendations import recommendations
    base = capacity_baseline(f.year["id"])
    return {"enrollment": enrollment_forecast(), "revenue": revenue_forecast(), "capacity": base,
            "scenarios": [simulate(base, d) for d in (50, 100, -50)], "recommendations": recommendations(f)}


BUILDERS = {"general": general, "financial": financial, "academic": academic, "attendance": attendance, "teachers": teachers,
            "enrollment": enrollment, "communication": communication, "resources": resources, "early-warning": early_warning,
            "strategic": strategic}
