"""End-to-end business flows: data entered by one role changes analytics seen by another."""
import io

from app.analytics.forecasting import linear_fit, simulate
from app.analytics.metrics import timetable_conflicts
from app.analytics.risk import level_of, score_student
from conftest import TODAY


def star(sql):
    return sql("SELECT id, class_id, parent_id FROM students WHERE first_name = 'Ahmed' AND last_name = 'Ben Ali' AND school_id = 1")[0]


def test_teacher_grade_updates_average_parent_view_and_bi(login, sql):
    teacher, parent, director = login("teacher"), login("parent"), login("director")
    s = star(sql)
    before = parent.ok(f"/students/{s['id']}")["grades"]["general"]
    bi_before = director.ok("/analytics/academic")["kpis"]["average_grade"]
    r = teacher.post("/evaluations", {"class_id": s["class_id"], "subject_id": 1, "term": 1, "title": "Quiz", "date": TODAY, "coefficient": 5})
    assert r.status_code == 201, r.get_json()
    book = teacher.ok(f"/evaluations/{r.get_json()['id']}/grades")
    assert book["editable"]
    payload = [{"student_id": x["student_id"], "score": 20} for x in book["items"]]
    assert teacher.put(f"/evaluations/{r.get_json()['id']}/grades", {"grades": payload}).status_code == 200
    assert parent.ok(f"/students/{s['id']}")["grades"]["general"] > before
    assert director.ok("/analytics/academic")["kpis"]["average_grade"] > bi_before
    assert any(n["type"] == "grade" for n in parent.ok("/notifications")["items"])
    assert teacher.put(f"/evaluations/{r.get_json()['id']}/grades", {"grades": [{"student_id": s["id"], "score": 21}]}).status_code == 422


def test_payment_updates_finance_dashboard(login):
    accountant, director = login("accountant"), login("director")
    before = director.ok("/analytics/financial")["kpis"]
    inv = accountant.ok("/invoices?status=overdue")["items"][0]
    pay = {"invoice_id": inv["id"], "amount": inv["balance"], "paid_on": TODAY, "method": "cash"}
    assert accountant.post("/payments", {**pay, "amount": inv["balance"] + 1}).status_code == 422
    assert accountant.post("/payments", pay).status_code == 201
    after = director.ok("/analytics/financial")["kpis"]
    assert round(after["collected"] - before["collected"], 3) == inv["balance"]
    assert after["overdue_count"] == before["overdue_count"] - 1
    assert accountant.ok(f"/invoices/{inv['id']}")["invoice"]["status"] == "paid"


def test_invoice_statuses_and_fee_generation(login):
    c = login("accountant")
    r = c.post("/fees", {"name": "Science trip", "level": "9th Grade", "amount": 100, "due_date": "2026-12-20"})
    assert r.status_code == 201 and r.get_json()["invoices"] > 0
    inv = c.ok(f"/invoices?fee_id={r.get_json()['id']}")["items"][0]
    assert inv["status"] == "pending"
    c.post("/payments", {"invoice_id": inv["id"], "amount": 40, "paid_on": TODAY, "method": "card"})
    assert c.ok(f"/invoices/{inv['id']}")["invoice"]["status"] == "partially_paid"
    assert c.post(f"/fees/{r.get_json()['id']}/invoices").get_json()["invoices"] == 0  # no duplicates


def test_attendance_updates_rate_and_risk(login, sql):
    teacher, admin = login("teacher"), login("admin")
    cls = star(sql)["class_id"]
    roster = teacher.ok(f"/attendance/roster?class_id={cls}&date=2026-11-27")["items"]
    target = next(r for r in roster if r["first_name"] != "Ahmed")["student_id"]
    before = admin.ok(f"/students/{target}")
    for day in ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"]:
        r = teacher.post("/attendance", {"class_id": cls, "date": day, "records": [{"student_id": target, "status": "absent"}]})
        assert r.status_code == 200, r.get_json()
    after = admin.ok(f"/students/{target}")
    assert after["attendance"]["rate"] < before["attendance"]["rate"]
    assert after["risk"]["score"] > before["risk"]["score"]
    assert teacher.post("/attendance", {"class_id": cls, "date": "2026-12-15", "records": [{"student_id": target, "status": "present"}]}).status_code == 422


def test_attendance_rate_definition(login, sql):
    s = star(sql)
    att = login("admin").ok(f"/students/{s['id']}")["attendance"]
    assert att["rate"] == round(100 * (att["present"] + att["late"]) / att["total"], 1)


def test_early_warning_flags_the_scripted_student(login, sql):
    d = login("director").ok("/analytics/early-warning?page_size=500")
    first = next(i for i in d["items"] if i["student"] == "Ahmed Ben Ali")
    assert first["level"] == "high" and first["absences"] == 12 and first["lates"] == 5 and len(first["reasons"]) >= 4
    assert first["score"] == round(sum(first["components"].values()))
    assert sql("SELECT COUNT(*) AS n FROM risk_scores")[0]["n"] > 0


def test_risk_score_is_transparent_and_bounded():
    good = score_student(15, 98, 0, 0, 15, 14)
    bad = score_student(5, 60, 20, 12, 5, 10)
    assert good["score"] == 0 and good["level"] == "low" and not good["reasons"]
    assert bad["score"] == 100 and bad["level"] == "high"
    assert score_student(10, 95, 0, 0, None, None)["score"] == 20
    assert score_student(None, None, 0, 0, None, None)["missing"]
    assert [level_of(x) for x in (0, 30, 31, 60, 61, 100)] == ["low", "low", "medium", "medium", "high", "high"]


def test_forecasting_math():
    fit = linear_fit([700, 760, 820])
    assert round(fit["predict"](3)) == 880 and fit["r2"] == 1
    assert linear_fit([5]) is None
    base = {"students": 850, "classes": 29, "teachers": 40, "rooms": 30, "class_size": 30, "weekly_hours_per_class": 28,
            "teacher_hours": 18, "room_hours": 30}
    s = simulate(base, 50)
    assert (s["students"], s["required_classes"], s["estimated_teachers"], s["required_rooms"]) == (900, 30, 47, 30)
    assert simulate(base, -5000)["students"] == 0


def test_simulation_endpoint(login):
    r = login("director").post("/forecasts/simulate", {"changes": [100]})
    assert r.status_code == 200 and r.get_json()["scenarios"][0]["students"] == r.get_json()["base"]["students"] + 100


def test_conflict_detection_and_rejection(login):
    a = {"id": 1, "day": 1, "start_time": "10:00", "end_time": "11:00", "teacher_id": 1, "room_id": 1, "class_id": 1,
         "teacher": "A", "room": "R", "class_name": "7A", "subject": "M"}
    b = {**a, "id": 2, "class_id": 2, "room_id": 2, "class_name": "8B"}
    assert [c["type"] for c in timetable_conflicts([a, b])] == ["Teacher"]
    assert not timetable_conflicts([a, {**b, "start_time": "11:00", "end_time": "12:00"}])
    admin = login("admin")
    data = admin.ok("/timetable")
    assert data["conflicts"]
    s = data["items"][0]
    slot = {k: s[k] for k in ("class_id", "subject_id", "teacher_id", "room_id", "day", "start_time", "end_time")}
    assert admin.post("/timetable", slot).status_code == 409
    forced = admin.post("/timetable?force=true", slot)
    assert forced.status_code == 201 and forced.get_json()["conflicts"]


def test_student_crud_search_pagination_export_import(login):
    admin = login("admin")
    total = admin.ok("/students?status=active")["total"]
    r = admin.post("/students", {"first_name": "=Zed", "last_name": "Testcase", "gender": "M", "date_of_birth": "2014-02-03",
                                 "enrollment_date": "2026-11-01", "class_id": 1})
    sid = r.get_json()["id"]
    assert admin.ok("/students?q=testcase")["total"] == 1
    assert admin.ok("/students?status=active")["total"] == total + 1
    assert admin.ok("/analytics/general")["kpis"]["students"] == 205
    assert "'=Zed" in admin.get("/students?format=csv&q=testcase").get_data(as_text=True)
    page = admin.ok("/students?page=2&page_size=10&sort=-name")
    assert len(page["items"]) == 10 and page["page"] == 2
    assert admin.delete(f"/students/{sid}").status_code == 200
    assert admin.ok("/analytics/general")["kpis"]["students"] == 204
    bad = "first_name,last_name,date_of_birth,gender\nA,B,2014-01-01,F\nC,D,not-a-date,F\n"
    assert admin.post("/students/import", {"csv": bad}).status_code == 422
    good = "first_name,last_name,date_of_birth,gender,class_name\nA,Imported,2014-01-01,F,7A\n"
    assert admin.post("/students/import", {"csv": good}).get_json() == {"imported": 1}
    assert admin.ok("/students?q=imported")["total"] == 1


def test_validation_errors_are_422_with_fields(login):
    admin = login("admin")
    r = admin.post("/students", {"first_name": "", "unexpected": 1})
    assert r.status_code == 422 and "first_name" in r.get_json()["fields"]
    assert admin.patch("/classes/1", {"capacity": -2}).status_code == 422
    assert admin.post("/subjects", {"name": "Maths 2", "code": "MATH"}).status_code == 409
    assert admin.delete("/classes/1").status_code == 409
    assert admin.get("/students/999999").status_code == 404
    assert admin.get("/nope").status_code == 404


def test_report_card_publication_and_pdf(login, sql):
    admin, parent, teacher = login("admin"), login("parent"), login("teacher")
    s = star(sql)
    assert parent.get(f"/report-cards/{s['id']}?term=1").status_code == 403
    assert teacher.put(f"/report-cards/{s['id']}", {"term": 1, "subject_comments": {"1": "Needs support"}}).status_code == 200
    assert teacher.put(f"/report-cards/{s['id']}", {"term": 1, "published": True}).status_code == 403
    assert admin.put(f"/report-cards/{s['id']}", {"term": 1, "general_comment": "Meet soon", "published": True}).status_code == 200
    card = parent.ok(f"/report-cards/{s['id']}?term=1")
    assert card["rank"]["of"] > 1 and any(x["comment"] == "Needs support" for x in card["subjects"])
    weights = sum(x["coefficient"] for x in card["subjects"])
    assert abs(card["general_average"] - sum(x["average"] * x["coefficient"] for x in card["subjects"]) / weights) < 0.02
    pdf = parent.get(f"/report-cards/{s['id']}/pdf?term=1")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")


def test_messages_announcements_and_read_tracking(login):
    parent, admin, director = login("parent"), login("admin"), login("director")
    before = director.ok("/analytics/communication")["kpis"]
    admin_id = next(r["id"] for r in parent.ok("/messages/recipients")["items"] if r["role"] == "school_admin")
    r = parent.post("/messages", {"recipient_id": admin_id, "subject": "Help", "body": "Please", "kind": "complaint"})
    assert r.status_code == 201
    mid = r.get_json()["id"]
    assert director.ok("/analytics/communication")["kpis"]["complaints"] == before["complaints"] + 1
    assert admin.post(f"/messages/{mid}/read").status_code == 200
    assert admin.post(f"/messages/{mid}/resolve").status_code == 200
    assert director.post(f"/messages/{mid}/read").status_code == 404
    aid = admin.post("/announcements", {"title": "Staff only", "body": "x", "audience": "teachers"}).get_json()["id"]
    assert aid not in [a["id"] for a in parent.ok("/announcements?page_size=100")["items"]]
    assert aid in [a["id"] for a in login("teacher").ok("/announcements?page_size=100")["items"]]


def test_academic_year_switch_keeps_history(login):
    admin = login("admin")
    years = admin.ok("/academic-years")["items"]
    assert admin.ok(f"/analytics/general?year_id={years[1]['id']}")["kpis"]["students"] == 163
    assert admin.post(f"/academic-years/{years[1]['id']}/activate", {}).status_code == 200
    assert admin.ok("/analytics/general")["kpis"]["students"] == 163
    admin.post(f"/academic-years/{years[0]['id']}/activate", {})
    assert admin.ok("/analytics/general")["kpis"]["students"] == 204


def test_all_dashboards_filters_and_exports(login):
    director = login("director")
    meta = director.ok("/meta")
    names = ["general", "financial", "academic", "attendance", "teachers", "enrollment", "communication", "resources",
             "early-warning", "strategic"]
    for name in names:
        director.ok(f"/analytics/{name}")
        director.ok(f"/analytics/{name}?class_id={meta['classes'][0]['id']}&term=1&subject_id={meta['subjects'][0]['id']}")
        director.ok(f"/analytics/{name}?level=9th%20Grade&from=2026-10-01&to=2026-10-31")
        director.ok(f"/analytics/{name}?year_id={meta['years'][2]['id']}")
        assert director.get(f"/analytics/{name}/export").data.startswith(b"%PDF")
        assert director.get(f"/analytics/{name}/export?format=csv").status_code == 200
    assert director.ok("/analytics/general?class_id=1")["kpis"]["students"] == 26
    assert director.get("/analytics/unknown").status_code == 404


def test_every_role_home_and_list_endpoints(login):
    for who in ["teacher", "parent", "student"]:
        c = login(who)
        for url in ["/dashboard", "/meta", "/students", "/timetable", "/attendance", "/grades", "/announcements", "/subjects", "/notifications"]:
            c.ok(url)
    admin = login("admin")
    for url in ["/school", "/users", "/teachers?workload=overloaded", "/teachers/1", "/classes", "/classes/1", "/rooms", "/fees",
                "/payments", "/attendance/summary?repeated=true", "/risk", "/forecasts", "/recommendations", "/audit-logs",
                "/messages?box=sent", "/payments/report", "/invoices?unpaid=1", "/grades?term=1", "/evaluations"]:
        r = admin.get(url)
        assert r.status_code == 200, (url, r.get_data(as_text=True)[:200])


def test_audit_log_records_actions(login):
    admin = login("admin")
    admin.post("/subjects", {"name": "Robotics", "code": "ROB"})
    entry = admin.ok("/audit-logs?q=subject")["items"][0]
    assert entry["action"] == "created subject" and entry["user_name"] and entry["ip"]


def test_user_creation_links_record(login, sql):
    admin = login("admin")
    free = sql("SELECT MAX(id) AS i FROM students WHERE school_id = 1 AND user_id IS NULL AND status = 'active'")[0]["i"]
    r = admin.post("/users", {"email": "new@demo.edu", "full_name": "New Student", "role": "student", "password": "Another#Pass1", "record_id": free})
    assert r.status_code == 201, r.get_json()
    assert login("new@demo.edu", "Another#Pass1").ok("/students")["total"] == 1
