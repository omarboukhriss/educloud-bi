import { useState } from "react";
import { post } from "./api.js";
import { Form } from "./ui.jsx";

export function Auth({ onLogin }) {
  const [mode, setMode] = useState(new URLSearchParams(location.search).get("token") ? "reset" : "login");
  const [info, setInfo] = useState("");
  const token = new URLSearchParams(location.search).get("token");

  return (
    <main className="auth-page">
      <section className="login card">
        <aside className="auth-visual">
          <div className="auth-visual-brand">
            <span className="brand-mark" aria-hidden="true">E</span>
            <strong>EduCloud <span>BI</span></strong>
          </div>
          <div className="auth-visual-copy">
            <p className="visual-eyebrow">THE SCHOOL OPERATING PLATFORM</p>
            <h2>One clear view of your school.</h2>
            <p>Bring academics, finance and communication together in one workspace.</p>
          </div>
          <div className="auth-preview" aria-hidden="true">
            <div className="preview-heading">
              <span>School overview</span>
              <span className="preview-status"><i /> All systems</span>
            </div>
            <div className="preview-row">
              <span className="preview-icon academics">A</span>
              <span className="preview-label"><b>Academics</b><small>Classes &amp; progress</small></span>
              <span className="preview-meter"><i style={{ width: "76%" }} /></span>
            </div>
            <div className="preview-row">
              <span className="preview-icon finance">F</span>
              <span className="preview-label"><b>Finance</b><small>Fees &amp; payments</small></span>
              <span className="preview-meter"><i style={{ width: "58%" }} /></span>
            </div>
            <div className="preview-row">
              <span className="preview-icon communication">C</span>
              <span className="preview-label"><b>Communication</b><small>Messages &amp; updates</small></span>
              <span className="preview-meter"><i style={{ width: "88%" }} /></span>
            </div>
          </div>
          <p className="auth-visual-foot">A little more clarity for every school day.</p>
        </aside>

        <div className="auth-form-panel">
          <div className="login-brand">
            <span className="brand-mark" aria-hidden="true">E</span>
            <div>
              <p className="eyebrow">School management</p>
              <h1>EduCloud <span>BI</span></h1>
            </div>
          </div>
          <h2 className="auth-heading">
            {mode === "login" ? "Welcome back"
              : mode === "forgot" ? "Reset your password"
                : "Set a new password"}
          </h2>
          <p className="auth-intro">
            {mode === "login" ? "Sign in to continue to your workspace."
              : mode === "forgot" ? "Enter your email and we’ll send a reset link if the account exists."
                : "Choose a new password to secure your account."}
          </p>
          {mode === "login" && (
            <Form
              submit="Sign in"
              fields={[
                { name: "email", type: "email", required: true },
                { name: "password", type: "password", required: true },
                { name: "remember", type: "checkbox", label: "Remember me" },
              ]}
              onSubmit={async (values) => onLogin(await post("/auth/login", values))}
            />
          )}
          {mode === "forgot" && (
            <Form
              submit="Send reset link"
              fields={[{ name: "email", type: "email", required: true }]}
              onSubmit={async (values) => {
                await post("/auth/forgot-password", values);
                setInfo("If the account exists, a reset link has been sent.");
              }}
            />
          )}
          {mode === "reset" && (
            <Form
              submit="Set new password"
              fields={[{ name: "password", type: "password", required: true, label: "New password (10+ chars, letters + digits/symbols)" }]}
              onSubmit={async (values) => {
                await post("/auth/reset-password", { token, password: values.password });
                history.replaceState(null, "", "/");
                setMode("login");
                setInfo("Password updated. Sign in.");
              }}
            />
          )}
          {info && <p className="auth-message" role="status">{info}</p>}
          <p className="auth-link">
            {mode === "login"
              ? <a href="#" onClick={(event) => { event.preventDefault(); setMode("forgot"); }}>Forgot password?</a>
              : <a href="#" onClick={(event) => { event.preventDefault(); setMode("login"); }}>Back to sign in</a>}
          </p>
          {mode === "login" && <p className="demo-hint">Demo: admin@demo.edu · EduDemo#2026</p>}
        </div>
      </section>
    </main>
  );
}
