# Allied Shipping Agency System — User Guide

## What the system does

The system keeps shipment operations and finance in one workspace. PostgreSQL stores the business records; the FastAPI service enforces login, organization access, validations, and audit history; the React app is the screen used by staff and owners.

## Main screens

- **Dashboard:** active jobs, reminders, missing documents, overdue invoices, outstanding balances, and profit attention items.
- **Jobs:** search by job number, booking reference, container, or client; create jobs and open a shipment’s timeline, containers, voyages, charges, documents, invoices, supplier bills, payments, reminders, and history.
- **Assistant:** find a shipment and prepare supported updates for review. It never writes a proposed shipment change until a user confirms it.
- **Reports (owner):** date-filtered margins and CSV export, client ranking, rate movement, delay summaries, and current balances.
- **Clients:** maintain client contacts.
- **Settings:** configure invoice details and manually entered exchange rates.

## Typical shipment workflow

1. Add a client, then create a job with its route and direction.
2. Add containers and voyages, then record shipment events as they happen.
3. Add buying and selling charges. Enter or confirm the exchange rate for foreign-currency amounts; profit remains marked incomplete when a rate is missing.
4. Add document records and upload PDF, JPEG, or PNG files (up to 20 MB). Files are stored in the local `storage/` folder and should be included in backups.
5. Create an invoice from confirmed selling charges, issue it, download its PDF, and record customer payments. Supplier bills and outgoing payments are tracked on the same job.
6. Use dashboard reminders and job history to see what needs attention and who changed a record.

## How the chatbot works

The assistant uses the backend-configured Gemini or Grok API, or a local Ollama model. The backend sends a system reference, recent conversation, and relevant selected job context to that provider. It can answer system questions without a selected job. The provider has no database connection or direct write access.

1. Ask a system question directly (for example, “What does New status mean?”), or tell it a job number, booking ID, container number, or client name and describe one clear update. English and Roman Urdu messages are accepted by the language model.
2. If the job or a required date, time, event, container, or amount is unclear, it should ask a follow-up question. Give an exact local date and time for historical events; the organization timezone is Asia/Karachi.
3. For a supported update, it displays a plain-language proposal. **Confirm & save** applies it through the normal database function and audit trail. **Reject** records the rejection and leaves shipment data unchanged. Provider failures are shown as a separate alert and do not change shipment data.

Confirm-and-save actions include adding an event, setting a voyage ETA, adding a container, setting a container number, adding a job reference, adding a charge or note, and recording a payment. Payments require a matching invoice or bill and an explicit exchange rate for foreign currency.

Example:

> For job ASA-2026-0001, the shipment arrived at port on 2026-11-14 at 14:30.

The assistant should identify the job, check the available event types, and show a proposal. Review the job and timestamp before confirming.

### Chatbot setup and 503 errors

The example configuration uses Grok. A configured key only means a value exists. It does not prove the key is valid or has access to the selected model.

1. Choose a provider in `.env`: Gemini (`LLM_PROVIDER=gemini` and `LLM_API_KEY`), Grok (`LLM_PROVIDER=grok`, `XAI_API_KEY`, and `XAI_MODEL`), or local Ollama (`LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL=http://host.docker.internal:11434/v1`, and `OLLAMA_MODEL=qwen3:1.7b`). For Ollama, install/start Ollama on the Docker host and run `ollama pull qwen3:1.7b`. Local chat needs Ollama running and its configured model downloaded; it is not an always-on hosted service. To enable Jina web search for current/external questions with any provider, also set `JINA_API_KEY`. Search receives only the current public query, never selected shipment context or chat history.
2. Do not paste the API key into chat, source files, screenshots, or GitHub. Keep it only in the ignored `.env` file.
3. Recreate the backend after changing `.env`:

   ```bash
   docker compose up -d --build backend
   ```

4. Retry the assistant. If it still fails, inspect the backend log for the provider error:

   ```bash
   docker compose logs --tail 60 backend
   ```

Model availability and access can vary by account. Check the [xAI documentation](https://docs.x.ai/) or [Gemini API model list](https://ai.google.dev/gemini-api/docs/models).

## Run locally on Windows

Prerequisites: Docker Desktop, Git for Windows/Git Bash, and Node.js 20 or newer. Start Docker Desktop first.

From Git Bash:

```bash
cd /d/5th-Semester/allied-shipping-agency-system/shipment-rate-intelligence
docker compose up -d db redis
bash scripts/migrate.sh
```

On first use only, create an owner account interactively:

```bash
winpty docker compose run --rm -it backend python scripts/create_first_users.py
```

If an owner already exists, do not run first-user setup again. Start the API and then the frontend:

```bash
docker compose up -d --build backend
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173` and sign in with the email and password created during owner setup. The API documentation is at `http://localhost:8001/docs`.

## Security and data notes

- Login uses an HTTP-only session cookie. The default session lifetime is 12 hours.
- Business records are scoped to an organization in both API transactions and PostgreSQL row-level security.
- Money uses decimal values; missing foreign-exchange rates are not guessed.
- Issued invoices are snapshots. Correct them by voiding and issuing a replacement.
- The assistant can suggest an update, but only a confirmed proposal changes business data.
- Back up both PostgreSQL and local `storage/` files. Local development settings are not a production deployment.
