const BASE = (window.EDUCLOUD_API_URL || "").replace(/\/$/, "");
let schoolId = null;
export const setSchool = (id) => { schoolId = id; };

export class ApiError extends Error {
  constructor(status, message, fields) { super(message); this.status = status; this.fields = fields || {}; }
}

export function qs(params) {
  const p = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") p.set(k, v); });
  const s = p.toString();
  return s ? "?" + s : "";
}

export async function api(method, path, body) {
  const headers = { "X-Requested-With": "educloud" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (schoolId) headers["X-School-Id"] = String(schoolId);
  const res = await fetch(BASE + "/api" + path, { method, headers, credentials: "include", body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, data.error || data.message || "Request failed", data.fields || data.details);
  return data;
}
export const get = (p, params) => api("GET", p + qs(params));
export const post = (p, b = {}) => api("POST", p, b);
export const put = (p, b = {}) => api("PUT", p, b);
export const patch = (p, b = {}) => api("PATCH", p, b);
export const del = (p) => api("DELETE", p);
export const url = (p, params) => BASE + "/api" + p + qs({ ...params, ...(schoolId ? { school_id: schoolId } : {}) });
// Files (PDF / CSV) need the auth cookie and the CSRF header, so they are fetched then saved.
export async function download(path, params, name) {
  const headers = { "X-Requested-With": "educloud" };
  if (schoolId) headers["X-School-Id"] = String(schoolId);
  const res = await fetch(BASE + "/api" + path + qs(params), { headers, credentials: "include" });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
