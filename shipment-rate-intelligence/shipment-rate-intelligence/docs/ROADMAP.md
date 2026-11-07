# Roadmap

One phase at a time. A phase is done only when its gate passes. Probes refer to Section 14 of the brief.

| # | Phase | Delivers | Gate |
|---|---|---|---|
| 1 | Design and foundation | schema, API contract, chatbot design, security baseline, repo skeleton | schema applies cleanly and passes `schema_checks.sql` |
| 2 | Platform core | backend skeleton, config, logging, DB session with tenant context, auth (login, refresh, roles), error format, health, rate limiting, test harness | login works; request without token is rejected; tenant A cannot read tenant B through the API |
| 3 | Parties, jobs, rates, FX | CRUD, job numbers, optimistic locking, idempotency, rate history, FX quote and lock with fallback, audit, outbox | create a job with USD buying and PKR selling rates, read back with locked rate and history (probes 1 part, 5) |
| 4 | Milestones and chatbot | catalogue, missing-fields query, auto-complete, chat service, LLM provider interface, guided fallback | tell the bot a container reached port, milestone saved on the right job, bot stops asking (probe 2) |
| 5 | Invoice engine | snapshot, numbering, PDF, storage, void | one completed job produces a correct PDF with no manual entry (probe 1) |
| 6 | Analytics and lookup | analytics schema, ETL from outbox, dashboard endpoints, job lookup with cache | lookup in seconds; dashboard correct on a known data set (probes 3, 4) |
| 7 | Frontend | responsive React app: login, jobs, job detail, chat widget, lookup first, dashboard, invoice view | owner and staff each see the right screens on phone and laptop |
| 8 | Hardening and delivery | validation sweep, load test, role audit, deploy, seed demo data, README and EVIDENCE, pitch notes | every probe 1 to 6 demonstrated with evidence |

Stretch (only after phase 8): mobile app, live dashboard updates, WhatsApp channel, margin anomaly alerts.
