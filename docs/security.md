# Security
- **Authentication**: salted password hashing; sessions are random tokens stored hashed (`sessions.token_hash`) in an HttpOnly, SameSite cookie (`Secure` in production). Password policy: 10+ chars mixing letters with digits/symbols. Login lockout: 5 failed attempts per email+IP per 15 minutes. Password reset uses single-use, expiring, hashed tokens; the response never reveals whether an account exists. Resetting a password revokes existing sessions.
- **CSRF**: every `/api/*` write requires header `X-Requested-With: educloud` (not sendable cross-site without CORS approval) plus SameSite cookies.
- **Authorization**: role -> permission matrix (`permissions.py`) enforced by `@require("perm")`; row-level scope (`scope.py`): teachers see their classes, parents their children, students themselves. The UI hides what a role cannot use, but the API is the authority.
- **Multi-tenancy**: tenant comes from the user; only the super administrator may choose it (`X-School-Id`). Composite foreign keys prevent cross-tenant references; tests assert isolation.
- **Input**: pydantic schemas with `extra="forbid"`; parameterised SQL only (identifiers come from code); CSV export neutralises formula injection; request size limit 2 MB.
- **Headers**: CSP (`default-src 'self'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Cache-Control: no-store` on API responses.
- **Secrets**: only from environment; production refuses to start without a 32+ char `AUTH_SECRET`.
- **Audit**: sign-ins, writes, exports and BI views are logged (user, role, action, entity, IP).
- **Privacy**: risk scores are decision aids with explanations, not automated decisions; students/parents see only their own data.
