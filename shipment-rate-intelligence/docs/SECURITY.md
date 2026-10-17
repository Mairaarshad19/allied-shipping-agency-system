# Security baseline

| Area | Decision |
|---|---|
| Passwords | argon2id, per-user salt, minimum length 12, never logged |
| Sessions | access JWT 15 min; refresh token 14 days, stored hashed, rotated on use; reuse of a rotated token revokes that session family |
| Brute force | 5 failed logins locks the account 15 min; login also rate-limited per IP and per email |
| Authorization | role checked in one dependency per route (`staff`, `owner`); tests assert each route against each role |
| Tenant isolation | Postgres RLS on every tenant table + composite foreign keys; app connects as a non-owner role; `org_id` comes from the token, never from the request body |
| Input | Pydantic strict models on every endpoint; length limits; enums for fixed values; parameterised SQL only |
| Secrets | `.env` locally, platform secret store when deployed; `.env.example` has no real values; CI scans for secrets |
| Transport | HTTPS, HSTS, CORS allow-list of the frontend origin only |
| Abuse | Redis rate limits: login 5/min, general 120/min per user, chat 30/min per user |
| Audit | `audit_log` records who changed what, before and after, with request id; append-only |
| Data in public repos | placeholders only; real rates, names and contacts stay in a private database and `.env` |
| LLM | minimal data sent, no rates or contacts; provider key server-side only |
| Files | invoice PDFs in private storage, served only through an authenticated endpoint |
| Dependencies | pinned versions, `pip-audit` and `npm audit` in CI |
| Backups | daily database backup with a tested restore, before the first real client |
