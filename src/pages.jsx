import { useState } from "react";
import { del, download, get, post, put, patch } from "./api.js";
import { BarChart } from "./charts.jsx";
import { ListPage, opts, person } from "./crud.jsx";
import { Form, Kpi, Load, Modal, Table, Tag, can, fmt, title, useApp, useLoad } from "./ui.jsx";
import { Icon } from "./icons.jsx";

const GENDER = [{ value: "F", label: "Female" }, { value: "M", label: "Male" }];
const STATUS = (l) => l.map((x) => ({ value: x, label: x }));

/* ---------- Home ---------- */
export function Home() {
  const app = useApp(); const role = app.me.user.role;
  const s = useLoad(() => get("/dashboard"), []);
  if (!["teacher", "parent", "student"].includes(role)) return null;
  const firstName = String(app.me.user.full_name || "there").split(" ")[0];
  const today = new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric" }).format(new Date());
  return (<div>
    <header className="page-hero">
      <div>
        <p className="eyebrow">Your workspace</p>
        <h1 className="hero-title">Welcome back, <span className="accent">{firstName}</span></h1>
        <p className="hero-sub">Here's what's happening across your school today.</p>
      </div>
      <span className="hero-date"><Icon name="calendar" size={14} /> {today}</span>
    </header>
    <Load s={s}>{(d) => d.kpis ? (<>
      <div className="kpis">{Object.entries(d.kpis).map(([k, v]) => <Kpi key={k} label={title(k)} value={v} />)}</div>
      <div className="grid">
        <div className="card"><h2><Icon name="calendar" size={17} /> Today's sessions</h2><Table rows={d.today} columns={[{ key: "start_time", label: "Start" }, { key: "end_time", label: "End" }, { key: "class_name", label: "Class" }, { key: "subject" }, { key: "room" }]} empty="No sessions today" /></div>
        <div className="card"><h2><Icon name="award" size={17} /> Latest evaluations</h2><Table rows={d.evaluations} columns={[{ key: "date" }, { key: "title" }, { key: "class_name", label: "Class" }, { key: "subject" }, { key: "graded" }]} /></div>
        <div className="card"><h2><Icon name="alert" size={17} /> Students at risk</h2><Table rows={d.at_risk} columns={[{ key: "student" }, { key: "class_name", label: "Class" }, { key: "average" }, { key: "level", render: (r) => <Tag v={r.level} /> }]} empty="None" /></div>
        <div className="card"><h2><Icon name="chart" size={17} /> Class sizes</h2><BarChart data={d.class_sizes.map((c) => ({ label: c.name, value: c.students }))} /></div>
      </div></>)
    : d.children.map((c) => (<div className="card" key={c.id}><h2><Icon name="user" size={17} /> {person(c)} – {c.class_name}</h2>
      <div className="kpis">
        <Kpi label="Average /20" value={c.average} />
        <Kpi label="Attendance" value={c.attendance ? fmt(c.attendance.rate) + "%" : "–"} />
        {c.money && <Kpi label="Outstanding fees" value={c.money.outstanding} />}
      </div>
      <div className="grid">
        <div><h2>Today</h2><Table rows={c.today} columns={[{ key: "start_time", label: "Start" }, { key: "subject" }, { key: "room" }]} empty="No sessions today" /></div>
        <div><h2>Recent grades</h2><Table rows={c.recent_grades} columns={[{ key: "date" }, { key: "subject" }, { key: "title" }, { key: "score" }]} /></div>
      </div></div>))}</Load></div>);
}

/* ---------- People ---------- */
export function Students() {
  const app = useApp(); const m = app.meta; const [open, setOpen] = useState(null); const [imp, setImp] = useState(false);
  const fields = [{ name: "first_name", required: true }, { name: "last_name", required: true }, { name: "date_of_birth", type: "date", required: true }, { name: "gender", type: "select", options: GENDER, required: true },
    { name: "class_id", label: "Class", type: "select-int", options: opts(m.classes) }, { name: "parent_id", label: "Parent", type: "select-int", options: opts(m.parents, person) },
    { name: "address" }, { name: "city" }, { name: "enrollment_date", type: "date", required: true, default: m.today }, { name: "status", type: "select", options: STATUS(["active", "inactive", "withdrawn", "graduated"]), required: true, default: "active" }];
  return (<><ListPage title="Students" path="/students" writePerm="students:write" csv="students" onRow={(r) => setOpen(r.id)}
    filters={[{ name: "class_id", label: "All classes", options: opts(m.classes) }, { name: "status", label: "Any status", options: STATUS(["active", "inactive", "withdrawn", "graduated"]) }]}
    columns={[{ key: "last_name", label: "Name", render: (r) => person(r) }, { key: "class_name", label: "Class" }, { key: "gender" }, { key: "parent_name", label: "Parent" }, { key: "status", render: (r) => <Tag v={r.status} /> }]}
    create={{ fields }} edit={{ fields }} remove
    extra={can(app, "students:write") && <button onClick={() => setImp(true)}>Import CSV</button>} />
    {imp && <Modal title="Import students (CSV)" onClose={() => setImp(false)}><p className="mute">Header: first_name,last_name,date_of_birth,gender,class,enrollment_date</p>
      <Form fields={[{ name: "csv", type: "textarea", required: true }]} submit="Import" onSubmit={async (v) => { const r = await post("/students/import", v); setImp(false); app.toast(`Imported: ${JSON.stringify(r).slice(0, 120)}`); }} /></Modal>}
    {open && <StudentDetail id={open} onClose={() => setOpen(null)} />}</>);
}

function StudentDetail({ id, onClose }) {
  const s = useLoad(() => get("/students/" + id), [id]);
  return (<Modal title="Student record" onClose={onClose}><Load s={s}>{(d) => { const st = d.student || {}; return (<div>
    <h2>{person(st)}</h2>
    <p className="mute">{[st.class_name, st.email, st.phone].filter(Boolean).join(" · ") || "–"}{d.parent ? ` · Parent: ${person(d.parent)}` : ""}</p>
    <div className="kpis">
      {d.grades && <Kpi label="General average" value={d.grades.general} />}
      {d.attendance && <Kpi label="Attendance" value={fmt(d.attendance.rate) + "%"} />}
      {d.risk && <Kpi label="Risk" tone="danger" hint={d.risk.score != null ? `Score ${fmt(d.risk.score)}` : undefined}><Tag v={d.risk.level} /></Kpi>}</div>
    {d.grades && <><h3>Subject averages</h3><Table rows={d.grades.subjects} columns={[{ key: "subject" }, { key: "average", render: (r) => fmt(r.average) }]} /></>}
    {d.recent_grades && <><h3>Recent grades</h3><Table rows={d.recent_grades.slice(0, 10)} columns={[{ key: "date" }, { key: "subject" }, { key: "title" }, { key: "score" }, { key: "term" }]} /></>}
    {d.recent_attendance && <><h3>Recent absences / delays</h3><Table rows={d.recent_attendance} empty="None" columns={[{ key: "date" }, { key: "status", render: (r) => <Tag v={r.status} /> }, { key: "note" }]} /></>}
    {d.invoices && <><h3>Invoices</h3><Table rows={d.invoices} empty="None" columns={[{ key: "due_date", label: "Due" }, { key: "description" }, { key: "amount", render: (r) => fmt(r.amount) }, { key: "status", render: (r) => <Tag v={r.status} /> }]} /></>}
    {d.history && <><h3>Enrollment history</h3><Table rows={d.history} columns={[{ key: "year" }, { key: "class_name", label: "Class" }, { key: "enrolled_on", label: "Enrolled" }]} /></>}
  </div>); }}</Load></Modal>);
}

function TeacherProfile({ id, onClose }) {
  const s = useLoad(() => get("/teachers/" + id), [id]);
  return (<Modal title="Teacher" onClose={onClose}><Load s={s}>{(d) => (<><h2>{person(d.teacher)}</h2>
    <p className="mute">{(d.subjects || []).map((x) => x.name || x).join(", ") || "No subjects"} · workload <Tag v={d.teacher.workload} /></p>
    <h3>Assignments</h3><Table rows={d.assignments} empty="No class assignments" columns={[{ key: "class_name", label: "Class" }, { key: "subject" }, { key: "weekly_hours", label: "Hours/wk" }]} />
    <h3>Absences</h3><Table rows={d.absences} empty="No absences recorded" columns={[{ key: "date" }, { key: "reason" }, { key: "replacement", label: "Replacement", render: (r) => r.replacement || "–" }]} /></>)}</Load></Modal>);
}

export function Teachers() {
  const app = useApp(); const m = app.meta; const [abs, setAbs] = useState(null); const [prof, setProf] = useState(null);
  const fields = [{ name: "first_name", required: true }, { name: "last_name", required: true }, { name: "email", type: "email" }, { name: "phone" }, { name: "hire_date", type: "date" },
    { name: "target_hours", type: "number", default: 18 }, { name: "status", type: "select", options: STATUS(["active", "inactive"]), required: true, default: "active" }, { name: "subject_ids", label: "Subjects", type: "multi", options: opts(m.subjects) }];
  return (<><ListPage title="Teachers" path="/teachers" writePerm="teachers:write" csv="teachers" onRow={(r) => setProf(r.id)}
    columns={[{ key: "last_name", label: "Name", render: person }, { key: "email" }, { key: "hours", label: "Hours" }, { key: "classes" }, { key: "absences" }, { key: "workload", render: (r) => <Tag v={r.workload} /> },
      { key: "subjects", render: (r) => (r.subjects || []).map((x) => x.name || x).join(", ") }]}
    create={{ fields }} edit={{ fields: fields.map((f) => f.name === "subject_ids" ? { ...f, default: [] } : f) }}
    rowActions={(r) => can(app, "teachers:write") && <button onClick={() => setAbs(r)}>Absence</button>} />
    {prof && <TeacherProfile id={prof} onClose={() => setProf(null)} />}
    {abs && <Modal title={"Record absence – " + person(abs)} onClose={() => setAbs(null)}><Form fields={[{ name: "date", type: "date", required: true, default: m.today }, { name: "reason" }, { name: "replacement_teacher_id", label: "Replacement", type: "select-int", options: opts(m.teachers, person) }]}
      onSubmit={async (v) => { await post(`/teachers/${abs.id}/absences`, v); setAbs(null); app.toast("Absence recorded"); }} /></Modal>}</>);
}

export function Parents() {
  const f = [{ name: "first_name", required: true }, { name: "last_name", required: true }, { name: "email", type: "email" }, { name: "phone" }, { name: "address" }, { name: "occupation" }];
  return <ListPage title="Parents" path="/parents" writePerm="parents:write" columns={[{ key: "last_name", label: "Name", render: person }, { key: "email" }, { key: "phone" }, { key: "children" }]} create={{ fields: f }} edit={{ fields: f }} remove />;
}

/* ---------- Academics ---------- */
export function Classes() {
  const app = useApp(); const m = app.meta; const [open, setOpen] = useState(null);
  const f = [{ name: "name", required: true }, { name: "level", required: true }, { name: "capacity", type: "number", required: true, default: 28 },
    { name: "room_id", label: "Room", type: "select-int", options: opts(m.rooms) }, { name: "homeroom_teacher_id", label: "Homeroom teacher", type: "select-int", options: opts(m.teachers, person) }];
  return (<><ListPage title="Classes" path="/classes" writePerm="classes:write" onRow={(r) => setOpen(r.id)} search={false}
    columns={[{ key: "name" }, { key: "level" }, { key: "students" }, { key: "capacity" }, { key: "occupancy", render: (r) => fmt(r.occupancy) + "%" }, { key: "status", render: (r) => <Tag v={r.status} /> }, { key: "room" }, { key: "homeroom_teacher", label: "Homeroom" }]}
    create={{ fields: f }} edit={{ fields: f }} remove />
    {open && <ClassDetail id={open} onClose={() => setOpen(null)} />}</>);
}
function ClassDetail({ id, onClose }) {
  const app = useApp(); const m = app.meta; const canW = can(app, "classes:write");
  const s = useLoad(() => get("/classes/" + id), [id]);
  const all = useLoad(() => (canW ? get("/students", { page_size: 200 }) : Promise.resolve({ items: [] })), [id]);
  const [pick, setPick] = useState([]); const [sub, setSub] = useState(null);
  const run = async (fn, msg) => { try { await fn(); app.toast(msg); s.reload(); all.reload(); setPick([]); setSub(null); } catch (e) { app.toast(e.message, true); } };
  const inClass = (d) => new Set(d.students.map((x) => x.id));
  return (<Modal title="Class" onClose={onClose}><Load s={s}>{(d) => (<><h2>{d.class.name} – {d.students.length} / {d.class.capacity} students</h2>
    <div className="row"><h3 className="sp">Subjects &amp; teachers</h3>{canW && <button onClick={() => setSub({})}>+ Subject</button>}</div>
    <Table rows={d.subjects} empty="No subjects assigned" columns={[{ key: "subject" }, { key: "weekly_hours", label: "Hours/wk" }, { key: "teacher", render: (r) => r.teacher || <span className="mute">Unassigned</span> },
      ...(canW ? [{ key: "_a", label: "", render: (r) => (<span className="row"><button onClick={() => setSub(r)}>Edit</button>
        <button className="dng" onClick={() => confirm("Remove subject from class?") && run(() => del(`/classes/${id}/subjects/${r.subject_id}`), "Subject removed")}>Remove</button></span>) }] : [])]} />
    {sub && (<div className="card"><h3>{sub.subject_id ? "Edit " + sub.subject : "Add subject"}</h3><Form submit="Save" onCancel={() => setSub(null)}
      fields={[{ name: "subject_id", label: "Subject", type: "select-int", required: true, options: opts(m.subjects) }, { name: "weekly_hours", label: "Hours per week", type: "number", required: true, default: 2 },
        { name: "teacher_id", label: "Teacher", type: "select-int", options: opts(m.teachers, person) }]}
      initial={sub} onSubmit={(v) => run(() => put(`/classes/${id}/subjects`, v), "Subject saved")} /></div>)}
    <h3>Students</h3>
    {canW && <div className="row"><select multiple value={pick.map(String)} style={{ minHeight: 90, flex: 1 }} onChange={(e) => setPick([...e.target.selectedOptions].map((o) => Number(o.value)))}>
      {(all.data?.items || []).filter((x) => !inClass(d).has(x.id)).map((x) => <option key={x.id} value={x.id}>{person(x)}{x.class_name ? " (" + x.class_name + ")" : ""}</option>)}</select>
      <button className="pri" disabled={!pick.length} onClick={() => run(() => post(`/classes/${id}/students`, { student_ids: pick }), pick.length + " student(s) assigned")}>Assign selected</button></div>}
    <Table rows={d.students} columns={[{ key: "last_name", label: "Student", render: person }, { key: "gender" }]} /></>)}</Load></Modal>);
}
export function Subjects() {
  const f = [{ name: "name", required: true }, { name: "code", required: true }, { name: "coefficient", type: "number", default: 1 }];
  return <ListPage title="Subjects" path="/subjects" writePerm="subjects:write" columns={[{ key: "name" }, { key: "code" }, { key: "coefficient" }]} create={{ fields: f }} edit={{ fields: f }} remove />;
}
export function Rooms() {
  const f = [{ name: "name", required: true }, { name: "capacity", type: "number", required: true }, { name: "kind", type: "select", required: true, default: "classroom", options: STATUS(["classroom", "laboratory", "computer_room", "hall"]) }];
  return <ListPage title="Rooms" path="/rooms" writePerm="classes:write" columns={[{ key: "name" }, { key: "capacity" }, { key: "kind" }]} create={{ fields: f }} edit={{ fields: f }} remove />;
}
export function Years() {
  const app = useApp(); const s = useLoad(() => get("/academic-years"), []); const [m, setM] = useState(null);
  return (<div><div className="row"><h1 className="sp">Academic years</h1>{can(app, "years:write") && <button className="pri" onClick={() => setM("new")}>+ New</button>}</div>
    <div className="card"><Load s={s}>{(d) => <Table rows={d.items} columns={[{ key: "name" }, { key: "start_date" }, { key: "end_date" }, { key: "is_active", label: "Active", render: (r) => (r.is_active ? <Tag v="active" /> : "") }, { key: "closed_terms", label: "Closed terms" }, { key: "enrollments" },
      { key: "_", label: "", render: (r) => can(app, "years:write") && (<span className="row">{!r.is_active && <button onClick={async () => { if (confirm("Activate and carry students over?")) { await post(`/academic-years/${r.id}/activate`, { carry_over: true }); app.reloadMeta(); s.reload(); } }}>Activate</button>}
        <button onClick={async () => { await patch(`/academic-years/${r.id}`, { closed_terms: Math.min(3, r.closed_terms + 1) }); s.reload(); }}>Close next term</button></span>) }]} />}</Load></div>
    {m && <Modal title="New academic year" onClose={() => setM(null)}><Form fields={[{ name: "name", required: true, label: "Name (e.g. 2027-2028)" }, { name: "start_date", type: "date", required: true }, { name: "end_date", type: "date", required: true }]}
      onSubmit={async (v) => { await post("/academic-years", v); setM(null); app.reloadMeta(); s.reload(); }} /></Modal>}</div>);
}

/* ---------- Timetable ---------- */
const DAYS = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export function Timetable() {
  const app = useApp(); const m = app.meta; const [cid, setCid] = useState(m.classes[0]?.id || ""); const [modal, setModal] = useState(false);
  const s = useLoad(() => get("/timetable", { class_id: cid }), [cid]);
  const fields = [{ name: "subject_id", label: "Subject", type: "select-int", options: opts(m.subjects), required: true }, { name: "teacher_id", label: "Teacher", type: "select-int", options: opts(m.teachers, person), required: true },
    { name: "room_id", label: "Room", type: "select-int", options: opts(m.rooms), required: true }, { name: "day", type: "select-int", options: [1, 2, 3, 4, 5, 6].map((d) => ({ value: d, label: DAYS[d] })), required: true },
    { name: "start_time", type: "time", required: true, default: "08:00" }, { name: "end_time", type: "time", required: true, default: "09:00" }];
  return (<div><div className="row"><h1 className="sp">Timetable</h1><select value={cid} onChange={(e) => setCid(e.target.value)}>{m.classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
    {can(app, "timetable:write") && <button className="pri" onClick={() => setModal(true)}>+ Session</button>}</div>
    <Load s={s}>{(d) => (<>{d.conflicts.length > 0 && <div className="card"><h2>Conflicts detected</h2>{d.conflicts.map((c, i) => <div key={i}><Tag v="high" /> {c.detail}</div>)}</div>}
      <div className="grid">{[1, 2, 3, 4, 5, 6].map((day) => (<div className="card" key={day}><h2>{DAYS[day]}</h2>
        {d.items.filter((x) => x.day === day).sort((a, b) => a.start_time.localeCompare(b.start_time)).map((x) => (<div key={x.id} className="row">
          <b>{x.start_time}–{x.end_time}</b><span>{x.subject}</span><span className="mute">{x.teacher} · {x.room}</span>
          {can(app, "timetable:write") && <button className="dng icon-only" onClick={async () => { await del("/timetable/" + x.id); s.reload(); }} aria-label="Remove session"><Icon name="x" size={15} /></button>}</div>))}</div>))}</div></>)}</Load>
    {modal && <Modal title="New session" onClose={() => setModal(false)}><Form fields={fields} onSubmit={async (v) => { await post("/timetable", { ...v, class_id: Number(cid) }); setModal(false); s.reload(); }} /></Modal>}</div>);
}

/* ---------- Attendance ---------- */
export function Attendance() {
  const app = useApp(); const m = app.meta; const write = can(app, "attendance:write");
  const [tab, setTab] = useState(write ? "take" : "summary");
  return (<div><div className="row"><h1 className="sp">Attendance</h1>{write && <button onClick={() => setTab("take")} className={tab === "take" ? "pri" : ""}>Take roll</button>}
    <button onClick={() => setTab("summary")} className={tab === "summary" ? "pri" : ""}>Summary</button></div>{tab === "take" ? <Roll /> : <ListPage title="" path="/attendance/summary" csv="attendance"
      filters={[{ name: "class_id", label: "All classes", options: opts(m.classes) }]}
      columns={[{ key: "student" }, { key: "class_name", label: "Class" }, { key: "present" }, { key: "absent" }, { key: "late" }, { key: "excused" }, { key: "rate", render: (r) => fmt(r.rate) + "%" }, { key: "repeated", label: "Alert", render: (r) => (r.repeated ? <Tag v="high" /> : "") }]} />}</div>);
}
function Roll() {
  const app = useApp(); const m = app.meta; const [cid, setCid] = useState(m.classes[0]?.id || ""); const [date, setDate] = useState(m.today); const [rec, setRec] = useState({});
  const s = useLoad(() => get("/attendance/roster", { class_id: cid, date }).then((d) => { setRec(Object.fromEntries(d.items.map((x) => [x.student_id, x.status || "present"]))); return d; }), [cid, date]);
  return (<div className="card"><div className="row"><select value={cid} onChange={(e) => setCid(e.target.value)}>{m.classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
    <input type="date" value={date} onChange={(e) => setDate(e.target.value)} /><button onClick={() => setRec(Object.fromEntries(Object.keys(rec).map((k) => [k, "present"])))}>All present</button></div>
    <Load s={s}>{(d) => (<><Table rows={d.items} columns={[{ key: "last_name", label: "Student", render: person }, { key: "st", label: "Status", render: (r) => (
      <select value={rec[r.student_id] || "present"} onChange={(e) => setRec({ ...rec, [r.student_id]: e.target.value })}>{["present", "absent", "late", "excused"].map((x) => <option key={x}>{x}</option>)}</select>) }]} />
      <div className="row"><button className="pri" onClick={async () => { try { await post("/attendance", { class_id: Number(cid), date, records: d.items.map((x) => ({ student_id: x.student_id, status: rec[x.student_id] || "present" })) }); app.toast("Attendance saved"); } catch (e) { app.toast(e.message, true); } }}>Save attendance</button></div></>)}</Load></div>);
}

/* ---------- Grades ---------- */
export function MyGrades() {
  const m = useApp().meta;
  return <ListPage title="Grades" path="/grades" csv="grades" filters={[{ name: "student_id", label: "All students", options: opts(m.students, person) }, { name: "term", label: "All terms", options: [1, 2, 3].map((t) => ({ value: t, label: "Term " + t })) }]}
    columns={[{ key: "date" }, { key: "student" }, { key: "subject" }, { key: "assessment", label: "Evaluation" }, { key: "term" }, { key: "coefficient", label: "Coef" }, { key: "score", label: "Score /20" }]} search={false} />;
}
export function Evaluations() {
  const app = useApp(); const m = app.meta; const [open, setOpen] = useState(null);
  if (["parent", "student"].includes(app.me.user.role)) return <MyGrades />;
  const fields = [{ name: "class_id", label: "Class", type: "select-int", options: opts(m.classes), required: true }, { name: "subject_id", label: "Subject", type: "select-int", options: opts(m.subjects), required: true },
    { name: "term", type: "select-int", options: [1, 2, 3].map((t) => ({ value: t, label: "Term " + t })), required: true }, { name: "title", required: true },
    { name: "kind", type: "select", options: STATUS(["test", "exam", "homework", "project", "oral"]), required: true, default: "test" }, { name: "date", type: "date", required: true, default: m.today }, { name: "coefficient", type: "number", default: 1 }];
  return (<><ListPage title="Evaluations & grades" path="/evaluations" writePerm="grades:write" onRow={(r) => setOpen(r)}
    filters={[{ name: "class_id", label: "All classes", options: opts(m.classes) }, { name: "subject_id", label: "All subjects", options: opts(m.subjects) }, { name: "term", label: "All terms", options: [1, 2, 3].map((t) => ({ value: t, label: "Term " + t })) }]}
    columns={[{ key: "date" }, { key: "title" }, { key: "class_name", label: "Class" }, { key: "subject" }, { key: "term" }, { key: "kind" }, { key: "coefficient", label: "Coef" }, { key: "graded" }, { key: "average" }, { key: "locked", render: (r) => (r.locked ? "🔒" : "") }]}
    create={{ fields }} edit={{ fields }} remove />{open && <Entry ev={open} onClose={() => setOpen(null)} />}</>);
}
function Entry({ ev, onClose }) {
  const app = useApp(); const [sc, setSc] = useState({}); const [cm, setCm] = useState({});
  const s = useLoad(() => get(`/evaluations/${ev.id}/grades`).then((d) => { setSc(Object.fromEntries(d.items.map((x) => [x.student_id, x.score ?? ""]))); setCm(Object.fromEntries(d.items.map((x) => [x.student_id, x.comment ?? ""]))); return d; }), [ev.id]);
  return (<Modal title={`${ev.title} – ${ev.class_name}`} onClose={onClose}><Load s={s}>{(d) => (<><Table rows={d.items} columns={[{ key: "last_name", label: "Student", render: person },
    { key: "score", label: "Score /20", render: (r) => <input type="number" min="0" max="20" step="0.25" style={{ width: 80 }} disabled={!d.editable} value={sc[r.student_id] ?? ""} onChange={(e) => setSc({ ...sc, [r.student_id]: e.target.value })} /> },
    { key: "comment", render: (r) => <input disabled={!d.editable} value={cm[r.student_id] ?? ""} onChange={(e) => setCm({ ...cm, [r.student_id]: e.target.value })} /> }]} />
    {d.editable ? <button className="pri" onClick={async () => { try { await put(`/evaluations/${ev.id}/grades`, { grades: d.items.map((x) => ({ student_id: x.student_id, score: sc[x.student_id] === "" || sc[x.student_id] == null ? null : Number(sc[x.student_id]), comment: cm[x.student_id] || null })) }); app.toast("Grades saved"); onClose(); } catch (e) { app.toast(e.message, true); } }}>Save grades</button>
      : <p className="mute">Locked or read-only.</p>}</>)}</Load></Modal>);
}

export function ReportCards() {
  const app = useApp(); const m = app.meta; const students = m.students || [];
  const [sid, setSid] = useState(students[0]?.id || ""); const [term, setTerm] = useState(1);
  const s = useLoad(() => (sid ? get(`/report-cards/${sid}`, { term }) : Promise.resolve(null)), [sid, term]);
  const edit = can(app, "reportcards:write") || can(app, "reportcards:comment"); const [cmt, setCmt] = useState(null);
  return (<div><div className="row"><h1 className="sp">Report cards</h1><select value={sid} onChange={(e) => setSid(e.target.value)}>{students.map((x) => <option key={x.id} value={x.id}>{person(x)} ({x.class_name})</option>)}</select>
    <select value={term} onChange={(e) => setTerm(Number(e.target.value))}>{[1, 2, 3].map((t) => <option key={t} value={t}>Term {t}</option>)}</select>
    <button onClick={() => download(`/report-cards/${sid}/pdf`, { term }, `report-card-${sid}-T${term}.pdf`).catch((e) => app.toast(e.message, true))}>PDF</button></div>
    {s.error && /403|publish|forbidden|permission/i.test(s.error) && !s.data ? <div className="card"><p className="mute">This report card has not been published yet. Please check back later.</p></div> : <Load s={s}>{(d) => (<div className="card"><h2>{person(d.student)} – {d.class.class_name} – {d.year.name}, Term {d.term}</h2>
      <div className="kpis">
        <Kpi label="General average" value={d.general_average} />
        <Kpi label="Class average" value={d.class_average} />
        {d.rank && <Kpi label="Rank" value={`${d.rank.position}/${d.rank.of}`} icon="award" tone="violet" />}
        <Kpi label="Attendance" value={d.attendance ? fmt(d.attendance.rate) + "%" : "–"} />
      </div>
      <Table rows={d.subjects} columns={[{ key: "subject" }, { key: "coefficient", label: "Coef" }, { key: "average" }, { key: "class_average", label: "Class avg" }, { key: "comment" }]} />
      <p><b>Comment:</b> {d.general_comment || "–"} {d.published ? <Tag v="paid" /> : <span className="mute">(not published)</span>}</p>
      {edit && <button onClick={() => setCmt(d)}>Edit comment / publish</button>}
      {cmt && <Modal title="Report card comment" onClose={() => setCmt(null)}><Form fields={[{ name: "general_comment", type: "textarea" }, ...(can(app, "reportcards:write") ? [{ name: "published", type: "checkbox" }] : [])]} initial={{ general_comment: d.general_comment, published: !!d.published }}
        onSubmit={async (v) => { const b = { term, general_comment: v.general_comment }; if (can(app, "reportcards:write")) b.published = v.published; await put(`/report-cards/${sid}`, b); setCmt(null); s.reload(); }} /></Modal>}</div>)}</Load>}</div>);
}

/* ---------- Finance ---------- */
export function Invoices() {
  const app = useApp(); const m = app.meta; const [pay, setPay] = useState(null);
  return (<><ListPage title="Invoices" path="/invoices" csv="invoices"
    filters={[{ name: "class_id", label: "All classes", options: opts(m.classes) }, { name: "status", label: "Any status", options: STATUS(["paid", "partial", "pending", "overdue"]) }]}
    columns={[{ key: "number" }, { key: "student" }, { key: "class_name", label: "Class" }, { key: "fee" }, { key: "amount" }, { key: "paid" }, { key: "balance" }, { key: "due_date" }, { key: "status", render: (r) => <Tag v={r.status} /> },
      { key: "_", label: "", render: (r) => (<span className="row"><button onClick={() => download(`/invoices/${r.id}/pdf`, {}, `${r.number}.pdf`)}>PDF</button>{can(app, "finance:write") && r.balance > 0 && <button onClick={() => setPay(r)}>Pay</button>}</span>) }]} />
    {pay && <Modal title={"Record payment – " + pay.number} onClose={() => setPay(null)}><Form fields={[{ name: "amount", type: "number", required: true, default: pay.balance }, { name: "paid_on", type: "date", required: true, default: m.today },
      { name: "method", type: "select", required: true, default: "cash", options: STATUS(["cash", "bank_transfer", "card", "cheque"]) }, { name: "reference" }]}
      onSubmit={async (v) => { await post("/payments", { ...v, invoice_id: pay.id }); setPay(null); app.toast("Payment recorded"); }} /></Modal>}</>);
}
export function Fees() {
  const app = useApp(); const m = app.meta;
  const f = [{ name: "name", required: true }, { name: "level", type: "select", options: opts(m.levels, (x) => x) .map((o) => ({ value: o.value, label: o.label })) }, { name: "amount", type: "number", required: true }, { name: "due_date", type: "date", required: true }];
  return <ListPage title="Fees" path="/fees" writePerm="finance:write" search={false}
    columns={[{ key: "name" }, { key: "level" }, { key: "amount" }, { key: "due_date" }, { key: "invoices" }]} create={{ fields: f }} edit={{ fields: f.filter((x) => ["name", "due_date"].includes(x.name)) }}
    rowActions={(r, reload) => can(app, "finance:write") && !r.invoices && <button onClick={async () => { try { await post(`/fees/${r.id}/invoices`); app.toast("Invoices generated"); reload(); } catch (e) { app.toast(e.message, true); } }}>Generate invoices</button>} />;
}
export function Payments() {
  const app = useApp();
  return <ListPage title="Payments" path="/payments" csv="payments" writePerm="finance:write" columns={[{ key: "paid_on", label: "Date" }, { key: "number", label: "Invoice" }, { key: "student" }, { key: "fee" }, { key: "amount" }, { key: "method" }, { key: "reference" }, { key: "recorded_by" }]} remove />;
}

/* ---------- Communication ---------- */
export function Messages() {
  const app = useApp(); const [modal, setModal] = useState(null); const rec = useLoad(() => get("/messages/recipients"), []);
  const fields = [{ name: "recipient_id", label: "To", type: "select-int", required: true, options: (rec.data?.items || []).map((r) => ({ value: r.id, label: `${r.full_name} (${r.role})` })) },
    { name: "subject", required: true }, { name: "kind", type: "select", required: true, default: "message", options: STATUS(["message", "request", "complaint"]) }, { name: "body", type: "textarea", required: true }];
  return (<><ListPage title="Messages" path="/messages" create={{ fields }} search
    onRow={async (r) => { if (!r.read_at && r.recipient_id === app.me.user.id) { await post(`/messages/${r.id}/read`); app.refreshNotes(); } setModal(r); }}
    columns={[{ key: "created_at", label: "Date", render: (r) => r.created_at.slice(0, 16).replace("T", " ") }, { key: "sender", render: (r) => r.sender }, { key: "recipient" }, { key: "kind", render: (r) => <Tag v={r.kind} /> }, { key: "subject", render: (r) => (r.read_at || r.recipient_id !== app.me.user.id ? r.subject : <b>{r.subject}</b>) }, { key: "resolved", render: (r) => (r.resolved ? <Tag v="paid" /> : "") }]} />
    {modal && <Modal title={modal.subject} onClose={() => setModal(null)}><p className="mute">{modal.sender} → {modal.recipient}</p><p style={{ whiteSpace: "pre-wrap" }}>{modal.body}</p>
      <Form submit="Reply" fields={[{ name: "body", label: "Reply", type: "textarea", required: true }]} onSubmit={async (v) => { await post("/messages", { recipient_id: modal.sender_id === app.me.user.id ? modal.recipient_id : modal.sender_id, subject: "Re: " + modal.subject, body: v.body, kind: "message", reply_to: modal.id }); setModal(null); app.toast("Sent"); }} />
      {modal.kind !== "message" && !modal.resolved && modal.recipient_id === app.me.user.id && <button onClick={async () => { await post(`/messages/${modal.id}/resolve`); setModal(null); }}>Mark resolved</button>}</Modal>}</>);
}
export function Announcements() {
  const app = useApp(); const m = app.meta;
  const f = [{ name: "title", required: true }, { name: "audience", type: "select", required: true, default: "all", options: STATUS(["all", "parents", "students", "teachers"]) }, { name: "class_id", label: "Class (optional)", type: "select-int", options: opts(m.classes) }, { name: "body", type: "textarea", required: true }];
  return <ListPage title="Announcements" path="/announcements" writePerm="announcements:write" create={{ fields: f }} remove search={false}
    onRow={(r) => !r.read_at && post(`/announcements/${r.id}/read`).then(app.refreshNotes)}
    columns={[{ key: "created_at", label: "Date", render: (r) => r.created_at.slice(0, 10) }, { key: "title", render: (r) => (<div><b>{r.title}</b><div className="mute">{r.body}</div></div>) }, { key: "audience" }, { key: "class_name", label: "Class" }, { key: "author" }, { key: "readers" }]} />;
}
export function Notifications() {
  const app = useApp(); const s = useLoad(() => get("/notifications"), []);
  return (<div><div className="row"><h1 className="sp">Notifications</h1><button onClick={async () => { await post("/notifications/read"); s.reload(); app.refreshNotes(); }}>Mark all read</button></div>
    <Load s={s}>{(d) => d.items.map((n) => (<div className="card" key={n.id} style={{ opacity: n.read_at ? 0.6 : 1 }}><b>{n.title}</b> <span className="mute">{n.created_at.slice(0, 16).replace("T", " ")}</span><div>{n.body}</div>
      {n.link && <a href={n.link} onClick={(e) => { e.preventDefault(); post(`/notifications/${n.id}/read`).then(app.refreshNotes); app.go(n.link); }}>Open</a>}</div>))}</Load></div>);
}

/* ---------- Administration ---------- */
export function Users() {
  const app = useApp();
  const roles = Object.entries(app.meta.roles).map(([v, l]) => ({ value: v, label: l }));
  const c = [{ name: "email", type: "email", required: true }, { name: "full_name", required: true }, { name: "role", type: "select", options: roles, required: true }, { name: "password", type: "password", required: true, label: "Password (10+ chars, letters + digits/symbols)" }, { name: "phone" }, { name: "record_id", label: "Linked teacher/parent/student id", type: "number" }];
  const e = [{ name: "full_name", required: true }, { name: "phone" }, { name: "status", type: "select", options: STATUS(["active", "disabled"]), required: true }, { name: "password", type: "password", label: "New password (optional)" }];
  return <ListPage title="Users" path="/users" writePerm="users:manage" create={{ fields: c }} edit={{ fields: e }} filters={[{ name: "role", label: "All roles", options: roles }]}
    columns={[{ key: "full_name", label: "Name" }, { key: "email" }, { key: "role" }, { key: "status", render: (r) => <Tag v={r.status} /> }, { key: "last_login_at", label: "Last login", render: (r) => r.last_login_at?.slice(0, 16).replace("T", " ") || "never" }]} />;
}
export function Audit() {
  return <ListPage title="Audit log" path="/audit-logs" csv="audit-log" columns={[{ key: "created_at", label: "When", render: (r) => r.created_at.slice(0, 19).replace("T", " ") }, { key: "user_name", label: "User" }, { key: "role" }, { key: "action" }, { key: "entity" }, { key: "details" }, { key: "ip" }]} />;
}
export function Schools() {
  const app = useApp(); const f = [{ name: "name", required: true }, { name: "code", required: true }, { name: "city" }, { name: "address" }, { name: "phone" }, { name: "email" }, { name: "logo", label: "Logo (emoji/letters)" }, { name: "status", type: "select", options: STATUS(["active", "disabled"]), required: true, default: "active" }];
  const stats = useLoad(() => get("/platform/stats"), []);
  return (<><Load s={stats}>{(d) => <div className="kpis">{["schools", "active_schools", "users", "students", "teachers"].map((k) => <Kpi key={k} label={title(k)} value={d[k]} />)}</div>}</Load>
    <ListPage title="Schools (tenants)" path="/schools" create={{ fields: f }} edit={{ fields: f }} search={false} columns={[{ key: "name" }, { key: "code" }, { key: "city" }, { key: "status", render: (r) => <Tag v={r.status} /> }, { key: "students" }, { key: "users" }]}
      rowActions={(r) => <button onClick={() => { app.selectSchool(r.id); }}>Open</button>} /></>);
}
export function Settings() {
  const app = useApp(); const u = app.me.user; const isAdmin = can(app, "settings:write"); const s = useLoad(() => (u.school_id || app.schoolId ? get("/school") : Promise.resolve({})), [app.schoolId]);
  return (<div><h1>Settings</h1><div className="grid"><div className="card"><h2>My profile</h2><Form initial={u} fields={[{ name: "full_name", required: true }, { name: "phone" }]}
    onSubmit={async (v) => { await put("/auth/profile", v); app.toast("Profile updated"); app.reloadMe(); }} /></div>
    <div className="card"><h2>Change password</h2><Form submit="Change" fields={[{ name: "current_password", type: "password", required: true }, { name: "new_password", type: "password", required: true }]}
      onSubmit={async (v) => { await post("/auth/change-password", v); app.toast("Password changed"); }} /></div>
    {isAdmin && <Load s={s}>{(d) => d.id ? <div className="card"><h2>School settings</h2><Form initial={d} fields={[{ name: "name", required: true }, { name: "address" }, { name: "city" }, { name: "phone" }, { name: "email" }, { name: "logo" }, { name: "show_rank", type: "select-int", options: [{ value: 1, label: "Show rank on report cards" }, { value: 0, label: "Hide rank" }], required: true }]}
      onSubmit={async (v) => { await patch("/school", v); app.toast("School updated"); app.reloadMe(); }} /></div> : null}</Load>}</div></div>);
}
