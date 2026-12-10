import os
import secrets
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def load_dotenv():
    for path in (BASE.parent / ".env", BASE / ".env"):
        if path.is_file():
            for line in path.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class Config:
    """All settings come from environment variables; no secret is stored in code."""

    def __init__(self, overrides):
        load_dotenv()
        get = lambda k, d="": overrides.get(k, os.environ.get(k, d))
        self.ENV = get("APP_ENV", "development")
        self.DATABASE_URL = get("DATABASE_URL", f"sqlite:///{BASE / 'educloud.db'}")
        self.AUTH_SECRET = get("AUTH_SECRET")
        if not self.AUTH_SECRET:
            if self.ENV == "production":
                raise RuntimeError("AUTH_SECRET must be set in production")
            self.AUTH_SECRET = self._dev_secret()
        if self.ENV == "production" and len(self.AUTH_SECRET) < 32:
            raise RuntimeError("AUTH_SECRET must be at least 32 characters")
        self.API_URL = get("API_URL", "").rstrip("/")
        self.APP_URL = get("APP_URL", "http://localhost:5000").rstrip("/")
        self.CORS_ORIGINS = [o.strip() for o in get("CORS_ORIGINS", "").split(",") if o.strip()]
        self.COOKIE_SECURE = str(get("COOKIE_SECURE", "true" if self.ENV == "production" else "false")).lower() == "true"
        self.COOKIE_SAMESITE = get("COOKIE_SAMESITE", "Lax")
        self.TRUST_PROXY = str(get("TRUST_PROXY", "false")).lower() == "true"
        self.SMTP_HOST = get("SMTP_HOST")
        self.SMTP_PORT = int(get("SMTP_PORT", "587"))
        self.SMTP_USER = get("SMTP_USER")
        self.SMTP_PASSWORD = get("SMTP_PASSWORD")
        self.MAIL_FROM = get("MAIL_FROM", "no-reply@educloud.local")
        self.TODAY = get("APP_TODAY")  # optional fixed "today" (YYYY-MM-DD) for reproducible demos/tests
        self.FRONTEND_DIST = get("FRONTEND_DIST", str(BASE.parent / "frontend" / "dist"))

    @staticmethod
    def _dev_secret():
        """Development only: generate once and keep in a git-ignored file."""
        f = BASE / ".dev_secret"
        if not f.exists():
            f.write_text(secrets.token_hex(32))
        return f.read_text().strip()
