# Production release runbook: migrations, recovery and hosting checks

Status: **prepared, not executed.** Every step that touches production requires the owner's explicit authorisation at the time it is run. Nothing in this document has been run against production.

> **2026-12-17 update.** The live API is served from **Render**; **Azure** is the
> decided target (see [AZURE_MIGRATION.md](AZURE_MIGRATION.md) and
> [ADR-001-EVIDENCE-INTELLIGENCE.md](ADR-001-EVIDENCE-INTELLIGENCE.md)). The
> Railway references below describe the historical deployment path and must be
> mapped to the actual host before execution; the migration/recovery rules are
> host-independent. The schema path is now
> `0001 → 0002 → 0003 → 0004 → 0005`; `0005` requires the PostgreSQL `vector`
> extension (`pgvector`). Readiness checks the exact head revision.

## 0. Preconditions

- The release commit has passed CI on its pull request. Merging to `main` deploys automatically (Railway backend, Vercel frontend), so **pause automatic deploys first** (section 6) and merge only when the steps below are complete.
- A named operator owns the window, and a second person reviews each production command before it runs.
- Run the read-only preflight first (`backend/scripts/production_preflight.py --expected-commit <sha>`); any `FAIL`
  (stale API, readiness, dev-auth, CORS, zoom-locked shell) is a stop signal.
- Gemini/JEV credentials in the production environment are confirmed current, and any exposed key is revoked.

## 1. Establish the actual production schema state (read-only)

Do **not** assume the production revision. Run these against production with a read-only role:

```sql
SELECT to_regclass('public.alembic_version') AS version_table;
SELECT version_num FROM alembic_version;            -- only if the table exists
SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1;
SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY 1;   -- approximate row counts
```

Decide the path from the result:

| Observed state | Path |
|---|---|
| No `alembic_version` table and no application tables | Fresh database: rehearse `alembic upgrade head` on an empty copy, then apply |
| `alembic_version` = `0001_initial` | Standard path: rehearse `0001 → 0002 → 0003 → 0004 → 0005` on a restored copy (sections 2–4) |
| `alembic_version` = `0002_document_supersession` | Rehearse `0002 → 0003 → 0004 → 0005`. 0003 checks the 0002 table shape first and aborts on a mismatch |
| `alembic_version` = `0003_temporal_evidence` or `0004_evidence_intelligence` | Rehearse the remaining additive migrations; `0005` requires pgvector |
| Application tables exist but `alembic_version` is absent | **Stop.** Dump the schema and diff it against `backend/migrations/0001_initial.sql`. Run `alembic stamp` only if the diff shows the schemas are identical, and only with approval |
| Any other revision, or a revision unknown to this repository | **Stop.** Production was migrated from another branch. Investigate before any change |

Record the observed state in the release record.

## 2. Back up production

`0003_temporal_evidence` has no ordinary downgrade: its `downgrade()` raises on purpose. **A verified backup is the only rollback path, so this step is mandatory.**

```bash
# Custom format, run from a trusted host; credentials come from the environment, never the command line
pg_dump --format=custom --no-owner --no-privileges --file=infotrust-pre-release-$(date -u +%Y%m%dT%H%M%SZ).dump "$PROD_DATABASE_URL"
sha256sum infotrust-pre-release-*.dump > infotrust-pre-release.sha256
```

- Store the dump encrypted, in access-controlled storage, never in the repository (`*.dump` is git-ignored). It contains personal data (users, submissions).
- Record its size, checksum, start and end times, and the operator.

## 3. Restore rehearsal in an isolated database

```bash
createdb infotrust_rehearsal                       # isolated instance with no production network access
pg_restore --no-owner --no-privileges --dbname=infotrust_rehearsal infotrust-pre-release-*.dump
```

Verify the restore before going further:

- `sha256sum -c infotrust-pre-release.sha256` passes.
- The table list and `alembic_version` match section 1.
- Row counts per table match the production counts recorded in section 1 (exact counts: `SELECT count(*) …` per table).

A backup that has not been restored successfully is not a backup.

## 4. Migration rehearsal against the restored copy

```bash
cd backend
DATABASE_URL=<rehearsal URL> alembic upgrade head --sql > rehearsal-upgrade.sql   # review the exact DDL
DATABASE_URL=<rehearsal URL> alembic upgrade head
DATABASE_URL=<rehearsal URL> alembic current     # expect 0005_retrieval_v2 (head)
```

Schema and data integrity checks on the rehearsal database:

- Row counts per table are unchanged from section 3.
- New columns exist with the expected defaults: `documents.replacement_only = false` and `document_supersessions.legacy_hold = true` for pre-existing rows.
- 0004 checks: `sources.publisher_owner`, `sources.independence_group` and related fields exist; `documents.original_document_id`/`is_syndicated` exist; `retrieval_runs` and `retrieval_candidates` tables exist.
- 0005 checks: the `vector` extension is enabled; `document_passages` exists with `embedding vector(1024)` and the HNSW index; `alembic_version` is `0005_retrieval_v2`.
- Constraints validated without error. Triggers `guard_document_edge`, `retain_document_edge` and `protect_reviewed_version` exist.
- `pg_dump --schema-only` of the rehearsal database matches a fresh `alembic upgrade head` on an empty database, apart from data-dependent objects.
- Lock impact: 0003 builds a GIN full-text index on `documents` without `CONCURRENTLY`, so writes to `documents` block during the build. Measure the duration on the rehearsal copy and schedule the window accordingly.

Application compatibility on the rehearsal database:

- Start the release image against the rehearsal database with production-equivalent settings (`APP_ENV=production`, real JWKS issuer, `AI_MOCK_MODE=false`).
- `/api/v1/health/live` returns 200 and reports the deployed commit; `/api/v1/health/ready` returns 200 only when the
  database is reachable **and** `alembic_version` exists (an unmigrated schema now returns 503).
- The reviewer queue, published report read, submission result and public feed endpoints respond correctly. Unauthenticated reviewer actions return 401.
- The backend test suite's PostgreSQL acceptance tests pass against an equivalent disposable database.

Abort the release if any check fails.

## 5. Production apply and recovery

Apply in a maintenance window, after sections 1–4 pass:

1. Pause writes. Either put the API into maintenance, or scale workers to zero and stop the API.
2. Take a **final** backup (section 2), because the section-2 dump is now stale.
3. Run `alembic upgrade head` once, from a single process. Keep `RUN_DB_MIGRATIONS` unset on every other instance to avoid concurrent migration runs.
4. Deploy the release image and run the section-4 compatibility checks against production.
5. Resume traffic and workers.

Recovery:

- **Code fault, schema fine:** redeploy the previous image. The new columns are additive and nullable or defaulted, so earlier code ignores them.
- **Migration failed part-way:** `migrations/env.py` runs the whole `upgrade head` invocation in a single transaction (`transaction_per_migration` is not set), and PostgreSQL DDL is transactional, so a failure should leave the database at its starting revision. Confirm with `alembic current` and the section-1 queries before deciding to fix forward or restore.
- **Data or schema must be rolled back:** stop the application, restore the final backup into a new database, verify it with the section-3 checks, repoint `DATABASE_URL`, and redeploy the previous image. Rolling back code alone **cannot** undo 0003.
- Record every recovery action and its outcome.

## 6. Pausing automatic production deploys (owner action)

- **Railway:** service → *Settings* → *Source*: disconnect the repository, or change the trigger branch. Optionally enable waiting for CI so failing builds do not deploy.
- **Vercel:** project → *Settings* → *Git*: set the Ignored Build Step to `exit 0`, or change the production branch.
- **Render** (if services exist): set *Auto-Deploy* to off per service, or set `autoDeploy: false` in `render.yaml`.

Re-enable each after the release. None of these change the database.

## 7. Railway deployment checklist

GitHub records **no successful Railway deployment of this repository**. CI builds the same image (`docker build -f backend/Dockerfile .`) successfully, so check the Railway-side configuration:

| Area | What the repository expects |
|---|---|
| Build context | **Repository root.** The Dockerfile copies `blockchain/` and `backend/...`, so a service root directory of `backend/` cannot build |
| Builder | Dockerfile at `backend/Dockerfile` (for example through `RAILWAY_DOCKERFILE_PATH`). The repository root has no `Dockerfile` and no language manifest, so auto-detection has nothing to build |
| Port | The container listens on **8000** and does not read `$PORT`. Set the service's target port to 8000, or change the start command to `--port ${PORT:-8000}` |
| Health check | `/api/v1/health/live` (liveness; 200 without database). `/api/v1/health/ready` returns 503 until PostgreSQL and Redis are reachable |
| Required variables | `APP_ENV=production`, `DATABASE_URL`, `REDIS_URL`, `JWT_JWKS_URL` **and** `JWT_ISSUER` (without them the API exits at import: *"JWT_JWKS_URL is required when development authentication is disabled"*), `ENABLE_DEV_AUTH=false`, `GEMINI_API_KEY`, storage settings, and blockchain RPC/chain/contract |
| Migrations | Run only when `RUN_DB_MIGRATIONS=true`. `alembic upgrade head` failing (for example an unreachable `DATABASE_URL`) exits the container |
| Workers | Celery default/crawl/media workers are separate services using `celery -A app.workers.celery_app:celery_app worker -Q …`. They need the same variables |
