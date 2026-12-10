import { useState } from "react";
import { download, get, post } from "./api.js";
import { BarChart, Donut, Heatmap, LineChart, Scatter } from "./charts.jsx";
import { Form, Kpi, Load, Table, Tag, fmt, title, useApp, useLoad } from "./ui.jsx";
import { Icon } from "./icons.jsx";

export const DASHBOARDS = {
  general: "General overview", academic: "Academic", attendance: "Attendance", financial: "Financial", teachers: "Teachers",
  enrollment: "Enrollment", communication: "Communication", resources: "Resources", "early-warning": "Early warning", strategic: "Strategic",
};
const TIME = /^(\d{4}-\d{2}|\d{2}\/\d{2}|.*\bT\d\b|\d{4}-\d{4})/;

export function Filters({ f, setF }) {
  const app = useApp(); const m = app.meta;
  const set = (k, v) => setF({ ...f, [k]: v });
  return (<div className="card row filter-panel">
    <select value={f.year_id || ""} onChange={(e) => set("year_id", e.target.value)}><option value="">Active year</option>{m.years.map((y) => <option key={y.id} value={y.id}>{y.name}</option>)}</select>
    <select value={f.term || ""} onChange={(e) => set("term", e.target.value)}><option value="">All terms</option>{[1, 2, 3].map((t) => <option key={t} value={t}>Term {t}</option>)}</select>
    <select value={f.level || ""} onChange={(e) => set("level", e.target.value)}><option value="">All levels</option>{m.levels.map((l) => <option key={l}>{l}</option>)}</select>
    <select value={f.class_id || ""} onChange={(e) => set("class_id", e.target.value)}><option value="">All classes</option>{m.classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
    <select value={f.subject_id || ""} onChange={(e) => set("subject_id", e.target.value)}><option value="">All subjects</option>{m.subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
    <input type="date" value={f.from || ""} onChange={(e) => set("from", e.target.value)} title="From" />
    <input type="date" value={f.to || ""} onChange={(e) => set("to", e.target.value)} title="To" />
    <button onClick={() => setF({})}>Reset</button></div>);
}

function Block({ k, v }) {
  const label = title(k);
  if (k === "kpis" || (v && !Array.isArray(v) && typeof v === "object" && Object.values(v).every((x) => x === null || typeof x !== "object"))) {
    return (<div className="kpis">{Object.entries(v).map(([n, x]) => <Kpi key={n} label={title(n)} value={x} />)}</div>);
  }
  if (k === "alerts") return (<div className="card"><h2>Alerts</h2>{v.length ? v.map((a, i) => <div key={i}><Tag v={a.severity} /> {a.text}</div>) : <span className="mute">No alerts</span>}</div>);
  if (k === "heatmap") return <div className="card"><h2>{label}</h2><Heatmap data={v} /></div>;
  if (k === "vs_performance") return <div className="card"><h2>Attendance vs performance</h2><Scatter data={v} /></div>;
  if (Array.isArray(v)) {
    if (!v.length) return <div className="card"><h2>{label}</h2><span className="mute">No data</span></div>;
    const first = v[0];
    if (typeof first === "object" && "label" in first && "value" in first && Object.keys(first).length <= 4 && typeof first.value === "number") {
      const chart = v.length <= 6 && /pass|status|split|gender|share/i.test(k) ? <Donut data={v} /> : TIME.test(String(first.label)) ? <LineChart data={v} /> : <BarChart data={v} />;
      return <div className="card"><h2>{label}</h2>{chart}</div>;
    }
    const cols = Object.keys(first).filter((c) => typeof first[c] !== "object" && !/_id$|^id$/.test(c)).slice(0, 8)
      .map((c) => ({ key: c, render: ["level", "severity", "status"].includes(c) ? (r) => <Tag v={r[c]} /> : undefined }));
    return <div className="card"><h2>{label}</h2><Table columns={cols} rows={v.slice(0, 30)} /></div>;
  }
  if (typeof v === "object" && v) return <div className="card"><h2>{label}</h2>{Object.entries(v).map(([a, b]) => <Block key={a} k={a} v={b} />)}</div>;
  return <div className="kpis"><Kpi label={label} value={v} /></div>;
}

export function Analytics({ name }) {
  const [f, setF] = useState({});
  const s = useLoad(() => get("/analytics/" + name, f), [name, JSON.stringify(f)]);
  const app = useApp(); const q = { ...f };
  return (<div>
    <header className="page-hero">
      <div>
        <p className="eyebrow">Business intelligence</p>
        <h1 className="hero-title">{DASHBOARDS[name]} <span className="accent">dashboard</span></h1>
        <p className="hero-sub">Live indicators across your selected filters.</p>
      </div>
      <div className="row">
        <button onClick={() => download(`/analytics/${name}/export`, { ...q, format: "pdf" }, `bi-${name}.pdf`).catch((e) => app.toast(e.message, true))}><Icon name="download" size={15} /> PDF</button>
        <button onClick={() => download(`/analytics/${name}/export`, { ...q, format: "csv" }, `bi-${name}.csv`).catch((e) => app.toast(e.message, true))}><Icon name="download" size={15} /> CSV</button>
      </div>
    </header>
    <Filters f={f} setF={setF} />
    <Load s={s}>{(d) => (<>{["kpis", "alerts"].filter((k) => d[k]).map((k) => <Block key={k} k={k} v={d[k]} />)}
      <div className="grid">{Object.entries(d).filter(([k]) => !["kpis", "alerts"].includes(k)).map(([k, v]) => <Block key={k} k={k} v={v} />)}</div></>)}</Load></div>);
}

export function Risk() {
  const app = useApp(); const [level, setLevel] = useState(""); const [page, setPage] = useState(1);
  const s = useLoad(() => get("/risk", { level, page, page_size: 15 }), [level, page]);
  return (<div><h1>Early warning – students at risk</h1>
    <div className="row"><select value={level} onChange={(e) => { setLevel(e.target.value); setPage(1); }}><option value="">All levels</option><option>high</option><option>medium</option><option>low</option></select></div>
    <Load s={s}>{(d) => (<div className="card"><Table rows={d.items} columns={[
      { key: "student" }, { key: "class_name", label: "Class" }, { key: "average" }, { key: "attendance_rate", label: "Attendance %" },
      { key: "overdue_amount", label: "Overdue" }, { key: "score" }, { key: "level", render: (r) => <Tag v={r.level} /> },
      { key: "reasons", render: (r) => (r.reasons || []).join("; ") }]} />
      <div className="pager"><button disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><Icon name="chevronLeft" size={15} /></button><span>Page {page} · {fmt(d.total)} students</span>
        <button disabled={page * d.page_size >= d.total} onClick={() => setPage(page + 1)} aria-label="Next page"><Icon name="chevronRight" size={15} /></button></div></div>)}</Load></div>);
}

export function Forecasts() {
  const s = useLoad(() => get("/forecasts"), []);
  const [sim, setSim] = useState(null);
  return (<div><h1>Forecasts & what-if simulation</h1><Load s={s}>{(d) => {
    const e = d.enrollment; const series = [...e.history.map((h) => ({ label: h.label, actual: h.value })), ...e.forecast.map((h) => ({ label: h.label, forecast: h.value }))];
    return (<><div className="grid"><div className="card"><h2>Enrollment (actual vs forecast)</h2><LineChart data={series} series={["actual", "forecast"]} />
      <p className="mute">{e.method} · R² {fmt(e.r2, 2)}</p></div>
      <div className="card"><h2>Revenue</h2><BarChart data={d.revenue.by_year.map((y) => ({ label: y.label, value: y.collected }))} />
        {d.revenue.next_year
          ? <p>Next year: <b>{fmt(d.revenue.next_year.collected)}</b> collected of {fmt(d.revenue.next_year.expected)} expected</p>
          : <p className="mute">Next-year estimate unavailable (needs a completed year and enrollment history).</p>}
        <p>Next month ({d.revenue.next_month.month}): <b>{fmt(d.revenue.next_month.value)}</b></p></div></div>
      <div className="card"><h2><Icon name="layers" size={17} /> Capacity baseline</h2><div className="kpis">{Object.entries(d.capacity).map(([k, v]) => <Kpi key={k} label={title(k)} value={v} />)}</div>
        <h2>What-if: change in students</h2>
        <Form submit="Simulate" fields={[{ name: "changes", label: "Student changes (comma separated, e.g. 50,100,-50)", default: "50,100,-50" }, { name: "class_size", type: "number", label: "Class size (optional)" }, { name: "teacher_hours", type: "number", label: "Teacher hours/week (optional)" }]}
          onSubmit={async (v) => setSim(await post("/forecasts/simulate", { changes: String(v.changes).split(",").map((x) => parseInt(x, 10)).filter((x) => !isNaN(x)), class_size: v.class_size, teacher_hours: v.teacher_hours }))} />
        {sim && <Table rows={sim.scenarios.map((x, i) => ({ id: i, ...Object.fromEntries(Object.entries(x).filter(([, v]) => typeof v !== "object")) }))}
          columns={Object.keys(sim.scenarios[0]).filter((k) => typeof sim.scenarios[0][k] !== "object").map((k) => ({ key: k }))} />}</div></>);
  }}</Load></div>);
}

export function Recommendations() {
  const app = useApp(); const s = useLoad(() => get("/recommendations"), []);
  return (<div><h1>Decision support – recommendations</h1><Load s={s}>{(d) => (d.items.length ? d.items.map((r, i) => (
    <div className="card" key={i}><div className="row"><Tag v={r.severity} /><b>{r.title}</b><span className="mute">{r.category}</span><span className="sp" />
      {r.link && <a href={r.link} onClick={(e) => { e.preventDefault(); app.go(r.link); }}>Open</a>}</div>
      <div className="mute">Evidence: {r.evidence}</div><div>Action: {r.action}</div></div>)) : <p className="mute">No recommendations right now.</p>)}</Load></div>);
}
