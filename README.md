# Krikbuzz Live

A mobile-first, persistent cricket match centre with live ball-by-ball updates, fan predictions, leaderboard, chat, and scorebook-grounded match Q&A. The `demo` match is driven by the backend simulator.

## Feature status

| Feature | Status | Evidence / limitation |
| --- | --- | --- |
| REST API, health checks, WebSocket replay/reconnect | Implemented locally | Backend tests include replay ordering; live public URL still must be deployed and checked. |
| Signup/login, Argon2, JWT, fan/admin authorization | Implemented locally | Fan signup is open; admin is only created from server-side environment secrets. |
| Relational persistence and Alembic migrations | Implemented locally | SQLite locally; use hosted Postgres for durable deployment. |
| Simulated match, scorecard, deliveries, innings transitions | Implemented locally | Simulator runs inside one API process; keep one backend instance. |
| Predictions, scoring, leaderboard | Implemented locally | Duplicate prevention and scoring covered by tests. |
| Persisted chat, rate limit, moderation | Partial | Rate limit is process-local; Gemini moderation is optional; local fallback is intentionally limited. |
| Ask the Match | Partial | Deterministic stored-data intents; Gemini can only reword verified answers. |
| PWA/offline shell and cached scorecard | Partial | Basic service worker; browser offline behavior and install icons not verified. |
| Public link / incognito access | Not deployed yet | Free hosting can provide a shareable URL after accounts are connected and configured; no URL exists until then. |
| 31-day continuous uptime | Not guaranteed on free tiers | Free services can sleep, pause, impose quotas, or change terms; health monitoring detects failures but cannot guarantee uptime. |
| Redis multi-instance fanout, push notifications, voice Ask | Not implemented | Documented future work; do not claim these capabilities. |

## Stack

- Frontend: React 19 + Vite.
- Backend: Python 3.12+, FastAPI, Pydantic, SQLAlchemy.
- Storage: SQLite for local development; PostgreSQL/Supabase for hosted environments.
- Migrations: Alembic.
- Auth: Argon2 + JWT.
- AI: Gemini REST API (server-side only), with deterministic/commentary and explicit safe fallback paths.

## Local setup

Prerequisites: Node.js 22+, Python 3.12+.

1. Install frontend dependencies with `npm install`.
2. Create and activate a Python virtual environment, then install `backend/requirements.txt`.
3. Copy `.env.example` to `.env`; set a random `JWT_SECRET` (at least 32 characters recommended), keep `APP_ENV=development`, and optionally configure Gemini.
4. Start both frontend and API using `npm run dev` from a shell where the Python environment is active.
5. Open `http://localhost:5173`. FastAPI is available at `http://localhost:8000`; OpenAPI docs at `/docs`.

For Windows PowerShell, create `.venv` with `py -3.12 -m venv .venv`, activate it with `.venv\Scripts\Activate.ps1`, then run `python -m pip install -r backend/requirements.txt` and `npm run dev`. The npm Python wrapper automatically uses the repository `.venv` when present.

By default, local development uses `sqlite:///./krikbuzz.db`. The API creates/migrates the local DB and seeds `demo` on startup. The simulator begins automatically and commits a delivery roughly every 2.2 seconds. Avoid starting multiple backend processes against the same `demo` match.

## Environment variables

| Variable | Required | Description |
| --- | --- | --- |
| `APP_ENV` | No | `development`, `test`, or `production`. |
| `DATABASE_URL` | No locally; yes hosted | SQLite URL locally; Supabase Postgres URL hosted. |
| `JWT_SECRET` | Yes for auth | Random signing key; at least 32 characters in production. |
| `ACCESS_TOKEN_MINUTES` | No | JWT lifetime (default 60). |
| `CORS_ORIGINS` | No | Comma-separated allowed frontend origins. |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Optional | Server-only bootstrap for first admin account. Never expose in frontend. |
| `DEMO_FAN_EMAIL` / `DEMO_FAN_PASSWORD` | Optional | Server-only bootstrap for a reviewer fan account. Use a unique password and share it only with evaluators through a private channel. |
| `GEMINI_API_KEY` | Optional | Backend-only Gemini key for commentary and moderation. |
| `VITE_API_BASE_URL` | Optional | Frontend API prefix for separate frontend/backend domains (typically `https://api.example.com/api`). |
| `VITE_WS_URL` | Optional | Frontend WebSocket origin (e.g. `wss://api.example.com`). |

## Commands

- `npm run dev` — local Vite + FastAPI development servers.
- `npm run build` — production frontend build.
- `npm test` — existing Node health check.
- `npm run test:backend` — Pytest backend tests.
- `npm run db:migrate` — apply Alembic migrations from repo root (with Python environment active).
- `uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000` — direct API launch from root.

## Tests

Run `npm run test:backend` for auth, health, role enforcement, score calculations, prediction locking/uniqueness, moderation, rate limiting, grounded answers, replay ordering, and fake-socket fanout. Run `npm test` for the Node health check; `npm run build` checks the production frontend bundle. These do not prove external uptime, real-network client latency, or multi-instance correctness.

## Reviewer login / test accounts

There are **no hard-coded or shared public credentials**. Any reviewer can create a regular fan account through **Sign in → Create account** on the deployed app. If an evaluator specifically needs a pre-created account, set `DEMO_FAN_EMAIL` and `DEMO_FAN_PASSWORD` as backend hosting secrets before first startup; the bootstrap creates a fan role only and does not reset an existing account's password. For administrator-only demonstrations, set `ADMIN_EMAIL` and `ADMIN_PASSWORD` as backend secrets. Never paste passwords into this README, GitHub, screenshots, or frontend variables. Test fixtures in `backend/tests` are temporary and are not usable on a hosted site.

## AI usage log

| Capability | Provider / model | Input and output | Guardrails and fallback |
| --- | --- | --- | --- |
| Ball commentary | Google Gemini REST, `gemini-2.0-flash` (`generateContent`) when `GEMINI_API_KEY` is configured | Verified delivery fields are prompted; one short commentary line is returned. | Broadcast happens before generation; provider errors or missing key use a deterministic local template. Generated commentary is not treated as authoritative score data. |
| Chat moderation | Same Gemini REST model when configured | User-submitted chat text is classified as `BLOCK` or `ALLOW`; no model result is shown to users. | Unknown/malformed provider output blocks; outage/missing key falls back to a small explicit-term filter, which is not comprehensive semantic moderation. Do not send secrets. |
| Ask the Match wording | Same Gemini REST model when configured | Question plus database-derived verified answer; model may rephrase only. | Token and numeric checks reject unsupported additions; deterministic database answer remains the fallback. No model computes scores. |

No AI call is required to run the core app. Calls are made from the backend only; API keys are never included in the frontend build. The current implementation uses prompt/response REST calls, **not Gemini function-calling tools**. The named backend integrations are `generate_commentary()`, `is_abusive()`, and `generate_grounded_explanation()`.

## Zero-cost deployment path (best effort, not a 31-day SLA)

This is the no-payment option, not an uptime promise. Free-tier limits and eligibility can change; confirm current terms before relying on them. Render free web services sleep when idle, so the first visit may take time to wake and the simulator pauses while asleep. A scheduled ping is for visibility and **must not be treated as a way to bypass provider sleep/quotas**. Supabase Free and Vercel Hobby also have plan-specific quotas/pausing policies. If the requirement truly means continuously available with no cold starts for all 31 days, a paid always-on backend is generally necessary; that conflicts with the zero-rupee constraint.

1. Push the repository to a GitHub account you control. Do not push `.env`, `krikbuzz.db`, `.venv`, or credentials.
2. Create a Supabase project on its free plan. Copy its PostgreSQL connection URI from the dashboard. Set it in Render as `DATABASE_URL`; the app converts standard PostgreSQL URLs to its installed psycopg driver. Do not use SQLite on ephemeral hosting.
3. In Render, create a Web Service from the GitHub repo. `render.yaml` uses the free plan, `rootDir: backend`, installs `requirements.txt`, runs Alembic then Uvicorn, and probes `/api/health`. Keep one instance/worker. Set secrets: `DATABASE_URL`, a unique random `JWT_SECRET` (32+ characters), and `CORS_ORIGINS` after you know the Vercel origin. Optionally set reviewer fan/admin credentials and Gemini credentials.
4. In Vercel, import the repo with the repository root as the project root. Keep the root `package.json` install/build configuration and `client/dist` output from `vercel.json`. Set `VITE_API_BASE_URL=https://<render-service>.onrender.com/api` and `VITE_WS_URL=wss://<render-service>.onrender.com` as **build-time** variables. Redeploy after setting these values.
5. Add the exact Vercel origin (scheme + hostname only, no path) to Render's `CORS_ORIGINS`, then redeploy the backend.
6. Wait for services to become healthy. Open the Vercel URL in an incognito/private window; verify page load, score API, new account signup/login, prediction/chat/Ask, and live WebSocket updates. Cold starts are expected on free Render.
7. In GitHub repository **Settings → Secrets and variables → Actions → Variables**, add `API_HEALTH_URL` with the full Render `/api/health` URL. The scheduled workflow checks it every 30 minutes and records failures; it does not ensure the site is awake continuously. Inspect Actions, Render logs, Supabase status, and provider expiry/quota notices regularly for 31 days.

### GitHub Pages frontend (for a GitHub-hosted public URL)

GitHub Pages serves only static frontend files; it cannot run this FastAPI backend. First deploy the backend and database using the steps above. In GitHub, open **Settings → Secrets and variables → Actions → Variables** and add `VITE_API_BASE_URL` as `https://<render-service>.onrender.com/api` and `VITE_WS_URL` as `wss://<render-service>.onrender.com`. In **Settings → Pages**, choose **GitHub Actions** as the build/deployment source. The workflow at `.github/workflows/pages.yml` then builds the correct `/Krikbuzz-live/` asset base and deploys on a push to `master`; its URL appears in the Pages settings and deployment summary. Add that exact Pages origin to backend `CORS_ORIGINS`, then push/redeploy the backend if needed. If those backend variables are missing, the workflow deliberately stops with a clear message instead of publishing a broken app. For private repositories, check GitHub Pages plan eligibility.

No live URL can be produced from this workspace yet because the backend hosting URL and database credentials must come from your provider accounts. See [ARCHITECTURE.md](ARCHITECTURE.md) for internals and trade-offs.

## 20-minute walkthrough guide

1. Start with `backend/app/main.py`: lifespan migrations, demo seeding, and simulator lifecycle.
2. Explain `backend/app/services/simulator.py`: commit score and delivery first; broadcast next; commentary asynchronously after fanout.
3. Explain `backend/app/services/realtime.py`: per-match lock covers replay snapshot, sends, and live registration, preventing replay/live gaps.
4. Show `backend/app/services/predictions.py` and model unique constraints: server lock plus DB-level duplicate guard and result uniqueness.
5. Show `backend/app/api/features.py`: chat rate limit and intent-based Ask using persisted facts, not model-invented numbers.
6. Describe the scaling boundary: in-memory hub, simulator, and limiter need Redis/pub-sub/lease/shared limiter and an outbox before multiple instances.
7. Run tests and the built frontend. Be explicit that production deployment and 50-client latency still require external deployment/load-test verification.
