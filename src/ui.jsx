import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError } from "./api.js";
import { Icon, metricStyle } from "./icons.jsx";

export const Ctx = createContext(null);
export const useApp = () => useContext(Ctx);
export const can = (app, perm) => app.me.permissions.includes(perm);

export function useLoad(fn, deps) {
  const [state, set] = useState({ loading: true, data: null, error: null });
  const reload = useCallback(() => {
    set((s) => ({ ...s, loading: true, error: null }));
    return fn().then((data) => set({ loading: false, data, error: null }))
      .catch((e) => set({ loading: false, data: null, error: e.message || "Error" }));
  }, deps); // eslint-disable-line
  useEffect(() => { reload(); }, [reload]);
  return { ...state, reload };
}

export function Load({ s, children }) {
  if (s.loading && !s.data) return <p className="mute loading"><span className="spinner" /> Loading…</p>;
  if (s.error) return <p className="err">{s.error}</p>;
  return s.data ? children(s.data) : null;
}

export const fmt = (v, d = 1) => (typeof v === "number" ? (Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: d })) : v ?? "–");
export const title = (k) => String(k).replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
export const Tag = ({ v }) => (v == null ? "–" : <span className={"tag " + v}>{String(v).replace(/_/g, " ")}</span>);

// A metric card with an automatic icon/tone inferred from the metric name.
export function Kpi({ label, value, icon, tone, hint, children }) {
  const style = metricStyle(label || "");
  return (<div className={`kpi tone-${tone || style.tone}`}>
    <span className="kpi-icon"><Icon name={icon || style.icon} size={20} /></span>
    <div className="kpi-text">
      <b className="kpi-value">{children ?? fmt(value)}</b>
      <span className="kpi-label">{label}</span>
      {hint && <em className="kpi-hint">{hint}</em>}
    </div>
  </div>);
}

export function Modal({ title: t, onClose, children }) {
  return (<div className="modal" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
    <div>
      <div className="row"><h2 className="sp">{t}</h2>
        <button className="modal-x" onClick={onClose} aria-label="Close"><Icon name="x" size={17} /></button>
      </div>
      {children}
    </div>
  </div>);
}

export function Toast({ t }) {
  return t ? <div className={"toast " + (t.bad ? "bad" : "")} role="status">
    <span className="toast-ico"><Icon name={t.bad ? "alert" : "checkPlain"} size={14} /></span>
    <span>{t.text}</span>
  </div> : null;
}

// Field: {name,label,type: text|number|date|time|select|textarea|checkbox|multi, options:[{value,label}], required}
export function Form({ fields, initial = {}, onSubmit, submit = "Save", onCancel }) {
  const [v, setV] = useState(() => Object.fromEntries(fields.map((f) => [f.name, initial[f.name] ?? (f.type === "checkbox" ? false : f.type === "multi" ? [] : f.default ?? "")])));
  const [err, setErr] = useState({}); const [msg, setMsg] = useState(""); const [busy, setBusy] = useState(false);
  const set = (n, x) => setV((o) => ({ ...o, [n]: x }));
  async function go(e) {
    e.preventDefault(); setBusy(true); setErr({}); setMsg("");
    const out = {};
    for (const f of fields) {
      let x = v[f.name];
      if (f.type === "number" || f.type === "select-int") x = x === "" || x == null ? null : Number(x);
      else if (f.type === "multi") x = x.map(Number);
      else if (x === "" && !f.required) x = null;
      out[f.name] = x;
    }
    try { await onSubmit(out); } catch (ex) { setMsg(ex.message); setErr(ex instanceof ApiError ? ex.fields : {}); }
    setBusy(false);
  }
  return (<form onSubmit={go}>
    {fields.map((f) => (<label className="f" key={f.name}><span>{f.label || title(f.name)}</span>
      {f.type === "select" || f.type === "select-int" ? (
        <select value={v[f.name] ?? ""} required={f.required} onChange={(e) => set(f.name, e.target.value)}>
          <option value="">{f.required ? "Select…" : "—"}</option>{f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
      ) : f.type === "multi" ? (
        <select multiple value={v[f.name].map(String)} onChange={(e) => set(f.name, [...e.target.selectedOptions].map((o) => o.value))}>
          {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
      ) : f.type === "textarea" ? (
        <textarea rows={4} value={v[f.name] ?? ""} required={f.required} onChange={(e) => set(f.name, e.target.value)} />
      ) : f.type === "checkbox" ? (
        <input type="checkbox" checked={!!v[f.name]} onChange={(e) => set(f.name, e.target.checked)} style={{ width: "auto" }} />
      ) : (<input type={f.type || "text"} step={f.type === "number" ? "any" : undefined} value={v[f.name] ?? ""} required={f.required}
        onChange={(e) => set(f.name, e.target.value)} />)}
      {err[f.name] && <em className="err">{String(err[f.name])}</em>}</label>))}
    {msg && <p className="err">{msg}</p>}
    <div className="row"><button className="pri" disabled={busy}>{submit}</button>{onCancel && <button type="button" onClick={onCancel}>Cancel</button>}</div>
  </form>);
}

export function Pager({ data, page, setPage }) {
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  return (<div className="pager">
    <button disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><Icon name="chevronLeft" size={15} /></button>
    <span>Page {page} / {pages} · {fmt(data.total)} rows</span>
    <button disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next page"><Icon name="chevronRight" size={15} /></button>
  </div>);
}

// columns: [{key,label,render?(row),sort?}]
export function Table({ columns, rows, onRow, empty = "No data" }) {
  if (!rows.length) return <p className="mute">{empty}</p>;
  return (<div className="scroll"><table><thead><tr>{columns.map((c) => <th key={c.key}>{c.label ?? title(c.key)}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => (<tr key={r.id ?? i} className={onRow ? "click" : ""} onClick={onRow ? () => onRow(r) : undefined}>
      {columns.map((c) => <td key={c.key}>{c.render ? c.render(r) : fmt(r[c.key])}</td>)}</tr>))}</tbody></table></div>);
}
