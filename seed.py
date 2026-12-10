"""Deterministic, entirely fictional demonstration data for two schools (tenants)."""
import json
import random
from datetime import date, timedelta

from app.db import db
from app.permissions import ROLES
from app.security import hash_password
from app.util import now, today

DEMO_PASSWORD = "EduDemo#2026"

GIRLS = "Amira Yasmine Lina Sarra Ines Nour Mariem Rania Aya Salma Emna Farah Syrine Eya Malek Hiba Sophie Clara Maya Leila Chaima Ranim Dorra Asma Meriem Olfa Zeineb Julia Elena Nadia".split()
BOYS = "Youssef Ahmed Mehdi Aziz Omar Adam Rayen Skander Firas Hamza Anas Walid Karim Sami Nizar Iyed Louay Bilel Malik Elyes Lucas Daniel Marc Tarek Seif Ghassen Wassim Hedi Ilyes Noah".split()
LAST = ("Ben Ali,Trabelsi,Gharbi,Jlassi,Mansouri,Bouazizi,Hammami,Chaabane,Mejri,Sassi,Khelifi,Dridi,Ayari,Zouari,Masmoudi,Karray,Ferchichi,"
        "Belhadj,Nasri,Oueslati,Riahi,Chebbi,Louati,Mabrouk,Saidi,Haddad,Ben Salah,Baccouche,Elloumi,Kammoun,Martin,Rossi,Dubois,Moreau,"
        "Ben Amor,Triki,Fakhfakh,Mrad,Guesmi,Jebali,Souissi,Ben Romdhane,Cherif,Amri,Toumi").split(",")
CITIES = [("Tunis", 34), ("Ariana", 22), ("La Marsa", 16), ("Ben Arous", 14), ("Manouba", 8), ("Nabeul", 6)]
SUBJECTS = [("Mathematics", "MATH", 4, 5), ("French", "FR", 3, 4), ("English", "EN", 3, 3), ("Physics", "PHY", 2, 3),
            ("Chemistry", "CHE", 1.5, 2), ("Computer Science", "CS", 2, 2), ("History", "HIS", 1.5, 2),
            ("Geography", "GEO", 1, 1), ("Arabic", "AR", 3, 4), ("Physical Education", "PE", 1, 2)]
PERIODS = [("08:00", "09:00"), ("09:00", "10:00"), ("10:00", "11:00"), ("11:00", "12:00"), ("13:00", "14:00"),
           ("14:00", "15:00"), ("15:00", "16:00"), ("16:00", "17:00")]

# class: (level number, capacity, current students)
SCHOOL_A = {
    "school": ("Horizon International School", "HIS", "12 Rue des Jasmins (fictional)", "Tunis", "contact@horizon.demo.edu", "H"),
    "domain": "demo.edu", "city_shift": 0, "tuition": 380, "registration": 300,
    "classes": {"7A": (7, 25, 26), "7B": (7, 28, 24), "8A": (8, 30, 27), "8B": (8, 30, 33), "9A": (9, 30, 28),
                "9B": (9, 28, 31), "10A": (10, 28, 22), "10B": (10, 30, 13)},
    "graduates": (30, 26),
    # subject -> [(target hours, classes taught)]
    "staffing": {"MATH": [(18, "8B 9B 9A 8A 10A"), (16, "7A 7B 10B")], "FR": [(16, "7A 7B 8A 8B"), (16, "9A 9B 10A 10B")],
                 "EN": [(12, "7A 7B 8A 8B"), (12, "9A 9B 10A 10B")], "PHY": [(16, "7A 7B 8A 8B 9A 9B 10A"), (16, "10B")],
                 "CHE": [(8, "7A 7B 8A 8B"), (8, "9A 9B 10A 10B")], "CS": [(16, "7A 7B 8A 8B 9A 9B 10A 10B")],
                 "HIS": [(8, "7A 7B 8A 8B"), (8, "9A 9B 10A 10B")], "GEO": [(10, "7A 7B 8A 8B 9A 9B 10A 10B")],
                 "AR": [(16, "7A 7B 8A 8B 9A"), (14, "9B 10A 10B")], "PE": [(16, "7A 7B 8A 8B 9A 9B 10A 10B")]},
}
SCHOOL_B = {
    "school": ("Future Academy", "FA", "5 Avenue de l'Avenir (fictional)", "Sousse", "contact@future.demo.edu", "F"),
    "domain": "future.demo.edu", "city_shift": 1, "tuition": 320, "registration": 250,
    "classes": {"7A": (7, 25, 21), "7B": (7, 25, 17), "8A": (8, 25, 20), "9A": (9, 24, 16)},
    "graduates": (12, 10),
    "staffing": {"MATH": [(20, "7A 7B 8A 9A")], "FR": [(16, "7A 7B 8A 9A")], "EN": [(12, "7A 7B 8A 9A")],
                 "PHY": [(12, "7A 7B 8A 9A")], "CHE": [(8, "7A 7B 8A 9A")], "CS": [(8, "7A 7B 8A 9A")],
                 "HIS+GEO": [(12, "7A 7B 8A 9A")], "AR": [(16, "7A 7B 8A 9A")], "PE": [(8, "7A 7B 8A 9A")]},
}


class Seeder:
    def __init__(self, spec, seed):
        self.spec, self.rng = spec, random.Random(seed)
        self.pw = hash_password(DEMO_PASSWORD)
        t = date.fromisoformat(today())
        self.today = t
        self.current = t.year if t.month >= 9 else t.year - 1

    def add(self, table, **data):
        if table != "schools":
            data.setdefault("school_id", self.sid)
        return db().insert(table, data)

    def user(self, role, email, name):
        return self.add("users", role=role, email=email, password_hash=self.pw, full_name=name,
                        phone=f"+216 00 {self.rng.randint(100, 999)} {self.rng.randint(100, 999)}", created_at=now())

    def person(self, gender=None):
        gender = gender or self.rng.choice("FM")
        return self.rng.choice(GIRLS if gender == "F" else BOYS), self.rng.choice(LAST), gender

    def run(self):
        s, rng = self.spec, self.rng
        name, code, address, city, email, logo = s["school"]
        self.sid = self.add("schools", name=name, code=code, address=address, city=city, email=email, logo=logo,
                            phone="+216 00 000 000", created_at=now())
        d = s["domain"]
        self.admin = self.user("school_admin", f"admin@{d}", "Sonia Karray" if code == "HIS" else "Mounir Triki")
        self.director = self.user("director", f"director@{d}", "Hatem Zouari" if code == "HIS" else "Rim Fakhfakh")
        self.accountant = self.user("accountant", f"accountant@{d}", "Imen Louati" if code == "HIS" else "Nabil Amri")
        self.years = []
        for y in (self.current - 2, self.current - 1, self.current):
            yid = self.add("academic_years", name=f"{y}-{y + 1}", start_date=f"{y}-09-01", end_date=f"{y + 1}-06-30",
                           is_active=int(y == self.current), closed_terms=0 if y == self.current else 3)
            self.years.append((yid, y))
        self.subjects = {c: (self.add("subjects", name=n, code=c, coefficient=co), h) for n, c, co, h in SUBJECTS}
        self.teachers_and_classes()
        self.families()
        self.timetable()
        self.attendance()
        self.grades()
        self.finance()
        self.communication()

    def teachers_and_classes(self):
        s, rng = self.spec, self.rng
        d = s["domain"]
        self.rooms = {}
        names = [f"Room {101 + i}" for i in range(len(s["classes"]))]
        for n in names:
            self.rooms[n] = self.add("rooms", name=n, capacity=34, kind="classroom")
        for n, kind, cap in (("Room 203", "classroom", 30), ("Science Lab", "laboratory", 32), ("Computer Room", "computer_room", 34),
                             ("Sports Hall", "hall", 80)):
            self.rooms[n] = self.add("rooms", name=n, capacity=cap, kind=kind)
        self.teachers = []  # (id, user_id, {codes}, target, classes)
        first = True
        for codes, staff in s["staffing"].items():
            for target, classes in staff:
                fn, ln, _ = self.person()
                if first:
                    fn, ln = ("Karim", "Mejri") if s["school"][1] == "HIS" else ("Olfa", "Sassi")
                mail = f"teacher@{d}" if first else f"{fn}.{ln}{len(self.teachers)}@{d}".lower().replace(" ", "")
                uid = self.user("teacher", mail, f"{fn} {ln}")
                tid = self.add("teachers", user_id=uid, first_name=fn, last_name=ln, email=mail, target_hours=target,
                               phone="+216 00 000 100", hire_date=f"{rng.randint(2012, 2024)}-09-01")
                for c in codes.split("+"):
                    db().execute("INSERT INTO teacher_subjects (school_id, teacher_id, subject_id) VALUES (?, ?, ?)",
                                 (self.sid, tid, self.subjects[c][0]))
                self.teachers.append((tid, uid, codes.split("+"), target, classes.split()))
                first = False
        self.classes = {}
        for i, (cname, (level, cap, _)) in enumerate(s["classes"].items()):
            self.classes[cname] = {"id": self.add("classes", name=cname, level=f"{level}th Grade", capacity=cap,
                                                  room_id=self.rooms[names[i]], homeroom_teacher_id=self.teachers[i % len(self.teachers)][0]),
                                   "level": level, "room": self.rooms[names[i]]}
        self.assign = {}  # (class, subject code) -> teacher id
        for tid, _, codes, _, classes in self.teachers:
            for cname in classes:
                for c in codes:
                    self.assign[(cname, c)] = tid
        for cname, info in self.classes.items():
            for _, code, _, hours in SUBJECTS:
                self.add("class_subjects", class_id=info["id"], subject_id=self.subjects[code][0], weekly_hours=hours)
                for yid, _y in self.years:
                    self.add("teacher_assignments", teacher_id=self.assign[(cname, code)], class_id=info["id"],
                             subject_id=self.subjects[code][0], academic_year_id=yid)
        for _ in range(len(self.teachers)):
            t, other = rng.sample(self.teachers, 2)
            day = date(self.current, 9, 1) + timedelta(days=rng.randint(0, max(1, (self.today - date(self.current, 9, 1)).days)))
            db().execute("""INSERT INTO teacher_absences (school_id, teacher_id, date, reason, replacement_teacher_id) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (teacher_id, date) DO NOTHING""", (self.sid, t[0], day.isoformat(), rng.choice(["Sick leave", "Training day", "Family reason"]),
                                                               other[0] if rng.random() < 0.7 else None))

    def new_student(self, **extra):
        rng = self.rng
        roll = rng.random()
        profile = "high" if roll < 0.06 else "medium" if roll < 0.20 else "good"
        ability = {"high": rng.uniform(6.5, 8.8), "medium": rng.uniform(9.5, 11.3), "good": rng.uniform(11.2, 17)}[profile]
        return {"ability": ability, "absence": {"high": rng.uniform(.11, .2), "medium": rng.uniform(.05, .1), "good": rng.uniform(.005, .045)}[profile],
                "late": {"high": .09, "medium": .05, "good": .015}[profile],
                "decline": rng.uniform(1.2, 2.8) if profile != "good" and rng.random() < .6 else (1.5 if rng.random() < .03 else 0),
                "payer": rng.choices(["good", "slow", "bad"], [82, 13, 5])[0], **extra}

    def families(self):
        s, rng = self.spec, self.rng
        d = s["domain"]
        cy = len(self.years) - 1  # index of the current year
        roster = []
        by_level = {}
        for cname, info in self.classes.items():
            by_level.setdefault(info["level"], []).append(cname)
        low = min(by_level)
        for cname, (level, _, count) in s["classes"].items():
            for i in range(count):
                history = {cy: cname}
                if level > low and rng.random() < 0.9:
                    history[cy - 1] = rng.choice(by_level[level - 1])
                    if level - 1 > low and rng.random() < 0.9:
                        history[cy - 2] = rng.choice(by_level[level - 2])
                roster.append(self.new_student(history=history, level=level, status="active"))
        top = max(by_level)
        for count, year_index in ((s["graduates"][0], cy - 1), (s["graduates"][1], cy - 2)):
            for _ in range(count):
                history = {year_index: rng.choice(by_level[top])}
                if year_index == cy - 1:
                    history[cy - 2] = rng.choice(by_level.get(top - 1, by_level[top]))
                roster.append(self.new_student(history=history, level=top + 1, status="graduated"))
        for _ in range(6):  # left last year
            level = rng.choice(list(by_level))
            roster.append(self.new_student(history={cy - 1: rng.choice(by_level[level])}, level=level, status="withdrawn", left=cy - 1))
        for _ in range(3):  # left this year
            cname = rng.choice(list(self.classes))
            roster.append(self.new_student(history={cy: cname}, level=self.classes[cname]["level"], status="withdrawn", left=cy))

        # Scripted demo students
        is_a = s["school"][1] == "HIS"
        high_class, good_class = ("9B", "8A") if is_a else ("9A", "8A")
        active = [r for r in roster if r["status"] == "active"]
        star = next(r for r in active if r["history"][cy] == high_class)
        sibling_level = self.classes[good_class]["level"]
        star.update(first="Ahmed" if is_a else "Seif", last="Ben Ali" if is_a else "Toumi", gender="M", ability=8.3, absence=0, late=0,
                    decline=2.2, payer="slow", exact=(12, 5) if is_a else (9, 4))
        star["history"].setdefault(cy - 1, rng.choice(by_level[self.classes[high_class]["level"] - 1]))
        sibling = next(r for r in active if r["history"][cy] == good_class)
        sibling["history"].setdefault(cy - 1, rng.choice(by_level[sibling_level - 1]))
        sibling.update(first="Lina" if is_a else "Maya", last=star["last"], gender="F", ability=15.4, absence=.01, late=.01, decline=0, payer="good")

        # Families: the demo parent has the two scripted children.
        fn, ln = ("Mohamed", "Ben Ali") if is_a else ("Hela", "Toumi")
        puid = self.user("parent", f"parent@{d}", f"{fn} {ln}")
        demo_parent = self.add("parents", user_id=puid, first_name=fn, last_name=ln, email=f"parent@{d}", phone="+216 00 000 200",
                               address="Fictional address", occupation="Engineer")
        self.parents = [(demo_parent, puid)]
        parent_of = {id(star): demo_parent, id(sibling): demo_parent}
        others = [r for r in roster if id(r) not in parent_of]
        rng.shuffle(others)
        i = n = 0
        while i < len(others):
            kids = rng.choices([1, 2, 3], [62, 31, 7])[0]
            pfn, pln, _ = self.person()
            mail = f"{pfn}.{pln}.p{n}@{d}".lower().replace(" ", "")
            uid = self.user("parent", mail, f"{pfn} {pln}") if rng.random() < 0.75 else None
            pid = self.add("parents", user_id=uid, first_name=pfn, last_name=pln, email=mail, phone="+216 00 000 300",
                           occupation=rng.choice(["Teacher", "Doctor", "Merchant", "Engineer", "Civil servant", "Designer"]))
            self.parents.append((pid, uid))
            for r in others[i:i + kids]:
                parent_of[id(r)] = pid
                r.setdefault("last", pln)
            i, n = i + kids, n + 1

        self.students = []
        demo_student_done = False
        for r in roster:
            first, last, gender = self.person(r.get("gender"))
            r.setdefault("first", first)
            r.setdefault("gender", gender)
            r.setdefault("last", last)
            current = r["history"].get(cy)
            first_year = self.years[min(r["history"])][1]
            uid = None
            if r is star:
                uid = self.user("student", f"student@{d}", f"{r['first']} {r['last']}")
            city = rng.choices([c for c, _ in CITIES], [w for _, w in CITIES])[0] if s["city_shift"] == 0 else \
                rng.choices(["Sousse", "Monastir", "Mahdia", "Kairouan"], [55, 25, 12, 8])[0]
            r["id"] = self.add("students", user_id=uid, class_id=self.classes[current]["id"] if current else None, parent_id=parent_of[id(r)],
                               first_name=r["first"], last_name=r["last"], gender=r["gender"], city=city,
                               address=f"{rng.randint(1, 90)} Fictional Street",
                               date_of_birth=f"{self.current - 6 - r['level']}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                               enrollment_date=f"{first_year}-09-{rng.randint(1, 10):02d}", status=r["status"])
            for index, cname in r["history"].items():
                yid, y = self.years[index]
                left = None
                if r.get("left") == index:
                    left = min(date(y, 10, 20), self.today).isoformat()
                self.add("enrollments", student_id=r["id"], class_id=self.classes[cname]["id"], academic_year_id=yid,
                         enrolled_on=f"{y}-09-01", withdrawn_on=left)
            self.students.append(r)
        self.star, self.sibling, self.parent_user = star, sibling, puid

    def timetable(self):
        rng = self.rng
        yid = self.years[-1][0]
        busy = set()
        slots = []
        special = {"PHY": "Science Lab", "CHE": "Science Lab", "CS": "Computer Room", "PE": "Sports Hall"}
        lessons = [(c, code, h) for c in self.classes for _, code, _, h in SUBJECTS]
        lessons.sort(key=lambda x: -sum(1 for k, t in self.assign.items() if t == self.assign[(x[0], x[1])]))
        for cname, code, hours in lessons:
            tid = self.assign[(cname, code)]
            placed, per_day = 0, {}
            grid = [(day, p) for day in range(1, 6) for p in range(8)]
            rng.shuffle(grid)
            grid.sort(key=lambda x: x[1] // 4)  # fill mornings first
            for limit in (1, 2, 8):
                for day, p in grid:
                    if placed >= hours:
                        break
                    if per_day.get(day, 0) >= limit or ("c", cname, day, p) in busy or ("t", tid, day, p) in busy:
                        continue
                    options = ([self.rooms[special[code]]] if code in special else []) + [self.classes[cname]["room"]]
                    room = next((r for r in options if ("r", r, day, p) not in busy), None)
                    if not room:
                        continue
                    busy.update({("c", cname, day, p), ("t", tid, day, p), ("r", room, day, p)})
                    slots.append({"cname": cname, "code": code, "teacher_id": tid, "room_id": room, "day": day, "p": p})
                    per_day[day] = per_day.get(day, 0) + 1
                    placed += 1
        # Room 203 hosts only two lessons (a visibly under-used room).
        for slot in [x for x in slots if x["code"] == "GEO"][:2]:
            slot["room_id"] = self.rooms["Room 203"]
        if self.spec["school"][1] == "HIS":
            # One deliberate teacher conflict, so conflict detection can be demonstrated.
            for a in slots:
                b = next((b for b in slots if b["teacher_id"] == a["teacher_id"] and b["cname"] != a["cname"] and (b["day"], b["p"]) != (a["day"], a["p"])
                          and not any(x["cname"] == b["cname"] and (x["day"], x["p"]) == (a["day"], a["p"]) for x in slots)), None)
                if b:
                    b["day"], b["p"] = a["day"], a["p"]
                    b["room_id"] = self.rooms["Room 203"]
                    break
        for x in slots:
            self.add("timetables", academic_year_id=yid, class_id=self.classes[x["cname"]]["id"], subject_id=self.subjects[x["code"]][0],
                     teacher_id=x["teacher_id"], room_id=x["room_id"], day=x["day"], start_time=PERIODS[x["p"]][0], end_time=PERIODS[x["p"]][1])

    def school_days(self, y):
        day, end = date(y, 9, 15), min(date(y + 1, 6, 15), self.today)
        while day <= end:
            holiday = (day.month == 12 and day.day >= 21) or (day.month == 1 and day.day <= 3) or (day.month == 3 and 16 <= day.day <= 27)
            if day.weekday() < 5 and not holiday:
                yield day.isoformat()
            day += timedelta(days=1)

    def attendance(self):
        rng = self.rng
        cols = ["school_id", "student_id", "class_id", "academic_year_id", "date", "status", "recorded_by"]
        rows = []
        for index, (yid, y) in enumerate(self.years):
            days = list(self.school_days(y))
            for r in self.students:
                cname = r["history"].get(index)
                if not cname:
                    continue
                mine = days if r.get("left") != index else [d for d in days if d < f"{y}-10-20"]
                factor = 0.55 if index < 2 and r["decline"] else 1
                scripted = {}
                if r.get("exact") and index == 2:
                    picks = rng.sample(mine, min(len(mine), sum(r["exact"])))
                    scripted = {d: ("absent" if i < r["exact"][0] else "late") for i, d in enumerate(picks)}
                for d in mine:
                    if r.get("exact") and index == 2:
                        status = scripted.get(d, "present")
                    else:
                        base = r["absence"] if not r.get("exact") else 0.03
                        x = rng.random()
                        absence, late = base * factor, r["late"] or 0.02
                        status = "absent" if x < absence * .7 else "excused" if x < absence else "late" if x < absence + late else "present"
                    rows.append((self.sid, r["id"], self.classes[cname]["id"], yid, d, status, self.admin))
        db().insert_many("attendance", cols, rows)

    def grades(self):
        rng = self.rng
        grade_rows, cards = [], []
        effect = {code: rng.uniform(-.7, .8) for _, code, _, _ in SUBJECTS}
        effect["MATH"], effect["PHY"] = -1.1, -.8
        for index, (yid, y) in enumerate(self.years):
            plan = {1: [("Class test", "test", 1, date(y, 10, 14)), ("Term exam", "exam", 2, date(y, 11, 18))],
                    2: [("Class test", "test", 1, date(y + 1, 1, 27)), ("Term exam", "exam", 2, date(y + 1, 3, 9))],
                    3: [("Class test", "test", 1, date(y + 1, 4, 28)), ("Term exam", "exam", 2, date(y + 1, 6, 2))]}
            for cname, info in self.classes.items():
                members = [r for r in self.students if r["history"].get(index) == cname and r.get("left") != index]
                for _, code, _, _ in SUBJECTS:
                    for term, items in plan.items():
                        for title, kind, coef, when in items:
                            if when > self.today:
                                continue
                            eid = self.add("evaluations", academic_year_id=yid, term=term, class_id=info["id"], subject_id=self.subjects[code][0],
                                           teacher_id=self.assign[(cname, code)], title=f"{title} T{term}", kind=kind, date=when.isoformat(),
                                           coefficient=coef, locked=int(index < 2))
                            for r in members:
                                drop = r["decline"] if index == 2 else 0
                                value = rng.gauss(r["ability"] + effect[code] - drop, 1.35)
                                grade_rows.append((self.sid, eid, r["id"], max(0, min(20, round(value * 4) / 4)), now()))
            if index < 2:
                for r in self.students:
                    if index in r["history"] and r.get("left") != index:
                        for term in (1, 2, 3):
                            level = r["ability"]
                            text = ("Excellent work, keep it up." if level >= 14 else "Satisfactory term with room to progress." if level >= 10
                                    else "Results are fragile; regular support is advised.")
                            cards.append((self.sid, r["id"], yid, term, text, json.dumps({}), 1, now()))
        db().insert_many("grades", ["school_id", "evaluation_id", "student_id", "score", "updated_at"], grade_rows)
        db().insert_many("report_cards", ["school_id", "student_id", "academic_year_id", "term", "general_comment", "subject_comments", "published", "updated_at"], cards)

    def finance(self):
        rng, s = self.rng, self.spec
        for index, (yid, y) in enumerate(self.years):
            months = [(y, m) for m in (9, 10, 11, 12)] + [(y + 1, m) for m in range(1, 7)]
            if index == 2:  # monthly billing: bill up to next month
                limit = (self.today + timedelta(days=25)).isoformat()
                months = [(a, m) for a, m in months if f"{a}-{m:02d}-10" <= limit]
            names = ["September", "October", "November", "December", "January", "February", "March", "April", "May", "June"]
            fees = [("Registration fee", s["registration"], f"{y}-09-05")] + [
                (f"Tuition - {names[(m - 9) % 12]}", s["tuition"] + 15 * index, f"{a}-{m:02d}-10") for a, m in months]
            invoices, plans = [], {}
            for name, amount, due in fees:
                fid = self.add("fees", academic_year_id=yid, name=name, amount=amount, due_date=due)
                for r in self.students:
                    if index not in r["history"] or (r.get("left") == index and due > f"{y}-10-20"):
                        continue
                    number = f"INV-{fid:04d}-{r['id']:05d}"
                    issued = min(date.fromisoformat(due) - timedelta(days=20), self.today).isoformat()
                    invoices.append((self.sid, fid, r["id"], yid, number, amount, issued, due))
                    plans[number] = (r, amount, date.fromisoformat(due))
            db().insert_many("invoices", ["school_id", "fee_id", "student_id", "academic_year_id", "number", "amount", "issued_on", "due_date"], invoices)
            ids = {r["number"]: r["id"] for r in db().query("SELECT id, number FROM invoices WHERE school_id = ? AND academic_year_id = ?", (self.sid, yid))}
            payments = []
            for number, (r, amount, due) in plans.items():
                kind = r["payer"]
                if kind == "good":
                    delay, share = rng.randint(-12, 6), 1
                    if rng.random() < .012:
                        share = 0
                elif kind == "slow":
                    delay, share = rng.randint(5, 55), rng.choices([1, .5, 0], [80, 12, 8])[0]
                else:
                    delay, share = rng.randint(10, 80), rng.choices([1, .4, 0], [30, 25, 45])[0]
                if index < 2 and kind != "bad":
                    share = 1
                if r is self.star and index == 2:
                    share, delay = (1, 3) if due.month == 9 else (0.5, 5) if due.month == 10 else (0, 0)
                paid_on = due + timedelta(days=delay)
                if share and paid_on <= self.today:
                    payments.append((self.sid, ids[number], round(amount * share, 3), paid_on.isoformat(),
                                     rng.choices(["bank_transfer", "cash", "card", "cheque"], [45, 25, 20, 10])[0], f"RCPT-{ids[number]}", self.accountant))
            db().insert_many("payments", ["school_id", "invoice_id", "amount", "paid_on", "method", "reference", "recorded_by"], payments)

    def communication(self):
        rng = self.rng
        users = [u for _, u in self.parents if u]
        teachers = [t[1] for t in self.teachers]
        start = date(self.current, 9, 3)
        span = max(1, (self.today - start).days)
        lazy = set(rng.sample(users[1:], max(3, len(users) // 7)))

        def stamp():
            return f"{start + timedelta(days=rng.randrange(span))} {rng.randint(8, 17):02d}:{rng.randint(0, 59):02d}:00"

        def message(a, b, subject, text, kind="message", read=True, resolved=0, when=None):
            when = when or stamp()
            self.add("messages", sender_id=a, recipient_id=b, kind=kind, subject=subject, body=text, created_at=when,
                     read_at=when if read else None, resolved=resolved)

        for u in users:
            for _ in range(rng.randint(1, 3) if u not in lazy else 3):
                subject, text = rng.choice([("Parent meeting", "You are invited to the term parent meeting."),
                                            ("Homework follow-up", "Please check this week's homework with your child."),
                                            ("Attendance note", "We would like to talk about recent absences."),
                                            ("School trip", "Please return the signed authorisation form.")])
                message(rng.choice([self.admin, *teachers]), u, subject, text, read=u not in lazy and rng.random() < .88)
        for kind, subject, text in [("request", "Certificate of enrolment", "Could you prepare an enrolment certificate?"),
                                    ("complaint", "Bus delays", "The school bus has been late several times this month."),
                                    ("request", "Meeting with the teacher", "I would like to meet the mathematics teacher."),
                                    ("complaint", "Classroom crowding", "My child says the classroom is very crowded."),
                                    ("request", "Payment plan", "May we pay this term in two instalments?")] * 2:
            done = rng.random() < .5
            message(rng.choice(users), self.admin, subject, text, kind=kind, read=done, resolved=int(done))
        t = f"{self.today - timedelta(days=2)} 10:15:00"
        message(self.teachers[0][1], self.parent_user, f"Follow-up for {self.star['first']}",
                f"{self.star['first']}'s recent results and attendance concern me. Could we meet this week?", read=False, when=t)
        message(self.parent_user, self.admin, "Payment arrangement", "I would like to discuss a payment schedule.", kind="request", read=False, when=t)
        for title, text, audience, offset in [
            ("Welcome to the new school year", "Classes start on time. We wish everyone a great year.", "all", 85),
            ("Parent-teacher meetings", "Meetings take place in the second week of December.", "parents", 20),
            ("Term 1 exams", "The exam timetable is available from your homeroom teacher.", "students", 18),
            ("Staff pedagogical meeting", "Meeting on Friday at 16:00 in Room 203.", "teachers", 9),
            ("Tuition reminder", "Please settle outstanding invoices before the end of the month.", "parents", 6),
            ("Science week", "Join our science week activities in the lab and computer room.", "all", 2)]:
            when = f"{self.today - timedelta(days=offset)} 09:00:00"
            aid = self.add("announcements", author_id=self.admin, title=title, body=text, audience=audience, created_at=when)
            roles = {"all": ("parent", "student", "teacher"), "parents": ("parent",), "students": ("student",), "teachers": ("teacher",)}[audience]
            for u in db().query(f"SELECT id FROM users WHERE school_id = ? AND role IN ({', '.join('?' * len(roles))})", (self.sid, *roles)):
                if u["id"] not in lazy and u["id"] != self.parent_user and rng.random() < .75:
                    db().execute("INSERT INTO announcement_reads (school_id, announcement_id, user_id, read_at) VALUES (?, ?, ?, ?)",
                                 (self.sid, aid, u["id"], when))
        for who, role, action, entity in [(self.admin, "school_admin", "created student", "student"), (self.teachers[0][1], "teacher", "entered grades", "evaluation"),
                                          (self.accountant, "accountant", "recorded payment", "payment"), (self.director, "director", "viewed analytics", "dashboard")]:
            name = db().scalar("SELECT full_name FROM users WHERE id = ?", (who,))
            self.add("audit_logs", user_id=who, user_name=name, role=role, action=action, entity=entity, details="demo history", created_at=now())


def seed(app):
    from app.analytics.etl import snapshot_school
    with app.app_context():
        for code, name in ROLES.items():
            db().execute("INSERT INTO roles (code, name) VALUES (?, ?) ON CONFLICT (code) DO NOTHING", (code, name))
        if db().scalar("SELECT COUNT(*) FROM schools"):
            raise SystemExit("The database already contains data. Use: python manage.py seed --reset")
        db().insert("users", {"school_id": None, "role": "super_admin", "email": "superadmin@demo.edu",
                              "password_hash": hash_password(DEMO_PASSWORD), "full_name": "Platform Administrator", "created_at": now()})
        ids = []
        for spec, number in ((SCHOOL_A, 2026), (SCHOOL_B, 77)):
            seeder = Seeder(spec, number)
            seeder.run()
            ids.append(seeder.sid)
        db().commit()
    for sid in ids:
        snapshot_school(app, sid)
