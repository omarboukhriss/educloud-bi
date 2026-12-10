import { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { get, post, setSchool } from "./api.js";
import { Analytics, DASHBOARDS, Forecasts, Recommendations, Risk } from "./bi.jsx";
import * as P from "./pages.jsx";
import { Auth } from "./auth.jsx";
import { Shell } from "./shell.jsx";
import { useApp } from "./ui.jsx";

const path = () => location.pathname.replace(/\/+$/, "") || "/";
const HomeRoute = () => {
  const { me } = useApp();
  const role = me.user.role;
  return ["teacher", "parent", "student"].includes(role) ? <P.Home />
    : role === "super_admin" ? <P.Schools />
      : role === "accountant" ? <Analytics name="financial" />
        : <Analytics name="general" />;
};

const ROUTES = [
  ["/", "Home", "", null, HomeRoute],
  ...Object.entries(DASHBOARDS).map(([key, label]) => [
    `/bi/${key}`, label, "Analytics",
    key === "financial" ? ["bi:read", "bi:finance"] : "bi:read",
    () => <Analytics name={key} />,
  ]),
  ["/risk", "At-risk students", "Analytics", "risk:read", Risk],
  ["/forecasts", "Forecasts", "Analytics", "bi:read", Forecasts],
  ["/recommendations", "Recommendations", "Analytics", "bi:read", Recommendations],
  ["/students", "Students", "School", "students:read", P.Students],
  ["/teachers", "Teachers", "School", "teachers:read", P.Teachers],
  ["/parents", "Parents", "School", "parents:read", P.Parents],
  ["/classes", "Classes", "School", "classes:read", P.Classes],
  ["/subjects", "Subjects", "School", "subjects:read", P.Subjects],
  ["/rooms", "Rooms", "School", "classes:write", P.Rooms],
  ["/years", "Academic years", "School", "years:write", P.Years],
  ["/timetable", "Timetable", "Teaching", "timetable:read", P.Timetable],
  ["/attendance", "Attendance", "Teaching", "attendance:read", P.Attendance],
  ["/grades", "Grades", "Teaching", "grades:read", P.Evaluations],
  ["/report-cards", "Report cards", "Teaching", "reportcards:read", P.ReportCards],
  ["/invoices", "Invoices", "Finance", "finance:read", P.Invoices],
  ["/fees", "Fees", "Finance", "finance:write", P.Fees],
  ["/payments", "Payments", "Finance", "finance:write", P.Payments],
  ["/messages", "Messages", "Communication", "messages:use", P.Messages],
  ["/announcements", "Announcements", "Communication", "announcements:read", P.Announcements],
  ["/notifications", "Notifications", "Communication", null, P.Notifications],
  ["/schools", "Schools", "Administration", "schools:manage", P.Schools],
  ["/users", "Users", "Administration", "users:manage", P.Users],
  ["/audit", "Audit log", "Administration", "audit:read", P.Audit],
  ["/settings", "Settings", "Administration", null, P.Settings],
];

const allowed = (me, permission) => !permission || (Array.isArray(permission)
  ? permission
  : [permission]).some((item) => me.permissions.includes(item));

function Root() {
  const [me, setMe] = useState(undefined);
  const load = useCallback(() => get("/auth/me").then(setMe).catch(() => setMe(null)), []);

  useEffect(() => { load(); }, [load]);

  if (me === undefined) return <p className="mute loading-screen"><span className="spinner" /> Loading…</p>;
  if (!me) return <Auth onLogin={setMe} />;

  return (
    <Shell
      me={me}
      routes={ROUTES}
      allowed={allowed}
      reloadMe={load}
      logout={async () => {
        await post("/auth/logout");
        setSchool(null);
        setMe(null);
        history.pushState(null, "", "/");
      }}
    />
  );
}

// Restore the saved theme (or follow the system preference) before rendering.
try {
  const saved = localStorage.getItem("educloud-theme");
  if (saved === "dark" || (!saved && matchMedia("(prefers-color-scheme: dark)").matches)) {
    document.documentElement.dataset.theme = "dark";
  }
} catch (e) {}

createRoot(document.getElementById("root")).render(<Root />);
