"""Authentication: password hashing, server-side sessions, CSRF defence."""
import hashlib
import hmac
import secrets
from functools import wraps

from flask import current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from .db import db
from .errors import ApiError, forbidden, not_found
from .permissions import can
from .util import later, now

COOKIE = "educloud_session"
MAX_ATTEMPTS, WINDOW_MINUTES = 5, 15
_DUMMY_HASH = generate_password_hash("timing-equaliser")


def hash_password(pw):
    return generate_password_hash(pw)


def verify_password(hashed, pw):
    return check_password_hash(hashed or _DUMMY_HASH, pw) and bool(hashed)


def token_hash(token):
    return hmac.new(current_app.config["EC"].AUTH_SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def client_ip():
    if current_app.config["EC"].TRUST_PROXY:
        fwd = request.headers.get("X-Forwarded-For", "")
        if fwd:
            return fwd.split(",")[-1].strip()
    return request.remote_addr


def start_session(user_id, remember):
    token = secrets.token_urlsafe(32)
    max_age = 30 * 86400 if remember else 8 * 3600
    db().execute("DELETE FROM sessions WHERE expires_at < ?", (now(),))
    db().insert("sessions", {"user_id": user_id, "token_hash": token_hash(token),
                             "expires_at": later(seconds=max_age), "created_at": now(), "ip": client_ip()})
    return token, (max_age if remember else None)


def set_cookie(resp, token, max_age):
    cfg = current_app.config["EC"]
    resp.set_cookie(COOKIE, token, max_age=max_age, httponly=True, secure=cfg.COOKIE_SECURE,
                    samesite=cfg.COOKIE_SAMESITE, path="/")


def csrf_protect():
    """Mutating requests need a custom header (impossible cross-site without CORS) and a trusted Origin."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if request.headers.get("X-Requested-With") != "educloud":
        raise forbidden("Missing request verification header")
    origin = request.headers.get("Origin")
    if origin:
        cfg = current_app.config["EC"]
        host = origin.split("://", 1)[-1]
        if host != request.host and origin not in cfg.CORS_ORIGINS and origin != cfg.APP_URL:
            raise forbidden("Request origin is not allowed")
    return None


def current_user():
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db().one(
        """SELECT u.id, u.school_id, u.role, u.email, u.full_name, u.phone, s.id AS session_id
           FROM sessions s JOIN users u ON u.id = s.user_id LEFT JOIN schools sc ON sc.id = u.school_id
           WHERE s.token_hash = ? AND s.expires_at > ? AND u.status = 'active'
             AND (u.school_id IS NULL OR sc.status = 'active')""", (token_hash(token), now()))


def resolve_school(user):
    """The tenant of a request. Only the super administrator may choose it."""
    requested = request.headers.get("X-School-Id") or request.args.get("school_id")
    if requested is not None and requested != "":
        try:
            requested = int(requested)
        except ValueError:
            raise ApiError(422, "Invalid school id")
    else:
        requested = None
    if user["role"] != "super_admin":
        if requested is not None and requested != user["school_id"]:
            raise forbidden("You cannot access another school's data")
        return user["school_id"]
    if requested is not None and not db().one("SELECT id FROM schools WHERE id = ?", (requested,)):
        raise not_found("School")
    return requested


def require(permission=None, school=True):
    """Route guard: authenticated, permitted, and bound to exactly one tenant."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                raise ApiError(401, "Please sign in to continue")
            g.user = user
            if permission and not can(user["role"], permission):
                raise forbidden()
            if school:
                g.school_id = resolve_school(user)
                if g.school_id is None:
                    raise ApiError(400, "Select a school first")
            return fn(*args, **kwargs)
        wrapper.required_permission = permission
        return wrapper
    return deco
