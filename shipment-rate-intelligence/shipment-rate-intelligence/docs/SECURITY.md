# Security baseline

| Area | Decision |
|---|---|
| Passwords | argon2id, per-user salt, minimum length 12 for first-user setup, never logged; unknown-email login verifies a dummy argon2id hash |
| Sessions | Signed expiring session cookie; HttpOnly, SameSite=Lax, Secure configurable; secret is environment-provided and at least 32 bytes |
| Local session revocation | Logout revocations are held in memory until token expiry and are lost on backend restart; use shared persistent storage before multi-worker deployment |
| Login abuse | In-memory limit of 5 failures per normalized email and 20 per client IP per 15-minute window; counters are process-local |
| Brute force | Login rate limiting and account lockout are planned; not yet implemented |
| Authorization | All routes except `/health` and `/auth/login` require a valid session cookie; role checks are added per protected operation |
| Tenant isolation | Postgres RLS on every tenant table + composite foreign keys; app connects as a non-owner role; `org_id` comes from the token, never from the request body |
| Input | Pydantic strict models on every endpoint; length limits; enums for fixed values; parameterised SQL only |
| Secrets | `.env` locally, platform secret store when deployed; `.env.example` has no real values; CI scans for secrets |
| Transport | HTTPS, HSTS, CORS allow-list of the frontend origin only |
| Abuse | Redis rate limits: login 5/min, general 120/min per user, chat 30/min per user |
| Audit | `audit_log` records who changed what, before and after, with request id; append-only |
| Data in public repos | placeholders only; real rates, names and contacts stay in a private database and `.env` |
| LLM | Chat messages and limited job context are sent to the configured Gemini API; rates and client contacts are excluded, and the API key stays server-side |
| Files | invoice PDFs in private storage, served only through an authenticated endpoint |
| Dependencies | pinned versions, `pip-audit` and `npm audit` in CI |
| Backups | daily database backup with a tested restore, before the first real client |
