# Kitchloop

Kitchloop helps a household keep track of food, use ingredients while they are fresh, plan meals around what is already on hand, and learn from recorded shopping and waste. Freshness windows are estimates to guide attention; they are not food-safety advice.

## Run locally

Requirements: Node.js 20+, pnpm (or npm), and Python 3.11+.

1. Install client dependencies with `pnpm install`.
2. Install API dependencies with `python -m pip install -r backend/requirements.txt`.
3. From `backend/`, start the API with `uvicorn app.main:app --reload --port 8000`.
4. From the project root, start the client with `pnpm dev` and open the address Vite prints.

Calendar dates ("today", purchase dates, reminders) follow India time by default. Set `UTC_OFFSET_MINUTES` to change that, for example `0` for UTC.

The API defaults to SQLite in its current working directory. It can also use PostgreSQL through `DATABASE_URL`. The sign-in screen supports household registration and a clearly marked sample kitchen for local evaluation. The sample login is `demo@kitchloop.local` / `LoopDemo!2026`; keep demo mode off on any internet-facing deployment.

## Docker Compose

Copy `.env.example` to `.env`, replace both placeholder secrets with unique random values, then run `docker compose up --build`. The app opens at `http://localhost:8080`. Compose runs PostgreSQL, applies Alembic migrations before starting the API, and persists the database and receipt uploads in named volumes. Demo seeding is disabled by default. `/api/docs` provides the API reference.

For an internet-facing service, configure HTTPS at the hosting edge, a managed PostgreSQL service with backups, persistent receipt storage, a unique `TOKEN_SECRET` of at least 32 characters, and the correct browser origins. Keep `APP_ENV=production` and `DEMO_MODE=false`. The included Compose stack is a single-host deployment starting point; it does not provide managed backups, monitoring, or high availability.

## On your own laptop and phone

On Windows, run `.\start.ps1` in PowerShell 7. The first run sets everything up; after that it starts in a few seconds and prints two addresses, one for the laptop and one for a phone on the same Wi-Fi or hotspot. Create an account, then sign in with it on both. Your data is in the `.local` folder. The connection is not encrypted, so use it on a network you trust.

## Public hosting on Render

`render.yaml` defines a single same-origin web service, managed PostgreSQL in Singapore, and persistent storage for receipt uploads. `Dockerfile.render` builds the React client and FastAPI API into one service, serves the client from FastAPI, runs Alembic migrations at startup, and binds to Render's assigned `PORT`. Production mode is enabled, demo seeding is disabled, and Render generates the session-signing secret.

To publish, create a private Git repository for this project, push the reviewed source, connect it in Render, and create a Blueprint instance from `render.yaml`. Review the service and database charges Render displays before creating resources. The Blueprint specifies a paid web instance, paid managed database, and 1 GB receipt disk. Render provides an `onrender.com` address and managed TLS; a custom domain is optional. Its free web services sleep when idle and lose local file changes on restart or redeploy, and free PostgreSQL expires after 30 days, so free plans are only suitable for a temporary demo, not household records you need to keep.

## Free CV demo on Vercel

The root `index.py`, `pyproject.toml`, and `requirements.txt` configure Vercel's Python runtime to serve the FastAPI API and the built Vite client from one same-origin project. Import the private `ParvB-ui/Kitchloop` repository into Vercel, use the Hobby plan, and set these Production environment variables before deploying:

- `APP_ENV=production`
- `DEMO_MODE=false` (also defaults to off in production)
- `APP_URL` set to the address people open, plus `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM` from an email provider, if you want password reset emails
- `DATABASE_URL` set to a persistent PostgreSQL connection string (a free Neon database is suitable for a small CV demo)
- `TOKEN_SECRET` set to a unique random value of at least 32 characters

Vercel builds the frontend with `pnpm run build`. The app fails clearly if production starts without PostgreSQL configured. Receipt images are processed only in temporary memory/disk for optional local OCR, then discarded; reviewed text and purchase records remain in PostgreSQL. Receipt photos are read in the visitor's browser, so scanning also works here; the server's own Tesseract is only an optional fallback.

The Vercel Function is pinned to Singapore (`sin1`) to stay near the Neon database region. Static client files are served through Vercel's CDN.

This is a personal, non-commercial CV/demo deployment. Vercel's free Hobby plan is restricted to personal, non-commercial use and has usage limits; if this becomes a commercial service, move to a suitable plan and review storage, privacy, account recovery, email delivery, backups, and abuse controls first.

The responsive website works in desktop, phone, and tablet browsers from the same address; separate Android/iOS builds are not required. Bookmarking works now. App-store distribution and installable PWA packaging are separate follow-up work.

## Product features

- Household accounts and signed sessions, shared household inventory, member roles, and expiring invitation tokens. Sign-in pauses for up to 15 minutes after 10 failed attempts on one account.
- Food inventory with search, editing, quantity updates, partial consumption and waste records, storage locations, freshness estimates, and item categories including vegetarian, non-vegetarian, and egg labels with subcategories such as dairy and spices.
- Explainable consume-first and waste-risk guidance based on household records.
- Dietary and time filters for recipes matched to available ingredients, with missing ingredients sent to the shopping list.
- A shared shopping list with duplicate-buy checks, avoided-purchase and purchase records, plus a receipt upload and review flow. OCR is best-effort and optional; extracted details must be reviewed before they are added.
- Saved in-app reminders, household waste insights, and recorded-purchase/consumption/waste analytics with date ranges and clear estimated-versus-recorded labels.
- Responsive web interface, dark appearance, Docker images, PostgreSQL, and versioned schema migrations.

## Before a public launch

The core product flows are implemented and covered by automated checks, but this repository alone does not complete the business and operational work for a public service. Invitation delivery is manual (the owner shares a token); email addresses are not verified. Password reset works once the email settings in `.env.example` are filled in; until then the page says it is not set up. New accounts are limited to 10 an hour from one connection, and reset emails to 3 an hour for one address. Add deployment-specific secret management, backups and restore checks, monitoring, abuse controls, and a privacy/retention policy before opening registration to the public. Receipts are read in the browser with Tesseract.js, which downloads its English data on first use. Every line is a draft to check, and a receipt can also be entered by hand. The recommendation and freshness logic is transparent rules-based guidance, not a trained model, and no savings are claimed beyond recorded data.

## Checks

- Client production build: `pnpm build`
- Client UI tests: `pnpm test`
- API tests from `backend/`: `python -m pytest -q`
- API tests on PostgreSQL: set `TEST_DATABASE_URL` to a disposable database first. Its tables are dropped before every test.
- API schema migrations: `alembic upgrade head`
- GitHub runs all of these, plus both Docker setups, on every pull request (`.github/workflows/checks.yml`).

## Project structure

- `src/`: React, TypeScript, Vite client, and responsive design system.
- `backend/app/main.py`: FastAPI routes, SQLAlchemy models, authentication, seed data, freshness and recommendation logic.
- `backend/tests/`: backend unit and API integration tests.
- `backend/migrations/`: Alembic schema revisions.
- `Dockerfile`, `backend/Dockerfile`, `docker-compose.yml`, `nginx.conf`: container and reverse-proxy setup.
