# GenAI SaaS Starter: AI Code Reviewer

A production-shaped, full-stack GenAI SaaS foundation (auth, dashboard, API keys, quotas, streaming) whose flagship app reviews your diffs with an LLM and returns structured, severity-ranked findings.

## Features

- **AI Code Reviewer.** Paste a diff or code snippet (with language selection) or upload a `.patch` / `.diff`. The model's answer streams token by token over Server-Sent Events. The final result is validated with Pydantic and saved: a summary, an overall score from 0 to 100, and findings with severity, file, line, explanation and a suggested fix.
- **Swappable LLM providers.** Anthropic Claude is the default (`claude-sonnet-5-5`). OpenAI, Gemini, local Ollama and a deterministic `fake` provider are also included. You switch with `LLM_PROVIDER` and `LLM_MODEL`.
- **Authentication:**
  - Email and password sign-up, with passwords hashed using argon2id.
  - Short-lived JWT access tokens in httpOnly `Secure` cookies.
  - Refresh tokens that rotate on every use and detect reuse.
  - CSRF protection on cookie-authenticated mutations.
  - Login rate limiting.
  - A clean seam for OAuth providers.
- **Dashboard:**
  - Overview: usage this month and recent reviews.
  - Review history with search, a status filter and a detail view.
  - API keys: create a key, see it once, revoke it. Keys are stored hashed.
  - Settings: profile and default model.
- **Public REST API.**
  - `POST /v1/reviews`, streaming or not.
  - `GET /v1/reviews/{id}`.
  - Authenticated with API keys.
  - Interactive OpenAPI docs at `/docs`.
- **Plans and quotas.** A `plans` table (the Free plan includes 50 reviews a month) and per-user usage metering. Requests over quota get a `429` with the reset date. Failed reviews are not billed.
- **Pluggable assistants.** The Code Reviewer is one module behind an `Assistant` interface and registry. A research, sales or support assistant would be another module.
- **Ready to run.** Postgres with SQLAlchemy 2 and Alembic, a seed script with demo data, and `docker compose up` for everything.

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI["Next.js dashboard<br/>(App Router, Tailwind)"]
    end
    CI["Scripts / CI<br/>(API key)"]

    subgraph API["FastAPI backend"]
        AUTH["/auth<br/>argon2, JWT cookies,<br/>refresh rotation, rate limit"]
        DASH["/api<br/>cookie session + CSRF"]
        V1["/v1<br/>API-key auth"]
        SVC["Review service<br/>quota check, SSE stream,<br/>Pydantic validation, metering"]
        ASST["Assistant registry<br/>code_reviewer"]
        LLM["LLM provider layer<br/>anthropic | openai | gemini | ollama | fake"]
    end

    DB[("Postgres<br/>users, plans, reviews,<br/>api_keys, usage_events")]
    PROV["Claude / OpenAI /<br/>Gemini / Ollama"]

    UI -- "fetch + cookies" --> AUTH
    UI -- "fetch + X-CSRF-Token,<br/>SSE stream" --> DASH
    CI -- "Bearer gsk_..." --> V1
    DASH --> SVC
    V1 --> SVC
    SVC --> ASST --> LLM --> PROV
    AUTH --> DB
    SVC --> DB
```

**Review flow.**

1. The service checks the input size and the user's quota, then creates a `pending` review.
2. It streams the provider's output to the client as SSE `token` events.
3. When the stream ends, it validates the full text against `ReviewResult`.
4. On success, it marks the review `completed` and records a usage event in one transaction. On failure (invalid output, refusal, truncation, provider error), it marks the review `failed` and records no usage.
5. It ends the stream with exactly one `result` or `error` event.

The non-streaming endpoint runs the same pipeline internally.

```
backend/
  app/
    llm/            provider interface + anthropic, openai/ollama, gemini, fake
    assistants/     Assistant protocol, registry, code_reviewer/ (schema, prompt, offline heuristics)
    auth/           cookies, dependencies (session, CSRF, API key), OAuth seam
    security/       argon2, JWT, API key hashing, rate limiter
    services/       sessions, usage/quotas, reviews (the pipeline)
    routers/        auth, dashboard (/api), public_v1 (/v1)
    billing/        BillingProvider interface (no implementation in the core)
    seed.py         demo user + sample reviews
  alembic/          migrations
  samples/          sample diffs to try
  tests/            pytest suite (SQLite + fake provider)
frontend/
  src/app/          landing, login/signup, dashboard pages
  src/lib/          API client (refresh + CSRF), SSE reader, types
  src/components/   UI, review result view, usage meter
```

## Quickstart (Docker)

```bash
cp .env.example .env      # optional: defaults run fully offline with the fake provider
docker compose up --build
```

- Web app: http://localhost:3000
- API docs: http://localhost:8000/docs

The API container runs the migrations and seeds a demo user with sample reviews. The demo credentials are in [`backend/app/seed.py`](backend/app/seed.py). You can also sign up with any email.

To use Claude for real reviews, set these in `.env` and restart:

```bash
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
```

If ports 3000 or 8000 are already taken, set `WEB_PORT`, `API_PORT` and `PUBLIC_API_URL`, plus `FRONTEND_ORIGINS` if the web port changes.

## Local development (without Docker)

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20+, and a Postgres database.

```bash
# Backend
cd backend
cp ../.env.example .env            # set DATABASE_URL to your Postgres
uv sync --all-extras
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app --reload --port 8000

# Frontend (second terminal)
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Browsers treat `http://localhost` as a secure context, so the `Secure` cookies work in local dev. Chrome and Firefox accept them; if your browser refuses them (Safari can, on plain `http`), set `COOKIE_SECURE=false` for development only.

## Using the API

Create a key in the dashboard under **API keys**, then:

```bash
# Non-streaming: returns the saved review (201)
curl -X POST http://localhost:8000/v1/reviews \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d @- <<'JSON'
{"content": "def load(s):\n    return eval(s)\n", "language": "python", "filename": "load.py"}
JSON

# Streaming: Server-Sent Events
curl -N -X POST http://localhost:8000/v1/reviews \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  --data-binary @<(jq -Rs '{content: ., stream: true}' backend/samples/add_user_lookup.diff)

# Fetch a review later
curl http://localhost:8000/v1/reviews/<id> -H "Authorization: Bearer $KEY"
```

A stream sends these events:

1. `start` (`review_id`, `provider`, `model`).
2. Many `token` events (`{"text": ...}`). A `reset` event means "discard the text so far": it happens when a server-side model fallback restarts the answer.
3. Exactly one final event: `result` (the saved review) or `error` (`{code, message}`).

The error codes and the HTTP status the non-streaming endpoint returns for each:

| Code | HTTP status | Meaning |
|---|---|---|
| `invalid_output` | 502 | The model's output failed validation |
| `truncated` | 502 | The output was cut off |
| `refusal` | 422 | The model declined to review the input |
| `llm_auth`, `llm_unavailable`, `llm_rate_limited` | 503 | The provider rejected the credentials, is unreachable, or is rate-limited |

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` (compose: `fake`) | `anthropic`, `openai`, `gemini`, `ollama` or `fake` |
| `LLM_MODEL` | empty | Empty means the provider's pinned default (`claude-sonnet-5-5` for Anthropic) |
| `ANTHROPIC_API_KEY` | empty | Claude API key |
| `ANTHROPIC_EFFORT` | `medium` | `output_config.effort` for Claude (`low` to `max`) |
| `ANTHROPIC_REFUSAL_FALLBACK` | `true` | Server-side refusal fallback (`fallbacks: "default"`) on supported Claude models |
| `OPENAI_API_KEY` | empty | OpenAI key (Chat Completions with JSON schema output) |
| `GEMINI_API_KEY` | empty | Gemini key (needs the `gemini` extra, which the Docker image includes) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server (OpenAI-compatible endpoint) |
| `DATABASE_URL` | `postgresql+psycopg://saas:saas@localhost:5432/saas` | SQLAlchemy URL |
| `JWT_SECRET` | dev placeholder | At least 32 characters. Startup refuses the placeholder when `ENVIRONMENT=production` |
| `ACCESS_TOKEN_TTL_SECONDS` | `900` | Access-token lifetime |
| `REFRESH_TOKEN_TTL_SECONDS` | `604800` | Refresh-token lifetime |
| `COOKIE_SECURE` | `true` | `Secure` flag on auth cookies |
| `COOKIE_DOMAIN` | empty | Cookie domain when the API and web app run on different subdomains |
| `FRONTEND_ORIGINS` | `http://localhost:3000` | Comma-separated CORS / Origin allow-list |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS` | `5` / `300` | Login rate limit (per email and per IP) |
| `MAX_REVIEW_INPUT_CHARS` | `60000` | Larger inputs get a `413` (they are never truncated) |
| `FAKE_STREAM_DELAY_MS` | `0` (compose: `15`) | Delay between fake tokens, so the offline demo visibly streams |
| `ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Frontend: the API base URL, inlined at build time (compose: `PUBLIC_API_URL`) |
| `SEED_DEMO` | `true` | Compose: seed the demo user on start |

## Tests

```bash
cd backend
uv run pytest           # tests run on SQLite with the fake provider; no network, no Docker
uv run ruff check . && uv run ruff format --check .

cd ../frontend
npx tsc --noEmit
npm run build
```

The test database is a throwaway **SQLite** file created per run, so the suite needs neither Docker nor Postgres. The schema uses only portable types, and one test runs the real Alembic migration up and down.

To run the same suite on Postgres, point `TEST_DATABASE_URL` at an **empty, disposable** database (the suite creates its tables and deletes every row after each test):

```bash
TEST_DATABASE_URL=postgresql+psycopg://saas:saas@localhost:5432/saas_test uv run pytest
```

The suite covers:

- **Auth:** sign-up, bad password, no user enumeration, the rate limit, expired and tampered tokens, CSRF (missing, wrong, and a token from another session), refresh rotation and reuse detection, the Origin check, logout.
- **API keys:** shown once, stored hashed, revoked keys rejected, scoped to their owner, no dashboard access with a key.
- **Quotas:** the `429`, the monthly reset, and token metering.
- **Reviews with the fake provider:** streaming and non-streaming, on the dashboard and the public API; search and pagination; the model setting; input limits.
- **Structured output:** invalid JSON, schema violations, refusal, truncation, fenced JSON, fallback resets, and the portable JSON schema.
- **Providers:** the registry and its extension hook, tool calling normalized across providers, and the shape of each provider's requests.
- **Migrations and seed:** the migration runs up and down, and the seed is idempotent.

Nothing in the suite calls a live LLM API. The Anthropic, OpenAI and Gemini adapters are covered only at the level of request shape and message conversion.

## Security notes

- **Passwords:** hashed with argon2id (`argon2-cffi` defaults) and rehashed on login when parameters change. A login for an unknown email runs a dummy verification to keep timing similar, and both failure cases return the same error.
- **Sessions:**
  - The access token is a JWT (HS256, 15 minutes) in an `httpOnly; Secure; SameSite=Lax` cookie.
  - The refresh token is an opaque random string in an `httpOnly; Secure; SameSite=Strict` cookie scoped to `/auth`. Only its SHA-256 hash is stored.
  - Every refresh rotates the token. Replaying an already-rotated token revokes its whole family.
- **CSRF:** a signed double-submit token. It is a random value embedded in the signed access JWT and returned to the SPA in the JSON body of `/auth/login`, `/auth/signup`, `/auth/refresh` and `/auth/me`. Every non-GET `/api/*` call must send it in `X-CSRF-Token`, and it is compared in constant time.
  - CORS allows credentials only for `FRONTEND_ORIGINS`.
  - `/auth/*` also rejects foreign `Origin` headers.
  - API-key requests are not cookie-based, so they don't need CSRF.
- **API keys:** `gsk_<prefix>_<secret>`, generated with `secrets`. They are stored as SHA-256 hashes (fine for high-entropy random keys and allows an indexed lookup) with a display prefix. A key is shown once, can be revoked, and records when it was last used.
- **Rate limiting:** in memory and per process (per email and per IP). With several workers or replicas, back it with Redis behind the same interface.
- **Quotas:** reviews still in flight count toward the quota, so a burst of parallel requests can't overrun it by much. There is no row lock, so a small race window remains.
- **Prompt injection:** the code under review is wrapped in `<code>` tags, and the system prompt says to treat it as data. The output is always forced through a JSON schema and validated, so injected instructions cannot change the response shape. Treat findings as advice, not as an authority.
- **Input limits:** inputs over `MAX_REVIEW_INPUT_CHARS` are rejected with `413`, never silently truncated.
- **Secrets:** only `.env.example` is committed. Startup refuses the placeholder `JWT_SECRET` in production. Provider keys stay on the server.
- **Before production:**
  - Set a strong `JWT_SECRET`.
  - Terminate TLS in front of the services.
  - Restrict `FRONTEND_ORIGINS`.
  - Put the rate limiter on Redis.
  - Add email verification and password reset, which v1 does not include.
  - Run behind a reverse proxy that does not buffer `text/event-stream`. The API sends `X-Accel-Buffering: no` for nginx.

## Extending

- **New LLM provider:** implement the `LLMProvider` protocol in `app/llm/base.py` (`chat`, `stream` and `available_models`) and call `register_provider("name", factory)`.
- **New assistant:** implement the `Assistant` protocol in `app/assistants/base.py` (prompt, messages, JSON schema and `parse_output`) and call `register_assistant(...)`.
- **OAuth:** implement `IdentityProvider` in `app/auth/providers.py`. `User.password_hash` is already nullable.
- **Billing:** implement `BillingProvider` in `app/billing/` and install it with `set_billing_provider(...)`. Plans already have `price_cents` and `external_price_id`.

## Screenshots

_Placeholders: add screenshots of the landing page, a streaming review, history and API keys._

| Streaming review | Review detail | API keys |
|---|---|---|
| `docs/screenshots/review.png` | `docs/screenshots/detail.png` | `docs/screenshots/keys.png` |

## Pro version

A Pro edition with extra features for teams is planned. [Learn more (link coming soon)](#).

## License

MIT. See [LICENSE](LICENSE).
