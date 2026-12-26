# Krikbuzz Live — Architecture

## System architecture

```text
React + Vite (Vercel)
  ├─ REST /api/* ─────┐
  └─ WebSocket /ws ───┤
                      ▼
             FastAPI (Render)
       ┌──────────┼───────────┐
       │          │           │
  Services     Auth/JWT    WebSocket hub
       │          │           │
       └──────────┼───────────┘
                  ▼
       SQLAlchemy + Alembic
                  ▼
          Supabase Postgres
```

FastAPI owns match rules and authorization. The frontend is a client of the API and has no match-state authority. The in-process hub supports one backend process. Redis pub/sub is the next scaling step for multiple processes.

## Database schema

```mermaid
erDiagram
     MATCHES ||--o{ INNINGS : contains
     INNINGS ||--o{ DELIVERIES : records
     MATCHES ||--o{ DELIVERIES : sequences
     USERS ||--o{ PREDICTIONS : makes
     MATCHES ||--o{ PREDICTIONS : has
     PREDICTIONS ||--o| PREDICTION_RESULTS : scores
     USERS ||--o{ CHAT_MESSAGES : authors
     MATCHES ||--o{ CHAT_MESSAGES : contains
```

- `users`: unique normalized email, Argon2 password hash, role constraint (`fan`/`admin`).
- `matches`: match ID (demo ID is `demo`), teams, status and current innings.
- `innings`: unique match/innings number; batting team and aggregate runs, wickets and legal balls.
- `deliveries`: match-global increasing sequence, innings and displayed over/ball coordinates, runs/extras/wicket/legal status, timestamp, commentary state/text. Unique match/sequence constraint supports replay.
- `predictions`: unique user/match/innings/over; allowed-bucket constraint.
- `prediction_results`: unique prediction result, actual bucket and points; prevents duplicate scoring.
- `chat_messages`: persisted match-scoped message and author.

The schema is managed by Alembic in `backend/migrations`. FastAPI upgrades to the current migration revision on startup.

## API contract

- `GET /api/health` → `{ "status": "ok" }`
- `POST /api/auth/signup`, `POST /api/auth/login` → bearer JWT and public user.
- `GET /api/auth/me` → authenticated user.
- `GET /api/matches` → match scorecards.
- `GET /api/matches/{id}/balls?since=N` → ordered deliveries with sequence greater than N.
- `POST /api/matches/{id}/predictions` → authenticated fan prediction.
- `GET /api/matches/{id}/leaderboard` → persisted points by fan.
- `GET|POST /api/matches/{id}/chat` → recent messages / authenticated write.
- `POST /api/matches/{id}/ask` → verified data answer.
- `POST /api/matches/{id}/simulate` → admin-only delivery.
- `WS /ws?matchId=demo&since=N` → replay then ordered live feed; supports `ping`/`pong` and server heartbeats.

Errors use standard HTTP statuses and FastAPI `detail` responses. Authentication is a Bearer access token. The frontend treats API failures as visible states.

## WebSocket lifecycle and reconnect

On connect, the hub accepts the socket, acquires the per-match lock used by live publish, reads all persisted rows with sequence greater than the client's cursor in ascending order, sends them, and only then adds the client to the live subscriber set before releasing the lock. A broadcaster cannot interleave between replay and registration. The sequence cursor also filters already-delivered events. Disconnect cleanup removes sockets and cursors. The browser reconnects with its largest observed sequence; the REST feed is also used for initial hydration.

This synchronization works within one process. Multiple server workers require a shared ordering authority and Redis stream/pub-sub (or database outbox) rather than independent in-memory locks.

## Simulator and score calculation

The FastAPI lifespan seeds match `demo` and starts one asynchronous simulator loop per process. Each tick runs a synchronous database transaction in a worker thread, commits delivery plus innings aggregates, then broadcasts immediately. Only legal balls advance the over count; wides and no-balls do not. Innings end at 10 wickets or 20 overs and the second innings is created. Simulator delivery outcomes include boundaries, wickets, wides, no-balls and byes. AI commentary runs after fanout and persists asynchronously.

A deployment must run one API process for the demo simulator in this version. Running multiple workers would start duplicate simulators; use a distributed lease or dedicated worker before scaling horizontally.

## Predictions and scoring

A prediction is accepted only for the current unstarted over. Any delivery in that over closes it. A database unique constraint prevents duplicate user/over rows even during concurrent requests. After the sixth legal ball, runs for the over are bucketed and each prediction gets one uniquely constrained result. Exact bucket yields 10, adjacent bucket 3, otherwise 0. The leaderboard aggregates stored results.

## AI grounding and moderation

Gemini is configured server-side through `GEMINI_API_KEY`. Commentary prompts receive only the current delivery's verified attributes; the score event is committed and broadcast before generation. On provider errors or unset credentials, short factual templates are stored instead. Ask the Match currently answers supported intents directly from database rows (current score, top scorer, recent deliveries, prediction leaderboard); it does not delegate numeric calculations to an LLM. Unsupported questions explicitly report that verified information is unavailable. Chat moderation uses Gemini when configured and falls back to a documented conservative explicit-abuse term filter on missing/failed provider. No credentials are sent to the browser.

## Security

- Argon2 password hashing and expiring signed JWTs.
- User role is reloaded from the database for every protected HTTP call; admin checks happen on the server.
- Public signup always creates `fan`; optional first admin bootstrap is configured using server-only environment credentials.
- Pydantic validates request fields and length limits.
- SQLAlchemy parameterization, relational constraints, and transactional writes.
- CORS origins are explicit and configurable.
- Chat throttling is enforced server-side (5 per 10 seconds per user in one process).

## Scaling considerations for 100,000 fans

The current single-process in-memory hub and local rate limiter are not sufficient for 100,000 concurrent fans or multiple API instances. Scale by adding Redis Streams/pub-sub for ordered fanout, shared rate limiting, and simulator leader election; use a transactional outbox to couple committed deliveries to publish; partition match rooms across WebSocket gateways; apply backpressure and bounded per-client queues; cache read-heavy scorecards; use Postgres connection pooling and read replicas; and load-test at realistic network and deployment limits. For very large broadcasts, consider a managed WebSocket gateway and regional fanout.

## Known limitations

- Chat moderation and rate limits are process-local; use shared Redis for multi-instance correctness.
- Simulator lifecycle currently runs inside the API process and requires a single process.
- Match-level sequence is increasing, while innings/over/ball coordinates reset per innings.
- AI service integration requires a valid Gemini API key; deterministic commentary and explicit unavailable answers remain usable without it.
- Deployment has not been verified until provider credentials, Supabase database, Vercel frontend and Render service are configured and exercised.
