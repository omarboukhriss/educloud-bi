import { fmt } from "./ui.jsx";

const COLORS = ["#4f46e5", "#06b6d4", "#f59e0b", "#e11d48", "#8b5cf6", "#10b981"];
const GRID = { stroke: "currentColor", strokeOpacity: .12 };
const LABEL = { fill: "currentColor", fillOpacity: .55, fontSize: 12 };
const W = 520, H = 220, P = { l: 44, r: 10, t: 10, b: 40 };

export function BarChart({ data, x = "label", y = "value", horizontal }) {
  const max = Math.max(1, ...data.map((d) => d[y] || 0));
  if (horizontal || data.length > 12) return (<div>{data.slice(0, 20).map((d, i) => (<div key={i} className="row" style={{ marginBottom: 4 }}>
    <span style={{ width: 130, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{d[x]}</span>
    <div className="bar sp"><i style={{ width: (100 * (d[y] || 0)) / max + "%" }} /></div><b>{fmt(d[y])}</b></div>))}</div>);
  const bw = (W - P.l - P.r) / data.length;
  return (<svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img">
    <defs><linearGradient id="ecBar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stopColor={COLORS[0]} /><stop offset="1" stopColor={COLORS[4]} />
    </linearGradient></defs>
    {[0, 0.5, 1].map((t) => (<g key={t}><line x1={P.l} x2={W - P.r} y1={H - P.b - t * (H - P.t - P.b)} y2={H - P.b - t * (H - P.t - P.b)} {...GRID} />
      <text x={P.l - 4} y={H - P.b - t * (H - P.t - P.b) + 4} textAnchor="end" {...LABEL}>{fmt(max * t, 0)}</text></g>))}
    {data.map((d, i) => { const h = ((d[y] || 0) / max) * (H - P.t - P.b); return (<g key={i}>
      <rect x={P.l + i * bw + bw * 0.15} y={H - P.b - h} width={bw * 0.7} height={h} rx="6" fill="url(#ecBar)" opacity=".92"><title>{d[x]}: {fmt(d[y])}</title></rect>
      <text x={P.l + i * bw + bw / 2} y={H - P.b + 15} textAnchor="middle" {...LABEL}>{String(d[x]).slice(0, 9)}</text></g>); })}
  </svg>);
}

export function LineChart({ data, x = "label", series = ["value"], forecastFrom }) {
  if (!data.length) return <p className="mute">No data</p>;
  const all = data.flatMap((d) => series.map((s) => d[s]).filter((v) => v != null));
  const min = Math.min(0, ...all), max = Math.max(1, ...all);
  const px = (i) => P.l + (data.length === 1 ? 0.5 : i / (data.length - 1)) * (W - P.l - P.r);
  const py = (v) => H - P.b - ((v - min) / (max - min || 1)) * (H - P.t - P.b);
  return (<svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img">
    {[0, 0.5, 1].map((t) => (<g key={t}><line x1={P.l} x2={W - P.r} y1={py(min + (max - min) * t)} y2={py(min + (max - min) * t)} {...GRID} />
      <text x={P.l - 4} y={py(min + (max - min) * t) + 4} textAnchor="end" {...LABEL}>{fmt(min + (max - min) * t, 0)}</text></g>))}
    {series.map((s, k) => (<polyline key={s} fill="none" stroke={COLORS[k % COLORS.length]} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"
      points={data.map((d, i) => d[s] == null ? null : `${px(i)},${py(d[s])}`).filter(Boolean).join(" ")} />))}
    {data.map((d, i) => series.map((s, k) => d[s] == null ? null : (<circle key={s + i} cx={px(i)} cy={py(d[s])} r="4" fill={COLORS[k % COLORS.length]} stroke="var(--surface)" strokeWidth="2"><title>{d[x]}: {fmt(d[s])}</title></circle>)))}
    {data.map((d, i) => (i % Math.ceil(data.length / 8) === 0 ? <text key={i} x={px(i)} y={H - P.b + 15} textAnchor="middle" {...LABEL}>{String(d[x]).slice(0, 10)}</text> : null))}
    {series.length > 1 && series.map((s, k) => <text key={s} x={P.l + 6 + k * 90} y={H - 4} fontSize="11" fill={COLORS[k % COLORS.length]}>● {s}</text>)}
  </svg>);
}

export function Donut({ data }) {
  const total = data.reduce((a, d) => a + (d.value || 0), 0) || 1; let acc = 0; const R = 60, r = 36;
  const pt = (a, rad) => [80 + rad * Math.sin(a), 80 - rad * Math.cos(a)];
  return (<div className="row"><svg viewBox="0 0 160 160" width="150">{data.map((d, i) => {
    const a0 = (acc / total) * 2 * Math.PI; acc += d.value || 0; const a1 = (acc / total) * 2 * Math.PI - (d.value === total ? 0.001 : 0);
    const big = a1 - a0 > Math.PI ? 1 : 0; const [x0, y0] = pt(a0, R), [x1, y1] = pt(a1, R), [x2, y2] = pt(a1, r), [x3, y3] = pt(a0, r);
    return <path key={i} fill={COLORS[i % 6]} d={`M${x0},${y0} A${R},${R} 0 ${big} 1 ${x1},${y1} L${x2},${y2} A${r},${r} 0 ${big} 0 ${x3},${y3}Z`}><title>{d.label}: {d.value}</title></path>; })}</svg>
    <div>{data.map((d, i) => <div key={i}><span style={{ color: COLORS[i % 6] }}>●</span> {d.label}: <b>{fmt(d.value)}</b></div>)}</div></div>);
}

export function Heatmap({ data }) {
  const rows = [...new Set(data.map((d) => d.row))], cols = [...new Set(data.map((d) => d.col))].sort();
  const vals = data.map((d) => d.value), lo = Math.min(...vals), hi = Math.max(...vals);
  const cell = Object.fromEntries(data.map((d) => [d.row + "|" + d.col, d.value]));
  return (<div className="scroll"><table><thead><tr><th />{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead><tbody>
    {rows.map((r) => (<tr key={r}><th>{r}</th>{cols.map((c) => { const v = cell[r + "|" + c]; const t = v == null ? 0 : (v - lo) / (hi - lo || 1);
      return <td key={c} style={{ background: v == null ? "var(--surface-2)" : `rgba(79,70,229,${0.1 + 0.8 * t})`, color: t > 0.6 ? "#fff" : "inherit" }}>{fmt(v)}</td>; })}</tr>))}</tbody></table></div>);
}

export function Scatter({ data }) {
  const xs = data.map((d) => d.x), ys = data.map((d) => d.y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const px = (v) => P.l + ((v - x0) / (x1 - x0 || 1)) * (W - P.l - P.r), py = (v) => H - P.b - ((v - y0) / (y1 - y0 || 1)) * (H - P.t - P.b);
  return (<svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img"><line x1={P.l} x2={W - P.r} y1={H - P.b} y2={H - P.b} {...GRID} /><line x1={P.l} x2={P.l} y1={P.t} y2={H - P.b} {...GRID} />
    {data.map((d, i) => <circle key={i} cx={px(d.x)} cy={py(d.y)} r="4.5" fill={COLORS[0]} opacity=".7" stroke="var(--surface)" strokeWidth="1.5"><title>{d.label}: {d.x}%, {d.y}/20</title></circle>)}
    <text x={W / 2} y={H - 6} fontSize="11" textAnchor="middle" {...LABEL}>Attendance rate (%)</text>
    <text x="10" y={H / 2} fontSize="11" transform={`rotate(-90 10 ${H / 2})`} {...LABEL}>Average</text></svg>);
}
