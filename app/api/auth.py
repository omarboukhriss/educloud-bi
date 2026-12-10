import secrets
import smtplib
from email.message import EmailMessage

from flask import Blueprint, current_app, g, jsonify, request
from pydantic import Field

from ..db import db
from ..errors import ApiError, invalid
from ..permissions import PERMISSIONS, ROLES
from ..security import (COOKIE, MAX_ATTEMPTS, WINDOW_MINUTES, client_ip, hash_password, require, set_cookie,
                        start_session, token_hash, verify_password)
from ..services import Schema, audit, body
from ..util import later, now

bp = Blueprint("auth", __name__)


class Login(Schema):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)
    remember: bool = False


class Forgot(Schema):
    email: str = Field(min_length=3, max_length=200)


class Reset(Schema):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(max_length=200)


class Change(Schema):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class Profile(Schema):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(None, max_length=40)


def check_strength(pw, field="password"):
    if len(pw) < 10 or pw.isalpha() or pw.isdigit():
        raise invalid("Use at least 10 characters mixing letters with numbers or symbols", field)


def me_payload(user):
    school = db().one("SELECT id, name, code, logo, city FROM schools WHERE id = ?", (user["school_id"],))
    return {"user": {k: user[k] for k in ("id", "email", "full_name", "phone", "role", "school_id")},
            "role_name": ROLES[user["role"]], "permissions": sorted(PERMISSIONS[user["role"]]), "school": school}


@bp.post("/auth/login")
def login():
    data = body(Login)
    email = data["email"].lower()
    key = f"{email}|{client_ip()}"
    since = later(minutes=-WINDOW_MINUTES)
    if db().scalar("SELECT COUNT(*) FROM login_attempts WHERE key = ? AND attempted_at > ?", (key, since)) >= MAX_ATTEMPTS:
        raise ApiError(429, f"Too many failed attempts. Try again in {WINDOW_MINUTES} minutes.")
    user = db().one("""SELECT u.*, sc.status AS school_status FROM users u LEFT JOIN schools sc ON sc.id = u.school_id
                       WHERE u.email = ?""", (email,))
    ok = verify_password(user and user["password_hash"], data["password"])
    if not ok or user["status"] != "active" or user["school_status"] == "disabled":
        db().insert("login_attempts", {"key": key, "attempted_at": now()})
        db().commit()  # keep the attempt even though the request fails
        raise ApiError(401, "Incorrect email or password, or the account is disabled")
    db().delete("login_attempts", key=key)
    token, max_age = start_session(user["id"], data["remember"])
    db().update("users", {"last_login_at": now()}, id=user["id"])
    audit("signed in", "session", user=user, school_id=user["school_id"])
    resp = jsonify(me_payload(user))
    set_cookie(resp, token, max_age)
    return resp


@bp.post("/auth/logout")
def logout():
    token = request.cookies.get(COOKIE)
    if token:
        db().delete("sessions", token_hash=token_hash(token))
    resp = jsonify(ok=True)
    resp.delete_cookie(COOKIE, path="/")
    return resp


@bp.get("/auth/me")
@require(school=False)
def me():
    return me_payload(g.user)


@bp.put("/auth/profile")
@require(school=False)
def profile():
    data = body(Profile)
    db().update("users", data, id=g.user["id"])
    audit("updated profile", "user", g.user["id"])
    return me_payload({**g.user, **data})


@bp.post("/auth/change-password")
@require(school=False)
def change_password():
    data = body(Change)
    stored = db().scalar("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],))
    if not verify_password(stored, data["current_password"]):
        raise invalid("Current password is incorrect", "current_password")
    check_strength(data["new_password"], "new_password")
    db().update("users", {"password_hash": hash_password(data["new_password"])}, id=g.user["id"])
    db().execute("DELETE FROM sessions WHERE user_id = ? AND id <> ?", (g.user["id"], g.user["session_id"]))
    audit("changed password", "user", g.user["id"])
    return {"ok": True}


def send_reset(email, link):
    cfg = current_app.config["EC"]
    if not cfg.SMTP_HOST:
        # No mail server configured: the operator reads the link from the server log (never from the API).
        current_app.logger.warning("PASSWORD RESET for %s: %s", email, link)
        return
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = "Reset your EduCloud BI password", cfg.MAIL_FROM, email
    msg.set_content(f"Use this link within one hour to set a new password:\n{link}")
    try:
        with smtplib.SMTP(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            if cfg.SMTP_USER:
                smtp.login(cfg.SMTP_USER, cfg.SMTP_PASSWORD)
            smtp.send_message(msg)
    except OSError:
        current_app.logger.exception("Could not send the reset e-mail")


@bp.post("/auth/forgot-password")
def forgot():
    email = body(Forgot)["email"].lower()
    user = db().one("SELECT id FROM users WHERE email = ? AND status = 'active'", (email,))
    recent = user and db().scalar("SELECT COUNT(*) FROM password_resets WHERE user_id = ? AND expires_at > ?",
                                  (user["id"], later(minutes=55)))
    if user and recent < 3:
        token = secrets.token_urlsafe(32)
        db().insert("password_resets", {"user_id": user["id"], "token_hash": token_hash(token), "expires_at": later(hours=1)})
        send_reset(email, f"{current_app.config['EC'].APP_URL}/#/reset-password?token={token}")
    return {"message": "If that account exists, a reset link has been sent."}


@bp.post("/auth/reset-password")
def reset():
    data = body(Reset)
    check_strength(data["password"])
    row = db().one("SELECT * FROM password_resets WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                   (token_hash(data["token"]), now()))
    if not row:
        raise invalid("This reset link is invalid or has expired", "token")
    db().update("users", {"password_hash": hash_password(data["password"])}, id=row["user_id"])
    db().execute("UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (now(), row["user_id"]))
    db().delete("sessions", user_id=row["user_id"])
    return {"message": "Password updated. You can now sign in."}
