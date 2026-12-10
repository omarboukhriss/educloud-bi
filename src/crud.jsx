import { useState } from "react";
import { del, download, get, patch, post } from "./api.js";
import { Form, Load, Modal, Pager, Table, can, useApp, useLoad } from "./ui.jsx";

export const opts = (list, label = (x) => x.name) => (list || []).map((x) => ({ value: x.id ?? x, label: label(x) }));
export const person = (x) => `${x.first_name} ${x.last_name}`;

/* Generic list with search, filters, paging, CSV export, create / edit / delete modals. */
export function ListPage({ title, path, columns, filters = [], search = true, create, edit, writePerm, remove, extra, csv, onRow, params = {}, rowActions }) {
  const app = useApp();
  const [q, setQ] = useState(""); const [page, setPage] = useState(1); const [f, setF] = useState({}); const [modal, setModal] = useState(null);
  const s = useLoad(() => get(path, { q, page, page_size: 15, ...f, ...params }), [path, q, page, JSON.stringify(f), JSON.stringify(params)]);
  const writable = !writePerm || can(app, writePerm);
  const done = (msg) => { setModal(null); app.toast(msg); s.reload(); };
  const cols = [...columns];
  if (writable && (edit || remove || rowActions)) cols.push({ key: "_a", label: "", render: (r) => (<span className="row" onClick={(e) => e.stopPropagation()}>
    {rowActions && rowActions(r, s.reload)}
    {edit && <button onClick={() => setModal({ edit: r })}>Edit</button>}
    {remove && <button className="dng" onClick={async () => { if (confirm("Delete this record?")) try { await del(`${path}/${r.id}`); done("Deleted"); } catch (e) { app.toast(e.message, true); } }}>Delete</button>}</span>) });
  return (<div><div className="row page-heading"><h1 className="sp">{title}</h1>
    {csv && <button onClick={() => download(path, { q, ...f, ...params, format: "csv" }, csv + ".csv").catch((e) => app.toast(e.message, true))}>Export CSV</button>}
    {extra}{create && writable && <button className="pri" onClick={() => setModal({})}>+ New</button>}</div>
    <div className="row page-toolbar">{search && <input placeholder="Search…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />}
      {filters.map((fl) => (<select key={fl.name} value={f[fl.name] || ""} onChange={(e) => { setF({ ...f, [fl.name]: e.target.value }); setPage(1); }}>
        <option value="">{fl.label}</option>{fl.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>))}</div>
    <div className="card data-card"><Load s={s}>{(d) => (<><Table columns={cols} rows={d.items} onRow={onRow} /><Pager data={d} page={page} setPage={setPage} />{d.totals && <p className="table-totals">{Object.entries(d.totals).map(([k, v]) => `${k}: ${v}`).join(" · ")}</p>}</>)}</Load></div>
    {modal && (<Modal title={modal.edit ? "Edit" : "New"} onClose={() => setModal(null)}>
      <Form fields={(modal.edit ? edit : create).fields} initial={modal.edit || {}} onCancel={() => setModal(null)}
        onSubmit={async (v) => { if (modal.edit) await patch(`${path}/${modal.edit.id}`, v); else await post(path, create.map ? create.map(v) : v); done("Saved"); }} />
    </Modal>)}</div>);
}
