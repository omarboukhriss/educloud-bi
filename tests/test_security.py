"""Authentication, role-based access control and tenant isolation."""
import re

import pytest

from conftest import HEADERS, Client

ROLES = ["admin", "director", "teacher", "accountant", "parent", "student", "superadmin"]
PUBLIC = {"/api/auth/login", "/api/auth/logout", "/api/auth/forgot-password", "/api/auth/reset-password", "/api/health"}


def concrete(rule):
    return re.sub(r"<[^>]*name>", "general", re.sub(r"<int:\w+>", "1", rule))[4:]


def routes(app, methods):
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith("/api/") and rule.rule not in PUBLIC:
            for method in set(rule.methods) & set(methods):
                yield method, concrete(rule.rule)


def test_every_api_route_requires_authentication(app):
    client = Client(app)
    for method, url in routes(app, ["GET", "POST", "PUT", "PATCH", "DELETE"]):
        r = client.request(method, url.replace("<name>", "general"), json={})
        assert r.status_code == 401, (method, url, r.status_code)


def test_all_demo_accounts_sign_in(login):
    for who in ROLES:
        assert login(who).ok("/auth/me")["user"]["email"] == f"{who}@demo.edu"
    for who in ["admin", "director", "teacher", "accountant", "parent", "student"]:
        assert login(f"{who}@future.demo.edu").ok("/auth/me")["school"]["code"] == "FA"


def test_passwords_are_hashed_and_never_returned(login, sql):
    assert all(u["password_hash"].startswith(("scrypt:", "pbkdf2:")) for u in sql("SELECT password_hash FROM users"))
    assert "password" not in login("admin").get("/users?page_size=500").get_data(as_text=True)


def test_session_cookie_flags_and_logout(app):
    c = Client(app)
    r = c.post("/auth/login", {"email": "admin@demo.edu", "password": "EduDemo#2026"})
    assert "HttpOnly" in r.headers["Set-Cookie"] and "SameSite=Lax" in r.headers["Set-Cookie"]
    token = c.c.get_cookie("educloud_session").value
    assert c.post("/auth/logout").status_code == 200
    c.c.set_cookie("educloud_session", token)  # replaying the old token must fail
    assert c.get("/auth/me").status_code == 401


def test_login_is_rate_limited(app):
    c = Client(app)
    codes = [c.post("/auth/login", {"email": "admin@demo.edu", "password": "wrong"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 2


def test_csrf_header_and_origin_are_enforced(login):
    admin = login("admin")
    assert admin.c.post("/api/subjects", json={"name": "X", "code": "X"}).status_code == 403
    r = admin.post("/subjects", {"name": "X", "code": "X"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_password_reset_flow(app, login, caplog):
    c = Client(app)
    known = c.post("/auth/forgot-password", {"email": "director@demo.edu"})
    unknown = c.post("/auth/forgot-password", {"email": "nobody@demo.edu"})
    assert known.get_json() == unknown.get_json()  # no account enumeration
    token = re.search(r"token=([\w-]+)", caplog.text).group(1)
    assert token not in known.get_data(as_text=True)
    old = login("director")
    assert c.post("/auth/reset-password", {"token": token, "password": "short"}).status_code == 422
    assert c.post("/auth/reset-password", {"token": token, "password": "BrandNew#Pass1"}).status_code == 200
    assert c.post("/auth/reset-password", {"token": token, "password": "BrandNew#Pass2"}).status_code == 422
    assert old.get("/auth/me").status_code == 401  # sessions revoked
    login("director", "BrandNew#Pass1")


def test_change_password_requires_current(login):
    c = login("teacher")
    assert c.post("/auth/change-password", {"current_password": "no", "new_password": "BrandNew#Pass1"}).status_code == 422
    assert c.post("/auth/change-password", {"current_password": "EduDemo#2026", "new_password": "BrandNew#Pass1"}).status_code == 200
    login("teacher", "BrandNew#Pass1")


# ------------------------------------------------------------------ tenant isolation
def other_school_ids(sql):
    sid = sql("SELECT id FROM schools WHERE code = 'FA'")[0]["id"]
    first = lambda table: sql(f"SELECT MIN(id) AS i FROM {table} WHERE school_id = ?", (sid,))[0]["i"]
    return sid, {t: first(t) for t in ("students", "teachers", "classes", "subjects", "invoices", "evaluations", "parents",
                                       "announcements", "messages", "users", "payments", "timetables", "rooms", "fees", "academic_years")}


def test_admin_cannot_read_or_change_another_school(login, sql):
    sid, ids = other_school_ids(sql)
    admin = login("admin")
    for url in ["/students/{students}", "/teachers/{teachers}", "/classes/{classes}", "/invoices/{invoices}",
                "/invoices/{invoices}/pdf", "/evaluations/{evaluations}/grades", "/report-cards/{students}"]:
        assert admin.get(url.format(**ids)).status_code == 404, url
    for method, url, data in [
            ("PATCH", "/students/{students}", {"first_name": "Hacked"}), ("DELETE", "/students/{students}", None),
            ("PATCH", "/classes/{classes}", {"capacity": 1}), ("DELETE", "/subjects/{subjects}", None),
            ("PATCH", "/parents/{parents}", {"first_name": "H"}), ("PATCH", "/users/{users}", {"full_name": "Hacked"}),
            ("DELETE", "/announcements/{announcements}", None), ("DELETE", "/payments/{payments}", None),
            ("DELETE", "/timetable/{timetables}", None), ("PATCH", "/rooms/{rooms}", {"capacity": 1}),
            ("PATCH", "/fees/{fees}", {"name": "H"}), ("POST", "/academic-years/{academic_years}/activate", {})]:
        r = admin.request(method, url.format(**ids), json=data)
        assert r.status_code == 404, (method, url, r.status_code)
    for query in [f"?school_id={sid}", ""]:
        headers = {} if query else {"X-School-Id": str(sid)}
        assert admin.get("/students" + query, headers=headers).status_code == 403
    assert admin.get(f"/students?year_id={ids['academic_years']}").status_code in (200, 404)
    assert admin.get(f"/analytics/general?class_id={ids['classes']}").status_code == 404


def test_cross_tenant_references_are_rejected(login, sql):
    _, ids = other_school_ids(sql)
    admin = login("admin")
    base = {"first_name": "A", "last_name": "B", "gender": "F", "date_of_birth": "2014-01-01", "enrollment_date": "2026-09-01"}
    assert admin.post("/students", {**base, "class_id": ids["classes"]}).status_code == 422
    assert admin.post("/students", {**base, "parent_id": ids["parents"]}).status_code == 422
    assert admin.post("/payments", {"invoice_id": ids["invoices"], "amount": 1, "paid_on": "2026-11-01", "method": "cash"}).status_code == 422
    assert admin.post("/messages", {"recipient_id": ids["users"], "subject": "s", "body": "b"}).status_code == 403


def test_database_itself_blocks_cross_tenant_rows(app, sql):
    _, ids = other_school_ids(sql)
    mine = sql("SELECT school_id, MIN(id) AS i FROM students GROUP BY school_id ORDER BY school_id")[0]
    conn = app.extensions["db"].connect()
    with pytest.raises(Exception) as error:
        conn.execute("UPDATE students SET class_id = ? WHERE id = ?", (ids["classes"], mine["i"]))
        conn.commit()
    assert "foreign key" in str(error.value).lower()
    conn.close()


def test_lists_only_contain_own_school(login, sql):
    a, b = login("admin"), login("admin@future.demo.edu")
    for url in ["/students", "/teachers", "/classes", "/invoices", "/parents", "/users", "/evaluations", "/audit-logs"]:
        ia = {x["id"] for x in a.ok(url + "?page_size=500")["items"]}
        ib = {x["id"] for x in b.ok(url + "?page_size=500")["items"]}
        assert ia and ib and not ia & ib, url
    ka, kb = a.ok("/analytics/general")["kpis"], b.ok("/analytics/general")["kpis"]
    for kpi, kpis, code in [("students", ka, "HIS"), ("students", kb, "FA")]:
        expected = sql("""SELECT COUNT(*) AS n FROM enrollments e JOIN academic_years y ON y.id = e.academic_year_id JOIN schools s ON s.id = e.school_id
                          WHERE s.code = ? AND y.is_active = 1 AND e.withdrawn_on IS NULL""", (code,))[0]["n"]
        assert kpis[kpi] == expected


def test_super_admin_must_choose_a_school(login, sql):
    sid, _ = other_school_ids(sql)
    sa = login("superadmin")
    assert sa.get("/students").status_code == 400
    assert sa.ok(f"/students?school_id={sid}")["total"] > 0
    assert sa.ok("/platform/stats")["schools"] == 2
    assert login("admin").get("/platform/stats").status_code == 403


def test_disabled_school_loses_access(login, sql, app):
    sid, _ = other_school_ids(sql)
    victim = login("admin@future.demo.edu")
    assert login("superadmin").patch(f"/schools/{sid}", {"status": "disabled"}).status_code == 200
    assert victim.get("/auth/me").status_code == 401
    assert Client(app).post("/auth/login", {"email": "admin@future.demo.edu", "password": "EduDemo#2026"}).status_code == 401


# ------------------------------------------------------------------ role and row-level rules
@pytest.mark.parametrize("who,method,url", [
    ("director", "POST", "/students"), ("director", "POST", "/payments"), ("director", "GET", "/users"),
    ("teacher", "POST", "/payments"), ("teacher", "GET", "/invoices"), ("teacher", "GET", "/analytics/general"), ("teacher", "POST", "/students"),
    ("accountant", "PUT", "/evaluations/1/grades"), ("accountant", "GET", "/grades"), ("accountant", "POST", "/attendance"),
    ("accountant", "GET", "/analytics/academic"), ("accountant", "GET", "/report-cards/1"), ("accountant", "PATCH", "/students/1"),
    ("parent", "GET", "/teachers"), ("parent", "POST", "/payments"), ("parent", "GET", "/risk"), ("parent", "GET", "/parents"),
    ("student", "GET", "/invoices"), ("student", "GET", "/messages"), ("student", "GET", "/risk"), ("student", "PUT", "/evaluations/1/grades"),
    ("admin", "POST", "/schools"), ("admin", "GET", "/schools")])
def test_forbidden_actions(login, who, method, url):
    r = login(who).request(method, url, json={})
    assert r.status_code == 403, (r.status_code, r.get_json())


def test_accountant_sees_money_but_no_academic_data(login):
    c = login("accountant")
    c.ok("/analytics/financial")
    profile = c.ok("/students/1")
    assert "invoices" in profile and not {"grades", "attendance", "risk", "report_cards"} & set(profile)


@pytest.mark.parametrize("who,count", [("parent", 2), ("student", 1)])
def test_families_only_see_their_own_children(login, sql, who, count):
    c = login(who)
    mine = {s["id"] for s in c.ok("/students")["items"]}
    assert len(mine) == count
    other = sql("SELECT MAX(id) AS i FROM students WHERE school_id = 1 AND class_id IS NOT NULL")[0]["i"]
    assert other not in mine
    for url in [f"/students/{other}", f"/report-cards/{other}?term=1"]:
        assert c.get(url).status_code == 403
    for url in ["/grades", "/attendance", "/attendance/summary"]:
        items = c.ok(f"{url}?page_size=500&student_id={other}")["items"] if url != "/attendance/summary" else c.ok(url)["items"]
        assert all(i.get("student_id", i.get("id")) in mine for i in items)
    if who == "parent":
        assert {i["student_id"] for i in c.ok("/invoices?page_size=500")["items"]} <= mine
        assert c.ok(f"/invoices?student_id={other}")["total"] == 0
        foreign = sql("SELECT MIN(id) AS i FROM invoices WHERE student_id = ?", (other,))[0]["i"]
        assert c.get(f"/invoices/{foreign}/pdf").status_code == 404
    assert c.get("/analytics/general").status_code == 403
    assert "risk" not in c.ok(f"/students/{min(mine)}")


def test_teacher_is_limited_to_assigned_classes(login, sql):
    c = login("teacher")
    meta = c.ok("/meta")
    assigned = {a["class_id"] for a in meta["assignments"]}
    assert assigned and {x["id"] for x in meta["classes"]} == assigned
    outside = sql("SELECT id FROM classes WHERE school_id = 1")
    outside = next(x["id"] for x in outside if x["id"] not in assigned)
    assert c.get(f"/classes/{outside}").status_code == 403
    assert c.get(f"/attendance/roster?class_id={outside}").status_code == 403
    student = sql("SELECT MIN(id) AS i FROM students WHERE class_id = ?", (outside,))[0]["i"]
    assert c.get(f"/students/{student}").status_code == 403
    assert all(s["class_id"] in assigned for s in c.ok("/students?page_size=500")["items"])
    year = meta["active_year_id"]
    foreign = sql("""SELECT e.id FROM evaluations e WHERE e.school_id = 1 AND e.academic_year_id = ? AND e.class_id = ?""", (year, outside))[0]["id"]
    assert c.put(f"/evaluations/{foreign}/grades", {"grades": [{"student_id": student, "score": 20}]}).status_code == 403


def test_teacher_cannot_edit_locked_evaluations(login, sql):
    c = login("teacher")
    old = sql("""SELECT e.id, g.student_id FROM evaluations e JOIN grades g ON g.evaluation_id = e.id JOIN teachers t ON t.id = e.teacher_id
        JOIN users u ON u.id = t.user_id WHERE u.email = 'teacher@demo.edu' AND e.locked = 1 LIMIT 1""")[0]
    assert c.put(f"/evaluations/{old['id']}/grades", {"grades": [{"student_id": old["student_id"], "score": 20}]}).status_code == 403
