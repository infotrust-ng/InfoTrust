# infoTrust Platform Deployment Guide

**Custom Domain:** `infotrust.ng`  
**Frontend Host:** Vercel  
**Backend & Workers Host:** Render (current live environment); Microsoft Azure is the decided target — see [AZURE_MIGRATION.md](AZURE_MIGRATION.md)  
**Object Storage:** Cloudflare R2 / AWS S3 (current) or Azure Blob Storage (target; adapter installed)  
**Blockchain Network:** Arbitrum One (`Chain ID: 42161`, Contract: `0xfa0adCE32c62862027E6eac315C49fB46e7E2899`)

---

## Pre-deployment preflight (read-only)

Before and after an authorised deployment, run the read-only preflight. It performs GET/OPTIONS probes only (no
authentication, writes, deploys or configuration changes) and exits non-zero on a stale API, disabled readiness,
dev-auth exposure, CORS failure or a zoom-locked frontend:

```bash
python backend/scripts/production_preflight.py \
  --api-base https://api.infotrust.ng \
  --web-base https://infotrust.ng \
  --origin https://infotrust.ng \
  --expected-commit "$(git rev-parse origin/main)" \
  --json-out /tmp/infotrust-preflight.json
```

Warnings are expected while grounded QA has no provider credential and while `/metrics` remains public; they do not
block the exit code. Treat any `FAIL` as a stop signal for the release window.

## 1. Architecture Overview

```text
[ Citizens / Observers ]
           │
           ▼ HTTPS (infotrust.ng)
┌───────────────────────────┐
│   Vercel Edge Network     │  React 19 + Vite PWA (frontend/)
│   (frontend/vercel.json)  │  30-min offline cache + Service Worker
└─────────────┬─────────────┘
              │ HTTPS REST (api.infotrust.ng/api/v1)
              ▼
┌──────────────────────────────────────────────────────────┐
│                 Render Private Network                   │
│                                                          │
│  ┌────────────────┐    ┌──────────────────────────────┐  │
│  │ election-api   │    │ Celery Workers & Beat        │  │
│  │ (FastAPI/ASGI) │    │ - default,notifications      │  │
│  └───────┬────────┘    │ - crawl (Scrapy spiders)     │  │
│          │             │ - media (uploads/OCR)        │  │
│          ▼             │ - beat (15s Merkle sweep)    │  │
│  ┌────────────────┐    └──────────────┬───────────────┘  │
│  │ PostgreSQL 16  │◄──────────────────┤                  │
│  │ & Redis 7      │                   │                  │
│  └────────────────┘                   │                  │
└───────────────────────────────────────┼──────────────────┘
                                        │
            ┌───────────────────────────┴──────────────────────────┐
            ▼                                                      ▼
┌───────────────────────┐                            ┌─────────────────────────────┐
│ Cloudflare R2 / S3    │                            │ Arbitrum One (42161)        │
│ (Private Media Bucket)│                            │ ReportIntegrityAnchor.sol   │
└───────────────────────┘                            │ 0xfa0adCE3...e7E2899        │
                                                     └─────────────────────────────┘
```

### What runs in production (2026-12-20)

Only the API is deployed on Render (one web service). Redis, the Celery workers and the scheduler
above are **not** running, so claim submission, crawling on a schedule and blockchain anchoring do not work there.
The site hides claim submission while `VITE_SUBMISSIONS_OPEN` is unset. Set it to `true` on Vercel only after a test
submission completes end to end.

---

## 2. Pre-Deployment Checklist

Before deploying to production, ensure the following checks pass:

1. **CORS & Custom Domain**:
   - Backend `CORS_ORIGINS` includes `https://infotrust.ng` and `https://www.infotrust.ng`.
   - `CORS_ORIGIN_REGEX` allows only this project's Vercel preview URLs (`^https://infotrust[a-z0-9-]*\.vercel\.app$`).
2. **PostgreSQL Driver Compatibility**:
   - `Settings.normalize_database_url` automatically converts `postgres://` and `postgresql://` connection strings injected by Render into `postgresql+psycopg://` for SQLAlchemy + `psycopg` v3.
3. **Production Safety Guards (`APP_ENV=production`)**:
   - `ENABLE_DEV_AUTH` **must** be `false`.
   - `AI_MOCK_MODE` **must** be `false`.
   - `JWT_JWKS_URL` and `JWT_ISSUER` **must** be configured for real authentication.
   - For real browser accounts, set `JWT_AUDIENCE=authenticated` and point
     `JWT_JWKS_URL`/`JWT_ISSUER` at the Supabase project, then set
     `VITE_SUPABASE_URL`/`VITE_SUPABASE_ANON_KEY` on Vercel. See
     [AUTH.md](AUTH.md). Without those, only operator-issued reviewer tokens work.
   - **Auth email:** set the Supabase Site URL to `https://infotrust.ng`, allow the
     production/preview/localhost redirect URLs, and configure custom SMTP so
     confirmation mail comes from InfoTrust rather than Supabase. See
     [EMAIL.md](EMAIL.md).
   - `GEMINI_API_KEY` **must** be set when `AI_TEXT_TRIAGE_ENABLED=true`.
4. **Blockchain Relayer Gas**:
   - The relayer wallet corresponding to `BLOCKCHAIN_PRIVATE_KEY` holds `ANCHOR_ROLE` on `0xfa0adCE32c62862027E6eac315C49fB46e7E2899` (Arbitrum One, chain `42161`) and is funded with Arbitrum One ETH. Set a low-balance alert for a 20–50 batch runway.
   - `BATCH_CONFIRMATIONS_REQUIRED` is `12` for Arbitrum One.
5. **Secrets Hygiene**:
   - Never commit `.env` files. Only commit `.env.example` templates ([backend/.env.example](../backend/.env.example), [frontend/.env.example](../frontend/.env.example), [blockchain/.env.example](../blockchain/.env.example)).
6. **Voice (ElevenLabs)**:
   - `ELEVENLABS_API_KEY` enables the voice orb. It is the only speech service: without it, voice is off even if
     `GEMINI_API_KEY` is set. `ELEVENLABS_VOICE_ID` must be a
     voice the plan may use (free-tier keys cannot use library voices; 402/403 is
     reported as `VOICE_FORBIDDEN`).
   - `GEMINI_API_KEY` should belong to a project with billing switched on: a free one allows 15 requests a minute, and Google may
     use and read what is sent (see [VOICE_FIRST.md](VOICE_FIRST.md) §5).
   - In the ElevenLabs account, switch off the use of your data for training (*Terms and Privacy*, *Data use*).
   - Leave `SPITCH_HEARS` and `SPITCH_SPEAKS` empty. Spitch stays switched off.
   - Optional: `ELEVENLABS_AGENT_ID` for Conversational AI mode and
     `VOICE_AGENT_TOOL_SECRET` for its server-side RAG tool. With no secret the
     tool endpoint stays closed (fail closed).
   - After deploy, `GET /api/v1/voice/status` must report `available: true` and
     `GET /api/v1/qa/status` must report `available: true` before the orb can
     complete a turn.

### 2.1 Deploy the API before the frontend

On 2026-12-13 the frontend was live against an older API: the console showed
`/api/v1/voice/status 404` because the Render service predated the voice routes,
while Vercel already served a bundle that called them. The API is the capability
source for the UI, so deploy it first and verify:

```bash
curl -s https://api.infotrust.ng/api/v1/voice/status
curl -s https://api.infotrust.ng/api/v1/qa/status
curl -s https://api.infotrust.ng/api/v1/auth/config
```

All three must return `200`. A 404 is handled honestly by the UI (it reports the
voice service as not deployed and offers typed search), but voice only works once
the API routes exist.

### 2.2 Provider keys are necessary, but they are not enough

A fresh deployment answers nothing until **all three** of these are true:

1. **Grounded answering is configured** — `GET /api/v1/qa/status` returns
   `available: true`. Set `GEMINI_API_KEY` (and the matching `GEMINI_MODEL`) on
   the API service. Without it the endpoint correctly returns
   `503 QA_NOT_CONFIGURED`; the UI now shows that message instead of pretending.
2. **Voice is configured** — `GET /api/v1/voice/status` returns
   `available: true`. Set `ELEVENLABS_API_KEY` (optionally `ELEVENLABS_VOICE_ID`,
   `ELEVENLABS_TTS_MODEL`, `ELEVENLABS_STT_MODEL`). Without it the orb reports
   “Voice is unavailable”.
3. **The corpus is non-empty and approved** — a fresh database has no sources and
   no published reports (`GET /api/v1/sources` → `[]`, `GET /api/v1/feed` → no
   items). Seed, crawl and approve evidence before expecting answers:

```bash
TOKEN=<admin JWT>
# 1. Seed the approved Nigerian electoral sources (admin)
curl -s -X POST https://api.infotrust.ng/api/v1/admin/sources/seed \
  -H "Authorization: Bearer $TOKEN"
# 2. Trigger a crawl of the relevant source(s)
curl -s -X POST https://api.infotrust.ng/api/v1/admin/sources/<source-id>/crawl \
  -H "Authorization: Bearer $TOKEN"
# 3. Review the fetched documents and approve the exact version you read
curl -s https://api.infotrust.ng/api/v1/review/evidence -H "Authorization: Bearer $TOKEN"
# Optional: which to read first. Score 0-100 = common voter questions answered (max 60,
# 20 each for a question no page in use answers) + source quality (max 40), with warnings.
# Advice only; it is not part of what you approve. The Review screen sorts by it.
curl -s https://api.infotrust.ng/api/v1/review/evidence/ranking -H "Authorization: Bearer $TOKEN"
curl -s https://api.infotrust.ng/api/v1/review/documents/<document-id> -H "Authorization: Bearer $TOKEN"
curl -s -X POST https://api.infotrust.ng/api/v1/review/documents/<document-id>/approve \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"expected_review_digest":"<digest from the detail response>"}'
```

Without approved evidence the platform must return `INSUFFICIENT_EVIDENCE` (or
`REVIEW_REQUIRED`); it is not allowed to invent a verdict from world knowledge.

### 2.3 Evidence schema and retrieval v2

Before deploying this release:

1. Apply migrations through `0005_retrieval_v2` (see the
   [production runbook](PRODUCTION_RELEASE_RUNBOOK.md)). `0005` requires the
   PostgreSQL `vector` extension; if it is unavailable, keep the previous image
   or use an Azure PostgreSQL server with pgvector. `/api/v1/health/ready` now
   fails unless the database is at the expected head.
2. Keep `RETRIEVAL_MODE=fts` until the evaluation gate passes. `hybrid` is
   opt-in and falls back to FTS if the embedding service is missing or fails.
3. To evaluate/run hybrid, set:

   ```dotenv
   RETRIEVAL_MODE=hybrid
   EMBEDDING_ENABLED=true
   EMBEDDING_API_URL=https://<hosted-embedding-endpoint>
   EMBEDDING_API_KEY=<secret>
   EMBEDDING_MODEL=BAAI/bge-m3
   EMBEDDING_DIMENSIONS=1024
   EMBEDDING_VERSION=bge-m3-v1
   EMBEDDING_API_STYLE=openai
   ```

   Then backfill passages and embeddings:

   ```bash
   cd backend
   python -m scripts.backfill_passages --apply
   python -m scripts.backfill_embeddings --apply
   ```

   The backfills are idempotent. The scheduled `intelligence.sync` task keeps
   new approved versions up to date; a passage/embedding backfill does not
   change the source text or publish anything.
4. `QA_TRACE_ENABLED=true` records retrieval runs and gate decisions without
   evidence excerpts. `QA_TRACE_STORE_TEXT` defaults to false; enable it only
   after the retention/privacy decision. Reviewers can inspect runs through
   `GET /api/v1/qa/runs` and `GET /api/v1/qa/runs/{run_id}`.
5. The human-reviewed evaluation dataset is still required before adopting a
   new retrieval ranking. The `retrieval_v2` runner deliberately refuses to
   score an empty/unreviewed dataset.

For Azure Blob Storage, set `STORAGE_BACKEND=azure`,
`AZURE_STORAGE_CONNECTION_STRING` and `AZURE_STORAGE_CONTAINER`; the container
must be private. Keep the S3 variables unused. See
[AZURE_MIGRATION.md](AZURE_MIGRATION.md) for the full target architecture.

**Wake phrase.** “Hey InfoTrust” is a spoken opener **inside** the voice
interface. Opening the orb (or pressing `V`) is what requests microphone permission;
browsers do not allow a page to open the microphone silently on load. Listening for
“InfoTrust” while voice is closed is the separate, opt-in **Hands-free** switch: a
local wake-word model, off by default, with its privacy note under “Privacy” in the voice screen (see
`Docs/VOICE_FIRST.md`, *Hands-free*). Vercel must serve `.wasm` files as
`application/wasm` (its default).

---

## 3. Step-by-Step Deployment on Render (Backend + Workers)

### Option A: One-Click Blueprint Deployment (Recommended)

The root [render.yaml](../render.yaml) provisions PostgreSQL 16, Redis 7, the FastAPI Web Service, 3 Celery Workers, and Celery Beat automatically.

1. Log in to [dashboard.render.com](https://dashboard.render.com).
2. Click **New +** → **Blueprint**.
3. Connect your GitHub repository (`InfoTrust` / `AI-election-hackathon`).
4. Review the resources parsed from `render.yaml` and click **Apply**.
5. Fill in the prompted secret environment variables in the `election-shared-env` group and `election-api` service:
   - `GEMINI_API_KEY`
   - `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` (from Cloudflare R2 or AWS S3)
   - `BLOCKCHAIN_RPC_URL` (dedicated RPC provider URL; treat as a secret)
   - `BLOCKCHAIN_PRIVATE_KEY` (`0x...` dedicated relayer key with `ANCHOR_ROLE` on Arbitrum One)
   - `JWT_ISSUER` and `JWT_JWKS_URL`

### Option B: Manual Dashboard Setup

If creating services individually in Render:
1. **PostgreSQL 16**: Create a Postgres 16 database (`election`), note the **Internal Database URL**.
2. **Redis 7**: Create a Redis instance with `maxmemoryPolicy: noeviction`, note the **Internal Redis URL**.
3. **Web Service (`election-api`)**:
   - **Runtime**: Docker
   - **Docker Context**: `.` *(repository root, required so `backend/Dockerfile` can install `blockchain/`)*
   - **Dockerfile Path**: `backend/Dockerfile`
   - **Pre-Deploy Command**: `alembic upgrade head`
   - **Health Check Path**: `/api/v1/health/live`
4. **Background Workers**: Create 4 Docker background workers using the same Docker Context (`.`) and Dockerfile (`backend/Dockerfile`), overriding the Docker Command for each:
   - `election-worker-default`: `celery -A app.workers.celery_app:celery_app worker -Q default,notifications --loglevel=info`
   - `election-worker-crawl`: `celery -A app.workers.celery_app:celery_app worker -Q crawl --loglevel=info`
   - `election-worker-media`: `celery -A app.workers.celery_app:celery_app worker -Q media --loglevel=info`
   - `election-scheduler`: `celery -A app.workers.celery_app:celery_app beat --loglevel=info`

---

## 4. Custom Domain & DNS Setup (`infotrust.ng`)

### 4.1 Frontend (`infotrust.ng` & `www.infotrust.ng` on Vercel)
1. In Vercel Project Settings → **Domains**, add `infotrust.ng` and `www.infotrust.ng`.
2. Add the DNS records shown by Vercel at your domain registrar:
   - **A Record**: `@` → `76.76.21.21`
   - **CNAME Record**: `www` → `cname.vercel-dns.com`
3. In Vercel Project Settings → **Environment Variables**, add:
   - `VITE_API_URL` = `https://api.infotrust.ng` *(or `https://election-api.onrender.com` if not using a custom API subdomain yet)*
   - `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` when using real accounts (public anon key only — never the service-role key)
4. Redeploy the Vercel project so the Vite build embeds `VITE_API_URL`.

### 4.2 Backend API (`api.infotrust.ng` on Render)
1. In Render → `election-api` → **Settings** → **Custom Domains**, add `api.infotrust.ng`.
2. Add the DNS record at your registrar:
   - **CNAME Record**: `api` → `election-api.onrender.com` *(use your exact Render hostname)*
3. Render automatically provisions and renews the TLS certificate via Let's Encrypt.

---

## 5. Post-Deployment Verification

Run these checks after both Vercel and Render finish deploying:

```bash
# 1. Process liveness
curl -s https://api.infotrust.ng/api/v1/health/live
# Expected: {"data":{"status":"ok","commit":"<git sha>"},"request_id":"..."}
# "commit" is the deployed git commit (RENDER_GIT_COMMIT / RAILWAY_GIT_COMMIT_SHA /
# GIT_COMMIT). Compare it with `git rev-parse origin/main`; "unknown" means the
# host did not provide one.

# 2. PostgreSQL readiness
curl -s https://api.infotrust.ng/api/v1/health/ready
# Expected: {"data":{"status":"ready"},"request_id":"..."}

# 3. CORS preflight check for infotrust.ng
curl -i -X OPTIONS https://api.infotrust.ng/api/v1/health/live \
  -H "Origin: https://infotrust.ng" \
  -H "Access-Control-Request-Method: GET"
# Expected: HTTP/2 200 with access-control-allow-origin: https://infotrust.ng
```

Finally, open `https://infotrust.ng` in a browser, search for a claim, and verify in DevTools Network tab that requests resolve against `https://api.infotrust.ng/api/v1/...` with status `200`.
