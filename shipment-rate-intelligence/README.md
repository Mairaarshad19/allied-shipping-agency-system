# Shipment Lifecycle and Rate Intelligence System

See [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) for the system workflow, chatbot behavior and setup, and Windows run steps.

FastAPI + PostgreSQL 16 shipment operations and finance API. The API is available on `127.0.0.1:8001`; Docker exposes the database and Redis only on localhost.

## Start from Git Bash

Run these commands from the project folder:

```bash
# Create local configuration from the example, then set a fresh SESSION_SECRET
# (at least 32 random bytes) in .env. Never commit .env.
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"

# Start PostgreSQL and Redis.
docker compose up -d db redis

# Apply migrations. Existing shipment databases are schema-checked and baselined.
bash scripts/migrate.sh

# Create the first organization and owner. Docker gets the migrator connection
# from DATABASE_MIGRATION_URL; the script prompts for the password without echo.
docker compose run --rm -it backend python scripts/create_first_users.py
# In Git Bash on Windows, use `winpty` before `docker` only if the password
# prompt says it is not attached to a TTY:
# winpty docker compose run --rm -it backend python scripts/create_first_users.py

# Reset a local user's password. The script prompts for the user's email and
# the new password twice; passwords are not echoed.
docker compose run --rm -it backend python scripts/reset_password.py
# In Git Bash on Windows, use `winpty` before `docker` only if the password
# prompt says it is not attached to a TTY:
# winpty docker compose run --rm -it backend python scripts/reset_password.py

# Start the API on the host binding 127.0.0.1:8001.
docker compose up -d --build backend

# Open interactive API documentation (development only; business routes still require login).
explorer.exe http://localhost:8001/docs
```

`SESSION_SECRET` in `.env.example` is a placeholder and is rejected at startup. `COOKIE_SECURE=false` is for localhost only; use `true` behind HTTPS. Set `CORS_ORIGINS` to the frontend origin, not the API URL.

## Grok and Gemini assistant

For Grok, set `LLM_PROVIDER=grok`, `XAI_API_KEY` to your xAI API key, and `XAI_MODEL` to a model available to your account in the local `.env`. Restart the backend with `docker compose up -d --build backend`. Keys remain on the server. The example leaves keys empty. Chat sends the message and relevant shipment context to the selected provider. Review your provider's data terms before using real shipment data.

The assistant can propose events, ETA changes, containers, references, charges, payments and notes. Review each proposal before confirming. Payment proposals require a matching invoice or bill, currency, method and an explicit exchange rate for foreign currency. An unconfigured provider reports an error and leaves the shipment unchanged.

The authenticated workspace includes an Assistant page. Set `LLM_PROVIDER=gemini` and add a Google AI Studio API key to `LLM_API_KEY` in `.env`; `LLM_MODEL` defaults to `gemini-2.5-flash`. Chat is optional; it asks for confirmation before saving a supported proposal. Restart the backend after changing these values:

```bash
docker compose up -d --build backend
```

The key is only used by the backend. Chat messages and limited job context are sent to Google Gemini; do not include sensitive information unless your organization's Gemini usage terms allow it. The assistant can only propose supported changes, and a user must explicitly confirm a proposal before it is saved. Without an API key the assistant reports that it is not configured; frontend and backend features unrelated to chat continue to work.

## Production deployment

Copy `.env.production.example` to `.env.production` and protect the file. Set `POSTGRES_PASSWORD`, `APP_DB_PASSWORD`, `DATABASE_URL` using the restricted `app_user` and the `db` host, a random `SESSION_SECRET` of at least 32 bytes, `CORS_ORIGINS` to the HTTPS public origin, and the selected provider key and model. URL encode special characters in database passwords. Never commit this configuration. The database URL uses `postgresql://app_user:PASSWORD@db:5432/shipment`.

From Git Bash run the following commands. The initialization script creates the restricted database login on a fresh volume.

```bash
docker compose --env-file .env.production -f docker-compose.production.yml up -d db
bash scripts/migrate-production.sh
docker compose --env-file .env.production -f docker-compose.production.yml up -d --build
```

To provision the first owner, provide `DATABASE_MIGRATION_URL` in the shell from your secret manager as a migrator connection to `db:5432`, then run the following command. Remove the variable from the shell afterward.

```bash
docker compose --env-file .env.production -f docker-compose.production.yml run --rm -it -e DATABASE_MIGRATION_URL backend python backend/scripts/create_first_users.py
```

The web service listens on localhost port 8080. Put an HTTPS reverse proxy in front of it. Secure cookies require HTTPS. Configure database and document volume backups, monitoring and restore checks before accepting real data. Existing volumes require separate credential provisioning and rotation.

Keyboard users can skip to content and use Alt+1 for Dashboard, Alt+2 for Jobs and Alt+3 for Assistant. In the assistant, Enter sends a message and Shift+Enter adds a line.

## Backup and restore checks

From PowerShell in the project folder, run `./scripts/backup-local.ps1`. It saves a PostgreSQL custom-format dump and a document archive under `backups/`. Run `./scripts/restore-check.ps1 -Backup <path-to-dump>` to restore the dump into a temporary database and check its schema and job counts. The temporary database is removed after the check. Store encrypted copies outside the machine and verify document recovery separately.

The local scripts target the development Compose stack. For production, schedule equivalent backups of the database and document volume, monitor failures, and rehearse recovery on an isolated host.

## Frontend

Node.js 20 or newer is required. With the API running as above, start the React development server from Git Bash:

```bash
cd frontend
npm ci
npm run dev
```

Vite serves the app at `http://127.0.0.1:5173`. Browser requests use the same-origin `/api` prefix, which Vite proxies to `http://127.0.0.1:8001` so the session cookie is sent automatically. The dependency versions are pinned in `frontend/package-lock.json`.

Run the frontend checks from the same Git Bash directory:

```bash
npm run build
npm test
```

The owner workspace includes client management, organization defaults, and manual exchange-rate entry; staff can review settings but cannot add rates.

Owners also have a Reports page with date-filtered job margins, client ranking, rate movement, arrival-delay summaries, current receivables/payables, and CSV export. Profit totals exclude jobs with missing exchange rates; those jobs remain visibly incomplete. Report date filters use job creation dates.

## First login

There are no hard-coded demo credentials. Create your first owner account with the interactive setup command above; enter your own organization name, owner name, email, and a unique password of at least 12 characters. Use that email and password on the login screen. Add the second full-access owner to the same workspace with `docker compose run --rm -it backend python scripts/create_workspace_owner.py`; provide the workspace slug created in the first setup. To reset an existing account, use the password reset command above.

## Windows quick start

Install Docker Desktop, Git for Windows (Git Bash), Node.js 20+, and Python is not needed on the host. In Git Bash, `cd` to `shipment-rate-intelligence`, copy `.env.example` to `.env`, set `SESSION_SECRET` to the output of `python -c "import secrets; print(secrets.token_urlsafe(48))"`, and then follow the setup commands near the top of this README. If `.env` already exists, keep its database passwords in sync with `docker-compose.yml`. Keep terminal 1 running with `docker compose up -d --build backend`; in terminal 2 start Vite from `frontend` with `npm run dev`. Open `http://127.0.0.1:5173`.

Uploaded documents are stored under the ignored local `storage/` directory, limited to PDF/JPEG/PNG files up to 20 MB, and can be downloaded only by a logged-in member of the same organization. Include `storage/` in your backup plan along with PostgreSQL backups.

## Tests

Both backend runners create an isolated scratch database, apply all migrations, run pytest, and drop the database afterward. The DB runner checks fresh migrations, legacy upgrade, SQL assertions, and concurrent job numbering.

```bash
bash scripts/test-backend.sh
powershell -NoProfile -ExecutionPolicy Bypass -File ./scripts/test-backend.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ./scripts/test-db.ps1
```

## Database backup

Create a local SQL dump when the database is running:

```bash
docker compose exec -T db pg_dump -U migrator shipment > "backup-$(date +%F).sql"
```

Restore with `docker compose exec -T db psql -U migrator -d shipment < backup-DATE.sql`. Backup files match `backup-*.sql` in `.gitignore`; never commit database dumps.

## Security and data handling

Every business API call requires an authenticated session and runs tenant-scoped transactions using `app_user` and PostgreSQL RLS. Money is represented as decimal strings in JSON. Real rates, client names, and contacts do not belong in source control; `.env` and SQL backups are ignored.
