"""Rule-based decision support. Each recommendation carries the evidence that triggered it."""
from ..util import r2
from .metrics import PASS_MARK
from .forecasting import capacity_baseline, enrollment_forecast
from .risk import compute_risks

ORDER = {"high": 0, "medium": 1, "low": 2}


def recommendations(f):
    from . import dashboards as d
    out = []

    def add(severity, category, title, evidence, action, link):
        out.append({"severity": severity, "category": category, "title": title, "evidence": evidence, "action": action, "link": link})

    for c in f.classes:
        if c["status"] == "overloaded":
            add("high", "Capacity", f"Class {c['name']} is above 100% capacity",
                f"{c['students']} students for {c['capacity']} places ({c['occupancy']:.0f}%).",
                "Consider opening an additional class or moving students to a parallel class.", "/classes")
        elif c["status"] == "underfilled":
            add("low", "Capacity", f"Class {c['name']} is under-filled",
                f"{c['students']} students for {c['capacity']} places ({c['occupancy']:.0f}%).",
                "Consider merging groups or adjusting next year's intake.", "/classes")
    risks = compute_risks(f.year, class_ids=f.class_ids)
    high = [r for r in risks if r["level"] == "high"]
    if high:
        add("high", "Student success", f"{len(high)} student(s) have a high risk score",
            "Highest: " + ", ".join(f"{r['student']} ({r['score']})" for r in high[:4]) + ".",
            "Organise early pedagogical intervention and contact the families.", "/bi/early-warning")
    res = d.resources(f)
    for room in res["rooms"]:
        if room["utilization"] < 25:
            add("low", "Resources", f"{room['name']} has low utilisation",
                f"{room['hours']} of 30 weekly hours used ({room['utilization']:.0f}%).",
                "Consider reallocating its timetable or using it for remedial sessions.", "/bi/resources")
    if res["conflicts"]:
        x = res["conflicts"][0]
        add("high", "Timetable", f"{len(res['conflicts'])} schedule conflict(s) to resolve",
            f"For example: {x['type'].lower()} {x['who']}, {x['day']} {x['time']}.", "Move one of the overlapping sessions.", "/timetable")
    load = d.teachers(f)
    average = load["kpis"]["average_hours"] or 0
    spare = [t for t in load["teachers"] if t["workload"] == "underloaded"]
    for t in (t for t in load["teachers"] if t["workload"] == "overloaded"):
        add("medium", "Staffing", f"{t['name']} has a significantly higher workload",
            f"{t['hours']:g} h per week against a target of {t['target']:g} h (school average {average:g} h).",
            "Redistribute classes" + (f"; {spare[0]['name']} has spare hours." if spare else " or plan a recruitment."), "/teachers")
    fin = d.finance_totals(f)
    if fin["overdue_count"]:
        add("high" if (fin["collection_rate"] or 100) < 80 else "medium", "Finance", "Follow up overdue fees",
            f"{fin['overdue_count']} overdue invoices, {fin['overdue_amount']:,.0f} DT; collection rate {fin['collection_rate']}%.",
            "Send reminders, starting with the largest accounts, and offer payment plans.", "/bi/financial")
    for item in d.academic(f)["by_subject"]:
        if item["value"] < PASS_MARK + 1:
            add("medium", "Academic", f"{item['label']} results are weak", f"School average {item['value']}/20.",
                "Plan support sessions and review the assessment approach.", "/bi/academic")
    for c in d.attendance(f)["by_class"]:
        if c["rate"] is not None and c["rate"] < 90:
            add("medium", "Attendance", f"Attendance is low in {c['label']}", f"{c['rate']}% attendance, {c['absent']} unexcused absences.",
                "Review causes with the homeroom teacher and parents.", "/bi/attendance")
    com = d.communication(f)["kpis"]
    if com["open_items"]:
        add("medium", "Communication", f"{com['open_items']} parent request(s) or complaint(s) still open",
            f"Message read rate: {com['read_rate']}%.", "Assign an owner and answer open items.", "/messages")
    forecast = enrollment_forecast(1)["forecast"]
    base = capacity_baseline(f.year["id"])
    if forecast and base["capacity"] and forecast[0]["value"] > base["capacity"] * 0.95:
        add("high", "Strategy", f"Forecast enrolment approaches or exceeds capacity in {forecast[0]['label']}",
            f"Estimated {forecast[0]['value']} students for {base['capacity']} places.",
            "Plan additional classes, rooms and teachers (see the capacity simulator).", "/bi/strategic")
    return sorted(out, key=lambda r: ORDER[r["severity"]])
