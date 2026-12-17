# Render → Azure migration guide

Status: **plan only; no Azure resources or production changes have been made
from this checkout.** The live API is currently served from Render. The target
architecture is Microsoft Azure. Use this with [ADR-001](ADR-001-EVIDENCE-INTELLIGENCE.md)
and the [production runbook](PRODUCTION_RELEASE_RUNBOOK.md).

## 1. Target architecture

| Capability | Azure target | Notes |
|---|---|---|
| API | Azure Container Apps | One revision at a time; health probes `/api/v1/health/live` and `/api/v1/health/ready`. |
| Celery workers | Separately scaled Container Apps | default/notifications, crawl, media queues — same commands as `render.yaml`. |
| Scheduler | Container App running `celery beat` | Periodically runs crawl, integrity, notification and `intelligence.sync` tasks. |
| Database | Azure Database for PostgreSQL Flexible Server | `vector` extension must be allowlisted/available; backups/PITR; private networking. |
| Queue/cache | Azure Cache for Redis | Celery broker/result backend and rate-limit store. |
| Private uploads | Azure Blob Storage | Private container; adapter `STORAGE_BACKEND=azure`; short-lived read SAS. |
| Secrets | Azure Key Vault | Postgres URL, JWKS, Gemini, ElevenLabs, storage connection string. Container Apps secrets/managed identity. |
| Container images | Azure Container Registry | Build from repository root with `backend/Dockerfile`; deploy revisions by digest. |
| Telemetry | Azure Monitor + Application Insights | Structured logs already use correlation IDs; add OpenTelemetry/Metrics in a later step. |
| Edge/WAF | Azure Front Door | Custom domain, TLS, CORS, rate protection. Frontend may remain on Vercel during the first cutover. |

Do not introduce Kubernetes, a separate vector database, or microservices for
this migration. The modular monolith and separate workers already match the
Container Apps model.

## 2. Required application configuration

Set these on the API and workers (workers need database/Redis/storage and the
providers used by their queue):

```dotenv
APP_ENV=production
ENABLE_DEV_AUTH=false
DATABASE_URL=postgresql+psycopg://<user>:<password>@<server>.postgres.database.azure.com:5432/<db>?sslmode=require
REDIS_URL=rediss://...                 # Azure Cache for Redis with TLS
JWT_JWKS_URL=https://<project>.supabase.co/auth/v1/.well-known/jwks.json
JWT_ISSUER=https://<project>.supabase.co/auth/v1
JWT_AUDIENCE=authenticated
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.5-flash-lite
ELEVENLABS_API_KEY=...
STORAGE_BACKEND=azure
AZURE_STORAGE_CONTAINER=election-private
AZURE_STORAGE_CONNECTION_STRING=...   # store in Key Vault, never in an image
RETRIEVAL_MODE=fts                    # start with the measured baseline
QA_TRACE_ENABLED=true
QA_TRACE_STORE_TEXT=false
```

Retrieval v2 is opt-in until the evaluation gate is met:

```dotenv
EMBEDDING_ENABLED=true
EMBEDDING_API_URL=https://<hosted-embedding-endpoint>
EMBEDDING_API_KEY=...                 # Key Vault
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DIMENSIONS=1024
EMBEDDING_VERSION=bge-m3-v1
EMBEDDING_API_STYLE=openai            # or huggingface
EMBEDDING_TIMEOUT_SECONDS=10
```

`RUN_DB_MIGRATIONS` must remain unset on long-running services. Apply schema
changes once with a dedicated migration job (section 4). `HEALTH` must report
`database schema at expected revision 0005_retrieval_v2`.

## 3. Database migration and pgvector

The current production database is reported to be at `0001` while the
application expects the temporal/evidence schema. The upgrade path is:

`0001_initial → 0002_document_supersession → 0003_temporal_evidence → 0004_evidence_intelligence → 0005_retrieval_v2`

Before the window:

1. Confirm `alembic_version` and table shapes (read-only queries in the
   production runbook).
2. Back up the Render database with `pg_dump --format=custom`; verify the
   checksum and restore it into an isolated database.
3. On Azure staging:
   - confirm `vector` is in `pg_available_extensions` and allowed for the
     Flexible Server;
   - run `alembic upgrade head` on the restored copy, capturing the SQL and
     duration;
   - check `documents`, `sources` and `document_passages`, and run the retrieval
     smoke test with a question that actually needs evidence.
4. Do the same final backup and migration in a maintenance window with writes
   paused. `0003` has no ordinary downgrade; `0005` requires the `vector`
   extension and builds an HNSW index. Do not combine this with retrieval
   ranking changes.

`0005` intentionally fails if pgvector is unavailable. Do not bypass that guard
by editing the migration in production; enable the extension or defer
retrieval v2.

## 4. Migration job and deployment order

Run migrations as a one-off Azure Container Apps Job built from the same image:

```text
/bin/sh -c "alembic upgrade head"
```

Keep the job off until the release window. The API and workers roll out only
after the job succeeds. The migration job must not run on every replica.

Recommended order:

1. Azure staging environment, restored database, schema at 0005.
2. API + workers with `RETRIEVAL_MODE=fts`, FTS smoke tests, `/health/ready`,
   `/health/corpus`.
3. Run backfills against staging (no source text changes):

   ```bash
   python -m scripts.backfill_passages --apply --limit 1000
   python -m scripts.backfill_embeddings --apply --limit 1000  # only after embedding config is set
   ```

4. Enable embedding ingestion and evaluate; keep `RETRIEVAL_MODE=fts` until the
   frozen evaluation set passes.
5. Cut over production traffic; verify a retrieval-requiring `/qa/ask`, one
   voice transcription and one submission.
6. Keep Render alive as the rollback environment for a defined observation
   period. Never dual-write.

## 5. Azure-specific implementation notes

- **Storage:** `backend/app/services/storage.py` still defaults to S3-compatible
  signing for non-Azure backends. `STORAGE_BACKEND=azure` uses
  `backend/app/services/azure_storage.py`, which requires the container to be
  private and a connection string. Managed identity and Azure RBAC are the
  preferred next step for production secret handling.
- **Postgres extension:** the current CI and Docker Compose use
  `pgvector/pgvector:pg16`; Azure Flexible Server must be configured to allow
  `vector`. Verify before applying `0005`.
- **Workers:** use the queue commands from `render.yaml`:
  - `celery -A app.workers.celery_app:celery_app worker -Q default,notifications --loglevel=info`
  - `celery -A app.workers.celery_app:celery_app worker -Q crawl --loglevel=info`
  - `celery -A app.workers.celery_app:celery_app worker -Q media --loglevel=info`
  - `celery -A app.workers.celery_app:celery_app beat --loglevel=info`
  The new `intelligence.sync` and `intelligence.purge_traces` tasks are
  scheduled on beat and handled by the default worker.
- **Health:** Container Apps probes should use `/api/v1/health/live` for
  liveness and `/api/v1/health/ready` for readiness. Readiness now checks the
  exact Alembic head; a partially migrated database must not receive traffic.
- **Egress/privacy:** Gemini and ElevenLabs are external providers. Azure
  hosting does not remove that data flow; confirm the provider terms/region and
  record the decision. If Azure-only egress is required, that is a separate
  generation-provider migration and must be benchmarked before adoption.
- **Metrics/alerts:** the API exposes Prometheus metrics at `/metrics` when
  `EXPOSE_OPS=true`. Alert on `qa_retrieval_runs_total{outcome="unavailable"}`,
  non-zero `qa_trace_persist_failures_total`, non-`ok`
  `embedding_query_requests_total`, `/api/v1/health/ready` failure, and p95
  `qa_retrieval_duration_seconds`. Azure Monitor should scrape or forward these
  metrics; structured `qa.*` logs carry correlation IDs but no question text or
  evidence excerpts.
- **Frontend:** keep the Vercel origin during the API cutover and add the Azure
  API origin to CORS only when it is verified. A full frontend move is a later
  release.

## 6. Pre-cutover evidence checklist

- [ ] Azure staging `/api/v1/health/ready` reports the expected schema head.
- [ ] `GET /api/v1/health/corpus` reports non-zero approved sources/documents
      (or the empty-corpus state is explicitly accepted for the release).
- [ ] Retrieval-requiring QA returns a valid answer/abstention, not 503.
- [ ] `QA_TRACE_ENABLED` is on and a reviewer can fetch `/api/v1/qa/runs/{id}`.
- [ ] Backfill scripts run idempotently; embeddings count matches passages.
- [ ] `RETRIEVAL_MODE=fts` baseline is recorded before enabling hybrid.
- [ ] Backup restore rehearsal passed; rollback image and Render fallback are
      assigned.
- [ ] No production writes were made during the rehearsal.
