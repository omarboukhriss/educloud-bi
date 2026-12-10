import { useCallback, useEffect, useState } from "react";
import { get, setSchool } from "./api.js";
import { Ctx, Toast, useLoad } from "./ui.jsx";
import { Icon, navIcon } from "./icons.jsx";

function Sidebar({ brand, visible, groups, route, notes, go, open, onClose }) {
  return (
    <nav className={"side" + (open ? " open" : "")} aria-label="Main navigation">
      <a className="brand" href="/" onClick={(event) => { event.preventDefault(); go("/"); }}>
        <span className="brand-mark" aria-hidden="true">E</span>
        <span>{brand}</span>
      </a>
      <div className="nav-links">
        {groups.map((group) => (
          <div className="nav-group" key={group || "home"}>
            {group && <div className="grp">{group}</div>}
            {visible.filter((item) => item[2] === group).map((item) => (
              <a
                key={item[0]}
                href={item[0]}
                className={route === item[0] ? "on" : ""}
                aria-current={route === item[0] ? "page" : undefined}
                onClick={(event) => { event.preventDefault(); go(item[0]); }}
              >
                <Icon name={navIcon(item[0])} className="nav-ico" size={17} />
                <span>{item[1]}</span>
                {item[0] === "/messages" && notes.unread_messages > 0 && (
                  <span className="nav-count">{notes.unread_messages}</span>
                )}
              </a>
            ))}
          </div>
        ))}
      </div>
      <div className="side-foot">EduCloud BI · School operating platform</div>
    </nav>
  );
}

function Topbar({ currentLabel, isSuper, schoolId, schools, selectSchool, me, notes, go, logout, theme, toggleTheme, onMenu }) {
  return (
    <header className="top">
      <div className="top-school">
        <button className="menu-btn" onClick={onMenu} aria-label="Toggle navigation"><Icon name="menu" size={18} /></button>
        <div className="workspace-breadcrumb">
          <span>Workspace</span><i aria-hidden="true">/</i><b>{currentLabel}</b>
        </div>
        {isSuper && (
          <label className="school-select">
            <span className="sr-only">Select school</span>
            <select value={schoolId || ""} onChange={(event) => event.target.value && selectSchool(Number(event.target.value))}>
              <option value="">Select school…</option>
              {(schools.data?.items || []).map((school) => (
                <option key={school.id} value={school.id}>{school.name}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div className="top-actions">
        <button className="icon-btn theme-btn" onClick={toggleTheme}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} title={theme === "dark" ? "Light mode" : "Dark mode"}>
          <Icon name={theme === "dark" ? "sun" : "moon"} size={17} />
        </button>
        <a href="/notifications" className="bell" aria-label={`Notifications${notes.unread ? `, ${notes.unread} unread` : ""}`}
          onClick={(event) => { event.preventDefault(); go("/notifications"); }}>
          <Icon name="bell" size={17} />
          {notes.unread > 0 && <span className="notification-count">{notes.unread}</span>}
        </a>
        <div className="user-summary">
          <span className="user-avatar" aria-hidden="true">{me.user.full_name?.charAt(0) || "U"}</span>
          <span className="user-name">{me.user.full_name}<small>{me.role_name}</small></span>
        </div>
        <button className="sign-out" onClick={logout} aria-label="Sign out">
          <Icon name="logout" size={16} /><span>Sign out</span>
        </button>
      </div>
    </header>
  );
}

export function Shell({ me, routes, allowed, reloadMe, logout }) {
  const [route, setRoute] = useState(location.pathname.replace(/\/+$/, "") || "/");
  const [toast, setToast] = useState(null);
  const [metaKey, setMetaKey] = useState(0);
  const [schoolId, setSchoolId] = useState(null);
  const [notes, setNotes] = useState({ unread: 0, unread_messages: 0 });
  const [menuOpen, setMenuOpen] = useState(false);
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  const isSuper = me.user.role === "super_admin";
  const schools = useLoad(() => (isSuper ? get("/schools") : Promise.resolve(null)), []);
  const ready = !isSuper || schoolId;
  const meta = useLoad(() => (ready ? get("/meta") : Promise.resolve(null)), [metaKey, schoolId, ready]);
  const go = useCallback((path) => {
    history.pushState(null, "", path);
    setRoute(location.pathname.replace(/\/+$/, "") || "/");
    setMenuOpen(false);
    window.scrollTo(0, 0);
  }, []);
  const flash = useCallback((text, bad) => {
    setToast({ text, bad });
    setTimeout(() => setToast(null), 3500);
  }, []);
  const refreshNotes = useCallback(() => {
    if (ready) get("/notifications").then(setNotes).catch(() => {});
  }, [ready]);
  const toggleTheme = useCallback(() => {
    setTheme((current) => {
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("educloud-theme", next); } catch (e) {}
      return next;
    });
  }, []);

  useEffect(() => {
    const handlePopState = () => setRoute(location.pathname.replace(/\/+$/, "") || "/");
    addEventListener("popstate", handlePopState);
    return () => removeEventListener("popstate", handlePopState);
  }, []);
  useEffect(() => {
    refreshNotes();
    const timer = setInterval(refreshNotes, 60000);
    return () => clearInterval(timer);
  }, [refreshNotes, schoolId]);

  const selectSchool = (id) => {
    setSchool(id);
    setSchoolId(id);
    setMetaKey((key) => key + 1);
    go("/");
  };
  const app = {
    me,
    meta: meta.data,
    toast: flash,
    go,
    refreshNotes,
    reloadMe,
    reloadMeta: () => setMetaKey((key) => key + 1),
    schoolId,
    selectSchool,
  };
  const visible = routes.filter((item) => allowed(me, item[3]) && (isSuper ? item[0] !== "/messages" : item[0] !== "/schools"));
  const current = routes.find((item) => item[0] === route);
  const groups = [...new Set(visible.map((item) => item[2]))];
  const Page = current?.[4];

  return (
    <Ctx.Provider value={app}>
      <div className="shell">
        <Sidebar brand={me.school?.name || "EduCloud BI"} visible={visible} groups={groups} route={route} notes={notes}
          go={go} open={menuOpen} onClose={() => setMenuOpen(false)} />
        <div className={"scrim" + (menuOpen ? " show" : "")} onClick={() => setMenuOpen(false)} aria-hidden="true" />
        <div className="main">
          <Topbar currentLabel={current?.[1] || "EduCloud"} isSuper={isSuper} schoolId={schoolId} schools={schools}
            selectSchool={selectSchool} me={me} notes={notes} go={go} logout={logout}
            theme={theme} toggleTheme={toggleTheme} onMenu={() => setMenuOpen((o) => !o)} />
          <main className="page">
            {!ready
              ? <div className="empty-state"><span className="empty-icon"><Icon name="building" size={26} /></span><h2>Choose a workspace</h2><p>Select a school above to begin.</p></div>
              : meta.loading && !meta.data
                ? <p className="mute loading"><span className="spinner" /> Loading your workspace…</p>
                : meta.error
                  ? <p className="err">{meta.error}</p>
                  : current && allowed(me, current[3])
                    ? <Page key={route + schoolId} />
                    : <h1>Page not found or access denied</h1>}
          </main>
        </div>
      </div>
      <Toast t={toast} />
    </Ctx.Provider>
  );
}
