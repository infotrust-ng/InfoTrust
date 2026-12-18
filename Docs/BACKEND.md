# BACKEND.md

## Backend Engineering Specification

**Project:** Electoral Information, Verification and Early-Warning
Platform\
**Audience:** Backend Engineer\
**Status:** MVP implementation handoff\
**Last updated:** 11 November 2026

------------------------------------------------------------------------

## 1. Purpose and ownership

This document is the backend engineer's implementation guide and
integration contract with the frontend, AI and blockchain workstreams.

The backend must reliably move information through this chain:

**Approved source → fetch record → document → claim → evidence →
assessment → human review → versioned report → notification / integrity
proof.**

Backend responsibilities:

1.  Maintain the approved public-source registry.
2.  Safely fetch public content and detect meaningful changes.
3.  Accept user-submitted URLs, text and supported media.
4.  Extract, normalise and store content with provenance.
5.  Queue claim triage, evidence retrieval and AI-assisted assessment.
6.  Store assessments, review decisions, report versions and audit
    events.
7.  Publish approved reports and corrections.
8.  Deliver notifications and provide reliable sync APIs.
9.  Integrate with Gemini, JEV and the blockchain workstream through
    stable contracts.
10. Provide security, observability, testing and operational controls.

### Product principles

-   Nonpartisan and public-interest focused.
-   Discovery is not verification.
-   Scraped pages, uploaded files and model outputs are untrusted
    inputs.
-   `UNVERIFIED`, `INSUFFICIENT_EVIDENCE` and `REVIEW_REQUIRED` are
    valid outcomes.
-   AI output alone must never become a public truth label.
-   Corrections create new report versions. Never silently overwrite a
    published assessment.
-   Do not claim official election results or predict winners.
-   Server-side monitoring can continue while a user's device is
    offline, if backend services and upstream connectivity are
    available.
-   The agreed client offline target is **30 minutes for the app shell
    and previously synchronised public information**. Fresh verification
    and alerts are not guaranteed while the client is disconnected.

### Ownership boundaries

  -----------------------------------------------------------------------
  Workstream              Owner                   Backend engineer's
                                                  responsibility
  ----------------------- ----------------------- -----------------------
  API, database, auth,    Backend engineer        Implement and maintain
  queues, source registry                         

  Crawler integration     Backend engineer        Build and operate

  Gemini, JEV, prompts    AI engineer             Integrate through
  and model evaluation                            agreed typed contracts

  PWA and user interface  Frontend engineer       Publish stable APIs and
                                                  sync semantics

  Smart contracts and     Blockchain engineer     Emit canonical report
  chain operations                                integrity events

  Security,               Shared                  Meet backend
  accessibility, testing                          requirements and
  and demo readiness                              collaborate
  -----------------------------------------------------------------------

Do not independently invent AI labels, prompts, smart-contract behaviour
or frontend workflows. Agree on contracts with the responsible owner.

------------------------------------------------------------------------

## 2. Technology stack

  -----------------------------------------------------------------------
  Layer                   Technology              Purpose
  ----------------------- ----------------------- -----------------------
  Main language           Python                  Backend, orchestration
                                                  and crawler ecosystem

  API                     FastAPI                 HTTP API and OpenAPI

  Validation              Pydantic                Request, response and
                                                  settings schemas

  ORM                     SQLAlchemy 2.x          Database access

  Migrations              Alembic                 Versioned schema
                                                  changes

  Database                PostgreSQL              System of record

  Queue / broker          Redis                   Queue transport,
                                                  caching and
                                                  coordination

  Background jobs         Celery                  Scheduled and
                                                  asynchronous work

  Crawling                Scrapy                  Concurrent crawling of
                                                  approved public sources

  Browser rendering       Playwright, only where  Sites that genuinely
                          needed                  require browser
                                                  rendering

  Object storage          Private S3-compatible   Uploaded media and
                          storage                 extracted artefacts

  HTTP client             httpx                   External service calls

  Testing                 pytest                  Unit, integration, API
                                                  and security tests

  Logging                 Structured JSON         Operational events

  Metrics                 Prometheus-compatible   Latency, throughput and
                          metrics or hosted       queue monitoring
                          equivalent              

  Deployment              Containers              Reproducible API and
                                                  worker processes
  -----------------------------------------------------------------------

### Rust's role

Rust is included in the planned stack as an **optional, isolated
performance worker**, not as a replacement for FastAPI, Python
orchestration or Scrapy.

Potential candidates after benchmarking:

-   High-throughput hashing and fingerprinting.
-   CPU-intensive parsing or normalisation.
-   Large-scale deduplication.
-   Specialised binary or media metadata processing.

Do not rewrite the API or crawler in Rust merely to use another
language. First implement and measure the Python version. Record
baseline throughput, p50/p95 latency, CPU and memory. Introduce Rust
only when a measured bottleneck justifies the extra runtime and
maintenance cost.

If introduced, Rust communicates through a versioned queue message or
internal service contract. Python remains the orchestrator and system of
record. Prefer returning results to Python for validation and
persistence.

### Initial deployment shape

Start with a modular monolith and separately deployed workers. Do not
begin with microservices.

``` text
PWA / Frontend
      |
      v
FastAPI
  |       |             |
  v       v             v
Postgres Redis      Object Storage
          |
          v
      Celery workers
       |   |   |   |
       |   |   |   +-- Notifications
       |   |   +------ Gemini / JEV orchestration
       |   +---------- Extraction / media processing
       +-------------- Scrapy crawl jobs

Optional Rust worker: isolated, benchmark-gated
Blockchain integration: consumes report integrity events
```

Recommended processes:

-   `api`
-   `worker-crawl`
-   `worker-default`
-   `worker-media`
-   `scheduler`
-   Optional `rust-worker` after profiling

Never run long crawls, media parsing or model calls inside ordinary API
request handlers.

------------------------------------------------------------------------

## 3. Repository structure

Use a clear separation of concerns. Names may change, but preserve the
boundaries.

``` text
backend/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── dependencies.py
│   │   ├── router.py
│   │   └── v1/
│   │       ├── health.py
│   │       ├── auth.py
│   │       ├── sources.py
│   │       ├── submissions.py
│   │       ├── reports.py
│   │       ├── feed.py
│   │       ├── notifications.py
│   │       ├── preferences.py
│   │       └── review.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── permissions.py
│   │   ├── logging.py
│   │   ├── errors.py
│   │   └── rate_limits.py
│   ├── db/
│   │   ├── base.py
│   │   ├── session.py
│   │   └── models/
│   ├── schemas/
│   ├── services/
│   │   ├── source_registry.py
│   │   ├── fetcher.py
│   │   ├── extraction.py
│   │   ├── normalisation.py
│   │   ├── deduplication.py
│   │   ├── claim_pipeline.py
│   │   ├── evidence.py
│   │   ├── assessment.py
│   │   ├── report_publication.py
│   │   ├── notification.py
│   │   ├── storage.py
│   │   └── integrity.py
│   ├── integrations/
│   │   ├── gemini/
│   │   ├── jev/
│   │   └── blockchain/
│   ├── workers/
│   │   ├── celery_app.py
│   │   ├── crawl_tasks.py
│   │   ├── extraction_tasks.py
│   │   ├── assessment_tasks.py
│   │   ├── notification_tasks.py
│   │   └── maintenance_tasks.py
│   └── utils/
├── crawler/
│   ├── settings.py
│   ├── pipelines.py
│   ├── middlewares.py
│   └── spiders/
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── api/
│   ├── security/
│   └── fixtures/
├── scripts/
├── docs/
├── .env.example
├── alembic.ini
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
└── README.md
```

Rules:

-   Route handlers stay thin. Business logic belongs in services.
-   Workers call services instead of duplicating business rules.
-   Provider integrations sit behind adapters.
-   Database models and API schemas are separate. Never expose ORM
    objects directly.
-   External calls need timeouts, bounded retries and classified errors.
-   Store timestamps in UTC; convert for display at the client.

------------------------------------------------------------------------

## 4. Database and domain model

PostgreSQL is the system of record. Use UUID primary keys unless a table
has a justified alternative. Use `created_at` and `updated_at`
consistently. Add indexes for common filters and joins.

### 4.1 Required entities

#### `users`

-   `id`
-   `external_subject` or email, depending on auth provider
-   `display_name` (optional)
-   `role`
-   `status`
-   `created_at`, `updated_at`, `last_seen_at`

Never store plaintext passwords. If using managed authentication, store
the provider subject and minimum required profile data.

#### `sources`

Approved public sources that the crawler may monitor.

-   `id`, `name`, `base_url`, `publisher`
-   `source_type`: `official`, `media`, `civil_society`, `other`
-   `jurisdiction`
-   `allowed_domains`, optional `allowed_paths`
-   `crawl_method`: `rss`, `sitemap`, `api`, `http`, `browser`
-   `robots_policy_checked_at`, `terms_reviewed_at`
-   `rate_limit_per_minute`, `crawl_interval_seconds`, `priority`
-   `is_enabled`
-   `last_crawled_at`, `last_success_at`, `last_error_code`
-   `created_at`, `updated_at`

Only authorised administrators can add or enable sources. Maintain an
approval record.

#### `source_fetches`

One row per fetch attempt.

-   `id`, `source_id`
-   `requested_url`, `final_url`
-   `http_status`, `content_type`
-   `etag`, `last_modified_header`, `content_hash`
-   `fetched_at`, `duration_ms`
-   `result_status`, `error_code`, sanitised `error_message`

Do not log credentials or sensitive request headers.

#### `documents`

Normalised representation of fetched or submitted material.

-   `id`
-   `source_id` nullable
-   `submission_id` nullable
-   `canonical_url` nullable
-   `title`, `publisher`, `published_at`
-   `retrieved_at`, `language`, `content_type`
-   `text_content` or private object reference
-   `content_hash`, `normalisation_version`
-   `is_public`
-   `created_at`

Large media belongs in private object storage, not database byte columns
by default.

#### `submissions`

-   `id`, `user_id`
-   `submission_type`: `url`, `text`, `image`, `video`, `audio`,
    `document`
-   `original_url`, nullable
-   `object_key`, nullable
-   `text_input`, nullable
-   `status`
-   `idempotency_key`
-   `consent_version`
-   `created_at`, `updated_at`, `completed_at`

#### `claims`

A document can contain multiple claims.

-   `id`, `document_id`, optional `submission_id`
-   `claim_text`, `claim_language`, `normalised_claim`
-   `claim_hash`
-   `topic`, optional `location_scope`
-   `time_sensitivity`, `impact_level`
-   `extraction_method`
-   `created_at`

#### `claim_clusters`

Groups likely duplicate or substantially similar claims.

-   `id`, `cluster_key`
-   `representative_claim_id`
-   `status`
-   `first_seen_at`, `last_seen_at`
-   `occurrence_count`

Similarity is a candidate relationship, not proof that claims are
identical.

#### `evidence_items`

-   `id`, `claim_id`, optional `document_id`
-   `url`, `publisher`, `source_type`
-   `published_at`, `retrieved_at`
-   `relevant_excerpt`
-   `evidence_direction`: `supports`, `contradicts`, `context`,
    `unknown`
-   optional `relevance_score`
-   `content_hash`, `created_at`

Preserve source URL, retrieval time and relevant context. A
model-generated citation is not evidence until the source has actually
been retrieved and checked.

#### `assessments`

Versioned assessment of a claim.

-   `id`, `claim_id`, `version`
-   `label`, optional `confidence`
-   `summary`, `reasoning_summary`, `uncertainty`
-   `evidence_coverage`
-   `model_provider`, `model_name`, `model_version`
-   `prompt_version`, optional `jev_version`
-   `status`: `draft`, `review_required`, `approved`, `rejected`,
    `published`
-   optional `reviewer_id`, `reviewed_at`
-   `created_at`

Keep model confidence, evidence coverage and reviewer decision separate.

#### `reports`

-   `id`, `claim_id`
-   `current_assessment_id`
-   `visibility`: `public`, `internal`, `restricted`
-   `publication_status`
-   `published_at`, `created_at`, `updated_at`

#### `report_versions`

Immutable public report versions.

-   `id`, `report_id`, `version_number`
-   `assessment_id`
-   `public_payload_json`
-   `canonical_hash`
-   `change_reason`
-   `published_by`, `published_at`

Never edit a published version's content. Corrections create a new
version.

#### `audit_events`

Append-only record of important actions.

-   `id`
-   `actor_type`, optional `actor_id`
-   `event_type`
-   `entity_type`, `entity_id`
-   `correlation_id`
-   `event_payload_json`
-   `created_at`

Never put secrets, tokens or unnecessary personal data in audit
payloads.

#### `notification_subscriptions`

-   `id`, `user_id`
-   `topic`, optional `location_scope`
-   `channel`, `is_enabled`
-   `created_at`, `updated_at`

#### `notification_deliveries`

-   `id`, `user_id`, `report_id`, `channel`
-   `status`, optional `provider_message_id`
-   `attempt_count`, `last_error_code`
-   `created_at`, `sent_at`

#### `outbox_events`

-   `id`, `event_type`
-   `aggregate_type`, `aggregate_id`
-   `payload_json`
-   `created_at`, `published_at`
-   `attempt_count`, `last_error`

Use a transactional outbox so a committed report cannot lose its
notification or integrity event between the database commit and queue
publication.

### 4.2 Relationships

``` text
Source -> SourceFetch -> Document -> Claim
                                  |      |
                                  |      +-> ClaimCluster
                                  |      +-> EvidenceItem
                                  |      +-> Assessment (versioned)
                                  |              |
                                  |              v
                                  |            Report -> ReportVersion
                                  |                         |
                                  |                         v
                                  |                     OutboxEvent
                                  |                      /       \
                                  |               Notification  Blockchain
User -> Submission ----------------+
User -> NotificationSubscription -> NotificationDelivery
```

### 4.3 Database rules

-   Use foreign keys and deliberate `ON DELETE` behaviour.
-   Use soft deletion where auditability requires it.
-   Define retention and deletion policies for personal data and media.
-   Index timestamps, foreign keys, statuses, source IDs, claim hashes
    and feed filters.
-   Start with PostgreSQL full-text search. Add `pgvector` only when
    semantic retrieval is implemented and evaluated.
-   Use transactions for publication, version creation and outbox
    insertion.
-   Use Alembic migrations. Never make undocumented production schema
    edits.

------------------------------------------------------------------------

## 5. Core workflows

### 5.1 Source monitoring

``` text
Scheduler
  -> enabled source registry
  -> source priority and domain limits
  -> RSS / API / sitemap / permitted page fetch
  -> validate response and final URL
  -> compare ETag / Last-Modified / content hash
  -> no meaningful change: record fetch result
  -> meaningful change: store permitted artefact
  -> extract and normalise text
  -> create document observation
  -> extract candidate claims
  -> deduplicate / cluster
  -> queue assessment
```

Requirements:

-   Prefer official APIs, RSS/Atom, sitemaps and public exports over
    full-site crawling.
-   Respect published rules, robots policy and rate limits. Robots
    policy is not legal permission by itself.
-   Set per-domain concurrency caps and global limits.
-   Use conditional requests where supported.
-   Apply exponential backoff with jitter for transient errors.
-   Treat HTTP `429` and `503` as signals to slow down.
-   Never bypass CAPTCHAs, logins, paywalls or technical access
    controls.
-   Record fetch failures without repeatedly flooding a source.
-   Canonicalise URLs carefully. Remove known tracking parameters but
    preserve parameters that identify the actual resource.
-   Keep raw observations distinct from normalised documents.

### 5.2 Claim triage and assessment

``` text
Candidate claim
  -> validate fields
  -> language identification / translation
  -> relevance and urgency triage
  -> duplicate cluster lookup
  -> retrieve evidence from approved sources
  -> JEV typed decision (the only judge; Gemini does not judge)
  -> deterministic policy checks
  -> human review when required
  -> reviewer approval
  -> immutable report version
  -> audit + outbox event
  -> notification / blockchain workers
```

Controls:

-   Triage is not verification.
-   Gemini and JEV are decision-support components, not truth
    authorities.
-   Every assessment references the evidence items used.
-   Missing, conflicting or stale evidence must be reflected in
    uncertainty.
-   High-impact claims require human review.
-   Require review for polling dates, locations, eligibility, voting
    procedures, security incidents, violence, named individuals, serious
    allegations, official results, conflicting primary sources and
    low-confidence language interpretation.
-   Reviewers must inspect source material, evidence, model output and
    prior report versions.

### 5.3 User submission

1.  Authenticate the user, or apply the explicitly approved
    anonymous-submission policy.
2.  Validate request size, type and idempotency key.
3.  For URLs, apply SSRF-safe validation before fetching.
4.  For files, inspect actual file type, size and content signature.
5.  Store accepted files in private object storage with generated object
    keys.
6.  Create submission row and queue processing.
7.  Return `202 Accepted`, a submission ID and status URL.
8.  Process extraction and assessment asynchronously.
9.  Update status and expose it through the status endpoint.
10. Keep the submission private unless a reviewer approves publication.

A submitted item is not public simply because processing has finished.

### 5.4 Controlled report publication

Within one database transaction:

1.  Check reviewer permission.
2.  Check assessment state and mandatory evidence.
3.  Allocate the next version number.
4.  Build the canonical public payload.
5.  Calculate SHA-256 over canonical bytes.
6.  Insert immutable `report_versions` row.
7.  Update the report's current published-version pointer.
8.  Insert audit event.
9.  Insert outbox events for notifications and blockchain anchoring.

Commit. Workers process outbox events after commit.

Blockchain failure must not silently erase or invalidate the report. If
policy permits publication while anchoring is pending, expose the
integrity status as pending. Never imply anchoring has succeeded before
confirmation.

### 5.5 Notifications

-   Notify only users whose preferences match the published report.
-   Deduplicate by user, report version and channel.
-   Rate-limit repeated notifications for the same claim cluster.
-   Retry with bounds and record terminal failure.
-   Do not include sensitive submission content in notification
    previews.
-   Provide opt-out controls.
-   Do not build partisan profiles or political persuasion segments.

------------------------------------------------------------------------

## 6. API contract

Use `/api/v1`. Return JSON consistently. Publish OpenAPI and keep it
aligned with implementation.

### 6.1 Response conventions

Success:

``` json
{
  "data": {},
  "request_id": "uuid"
}
```

Accepted asynchronous job:

``` json
{
  "data": {
    "id": "uuid",
    "status": "queued",
    "status_url": "/api/v1/submissions/uuid"
  },
  "request_id": "uuid"
}
```

Error:

``` json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The request could not be accepted.",
    "details": []
  },
  "request_id": "uuid"
}
```

Never expose stack traces, SQL errors, secrets or internal hostnames.

### 6.2 Proposed MVP endpoints

  ---------------------------------------------------------------------------------------------------------
  Method            Endpoint                                     Purpose                  Access
  ----------------- -------------------------------------------- ------------------------ -----------------
  GET               `/api/v1/health/live`                        Process liveness         Public

  GET               `/api/v1/health/ready`                       Dependency readiness     Internal/ops

  GET               `/api/v1/feed`                               Published updates        Public

  GET               `/api/v1/reports/{id}`                       Current public report    Public if
                                                                                          published

  GET               `/api/v1/reports/{id}/versions`              Version history          Public if
                                                                                          published

  POST              `/api/v1/submissions`                        Submit URL, text or      Authenticated or
                                                                 media                    approved
                                                                                          anonymous policy

  GET               `/api/v1/submissions/{id}`                   Submission status        Owner/reviewer

  GET               `/api/v1/submissions/{id}/result`            Submission outcome       Owner/reviewer

  GET               `/api/v1/sources`                            Public source directory, Public
                                                                 if exposed               

  POST              `/api/v1/admin/sources`                      Register source          Admin

  PATCH             `/api/v1/admin/sources/{id}`                 Update source            Admin

  POST              `/api/v1/admin/sources/{id}/crawl`           Trigger controlled crawl Admin

  GET               `/api/v1/review/queue`                       Pending review           Reviewer

  GET               `/api/v1/review/claims/{id}`                 Claim and evidence       Reviewer
                                                                 detail                   

  POST              `/api/v1/review/assessments/{id}/decision`   Approve/reject/request   Reviewer
                                                                 changes                  

  POST              `/api/v1/reports/{id}/publish`               Publish approved report  Reviewer with
                                                                                          permission

  GET               `/api/v1/notifications`                      User notification        Owner
                                                                 history                  

  PUT               `/api/v1/preferences/notifications`          Update preferences       Owner
  ---------------------------------------------------------------------------------------------------------

These are proposed contracts. Confirm exact paths and payloads with the
frontend engineer before freezing them. Do not build endpoints that the
MVP does not need.

### 6.3 Feed parameters

`GET /api/v1/feed`

Suggested query parameters:

-   `cursor`: opaque pagination cursor.
-   `limit`: default 20, maximum 50.
-   `topic`: controlled topic filter.
-   `location`: supported location scope.
-   `updated_since`: ISO-8601 timestamp.
-   `language`: only when a translation exists.

Use cursor pagination for frequently changing feeds.

### 6.4 Submission examples

Text:

``` json
{
  "type": "text",
  "text": "The claim being checked...",
  "language": "en",
  "idempotency_key": "client-generated-unique-value"
}
```

URL:

``` json
{
  "type": "url",
  "url": "https://example.org/public-page",
  "idempotency_key": "client-generated-unique-value"
}
```

For large files, prefer presigned private uploads and a completion
endpoint that verifies the uploaded object and expected metadata.

### 6.5 Submission state machine

Allowed statuses:

-   `received`
-   `validating`
-   `rejected`
-   `queued`
-   `processing`
-   `awaiting_review`
-   `completed`
-   `failed`

Define and test allowed transitions. A retry must not create a second
logical submission.

### 6.6 Public report payload

Include:

-   `report_id`, `version`
-   `claim`, `label`, `summary`, `context`
-   `evidence[]`
-   `uncertainty`
-   `published_at`, `last_checked_at`
-   `review_status`
-   prior-version/correction reference where relevant
-   `integrity.status`, `integrity.hash`, optional proof reference

Do not expose private reviewer notes, personal data, restricted source
material or hidden model chain-of-thought. Publish concise
evidence-grounded explanations.

------------------------------------------------------------------------

## 7. Verification labels and publication controls

Validate labels against this fixed vocabulary:

  -----------------------------------------------------------------------
  Label                               Meaning
  ----------------------------------- -----------------------------------
  `SUPPORTED`                         Available evidence supports the
                                      material claim

  `CONTRADICTED`                      Reliable evidence conflicts with
                                      the material claim

  `PARTIALLY_SUPPORTED`               Some material elements are
                                      supported, others are not

  `MISLEADING_CONTEXT`                Content may be genuine but is
                                      presented in materially misleading
                                      context

  `OUTDATED`                          Information was once accurate or
                                      relevant but is no longer current

  `UNVERIFIED`                        Available evidence does not
                                      establish whether the claim is true

  `INSUFFICIENT_EVIDENCE`             Evidence coverage is inadequate for
                                      responsible assessment

  `REVIEW_REQUIRED`                   Human review is required before a
                                      final public assessment
  -----------------------------------------------------------------------

The label alone is insufficient. Store evidence, dates, uncertainty and
review status.

The backend must not present AI-generated assessments as official INEC
determinations or official election results.

------------------------------------------------------------------------

## 8. Crawler safety and source governance

### 8.1 Source approval

Each monitored source needs:

-   Named publisher and source owner.
-   Documented reason for inclusion.
-   Source category and jurisdiction.
-   Approved domains and, where practical, paths.
-   Fetch method.
-   Rate limit and schedule.
-   Terms/access review date.
-   Enabled/disabled state and audit history.

Do not crawl private messaging groups, private accounts, paywalled
content, authenticated systems without permission or systems where
access controls must be bypassed.

### 8.2 SSRF protection

Server-side URL fetching is a high-risk security boundary.

1.  Allow only `http` and `https`.
2.  Reject credentials embedded in URLs.
3.  Reject localhost, private, loopback, link-local, multicast, reserved
    and metadata-service IP ranges.
4.  Resolve DNS and validate all returned addresses.
5.  Revalidate after redirects and DNS changes.
6.  Restrict redirect count.
7.  Restrict ports to an explicit allowlist.
8.  Apply connection, read and total timeouts.
9.  Enforce response size limits while streaming.
10. Use outbound network controls where available.
11. Do not trust a hostname merely because its first DNS result was
    public.
12. Return safe error codes without exposing internal network details.

A syntactically valid URL can resolve to a prohibited address. Validate
the actual destination at connection time.

### 8.3 Crawl scheduling

-   Per-domain concurrency and delay.
-   Global concurrency cap.
-   Priority queues for time-sensitive approved sources.
-   RSS/API/sitemap-first discovery.
-   Conditional HTTP requests.
-   Content hashes and duplicate suppression.
-   Exponential backoff with jitter.
-   Circuit breaker for repeatedly failing sources.
-   Source-specific schedules.
-   Queue age monitoring.
-   Maximum retries and dead-letter state.

Do not maximise requests per second while ignoring publisher limits.

### 8.4 Playwright

Use only when browser rendering is genuinely necessary.

-   Run in isolated workers.
-   Set navigation and execution timeouts.
-   Block unnecessary third-party resources where safe.
-   Restrict downloads and file writes.
-   Never execute untrusted downloaded files.
-   Apply the same URL and redirect checks.
-   Keep browser concurrency low and measured.

------------------------------------------------------------------------

## 9. Gemini and JEV integration

The AI engineer owns model selection, prompts, evaluation and
model-specific interpretation. The backend owns orchestration,
persistence, timeouts, retries and access controls.

### 9.1 Gemini

Potential uses:

-   Language identification and translation.
-   Multilingual claim extraction.
-   Supported image, audio and video interpretation.
-   Evidence-grounded summaries.
-   Structured extraction into validated schemas.

Backend requirements:

-   Wrap calls in a provider adapter.
-   Keep API keys in secrets management, never frontend code.
-   Apply timeouts and bounded retries.
-   Record provider, model and prompt version.
-   Validate structured output with Pydantic.
-   Verify generated citations by retrieving the actual source.
-   Never let model output write directly to public reports.
-   Track usage, latency, errors and cost.

### 9.2 JEV

JEV (TypeSafe AI) is a focused decision component. It is not the
crawler, search engine, evidence store or truth authority.

Potential bounded uses, subject to evaluation:

-   Relevance classification.
-   Urgency prioritisation.
-   Duplicate-candidate triage.
-   Routing to human review.
-   Typed decisions over supplied context.

Backend requirements:

-   Supply minimum necessary context and focused questions.
-   Validate returned decisions against a defined schema.
-   Record JEV version and correlation ID where available.
-   Use timeouts and fallback states.
-   Never allow JEV to invent evidence or independently establish truth.
-   Do not block source ingestion if JEV is unavailable.
-   Benchmark JEV on the team's Nigerian electoral-information
    evaluation set before relying on it.

### 9.3 Provider-neutral contract

Agree on the final contract with the AI engineer. An initial shape could
be:

``` python
class ClaimAssessmentInput(BaseModel):
    claim_id: UUID
    claim_text: str
    language: str | None
    context_documents: list[EvidenceContext]
    task: Literal["extract", "summarise", "triage", "assess"]

class ClaimAssessmentOutput(BaseModel):
    decision: str
    summary: str | None
    uncertainty: str | None
    evidence_ids: list[UUID]
    requires_human_review: bool
    provider: str
    model_version: str | None
    prompt_version: str
```

This is a starting example, not an approved final schema. Agree field
semantics before freezing it.

### 9.4 Failure behaviour

-   Timeout: mark retryable or `awaiting_review`, based on task
    criticality.
-   Invalid output: reject, log sanitised validation error and retry
    only within bounds.
-   Provider unavailable: continue ingestion and queue AI work.
-   No evidence: return `INSUFFICIENT_EVIDENCE` or `UNVERIFIED`.
-   Conflicting material evidence: route for human review.

------------------------------------------------------------------------

## 10. Rust worker contract

If profiling justifies Rust, isolate it. Good first candidates are
content fingerprinting, high-volume exact deduplication or CPU-intensive
parsing.

Before implementation, record:

-   Python baseline.
-   Input size and workload.
-   CPU and memory use.
-   Throughput and p50/p95 latency.
-   Expected improvement.
-   Added deployment and maintenance cost.

Example versioned message:

``` json
{
  "schema_version": 1,
  "job_id": "uuid",
  "task": "content_fingerprint",
  "input": {
    "document_id": "uuid",
    "content_object_key": "private/object/key"
  }
}
```

Rust must not have unrestricted database write access. Prefer returning
a result to Python for validation and persistence. Review any proposal
for direct database access explicitly.

------------------------------------------------------------------------

## 11. Offline and intermittent connectivity

The frontend PWA owns local caching and its offline outbox. The backend
must provide reliable sync semantics.

The agreed target is **30 minutes of disconnected client use** for app
shell and previously synchronised public content. It does not mean fresh
crawling, evidence retrieval, Gemini/JEV calls or new alerts work while
the client is offline.

Backend requirements:

-   Cursor-based incremental feed sync.
-   Stable IDs and report version numbers.
-   `last_checked_at` and publication timestamps.
-   Idempotent submission creation.
-   Safe retries without duplicate submissions.
-   Resumable or presigned uploads where practical.
-   Clear processing states.
-   Immutable report history.
-   Conflict-safe preference updates.

### Idempotency

Accept an `Idempotency-Key` header or equivalent request field. Scope
the key to user and operation.

-   Same key and same payload: return the original logical result.
-   Same key and different payload: return conflict.
-   Duplicate delivery: process only once logically.

A queued offline submission is not verified. The frontend must label it
as awaiting server processing.

### Feed sync

Support a request such as:

`GET /api/v1/feed?updated_since=<timestamp>&cursor=<opaque-cursor>`

A correction must be represented as a new version or update event.
Cached reports remain readable but must be marked stale when
appropriate.

------------------------------------------------------------------------

## 12. Security and privacy

Security is part of the definition of done.

### Authentication and authorisation

-   Use a maintained identity provider or reviewed authentication
    implementation.
-   Enforce permissions on every protected endpoint.
-   Apply least privilege to public users, reviewers, admins and service
    accounts.
-   Protect reviewer/admin routes server-side.
-   Rotate secrets and never commit `.env`.
-   Use secure cookie/token practices for the chosen architecture.
-   Rate-limit authentication, submissions, URL fetching and review
    actions.

### Untrusted content and prompt injection

Treat fetched pages, metadata, extracted text, PDFs, images and
submissions as hostile input.

-   Page instructions must never become system instructions.
-   Content must not change source registry, permissions, prompts or
    publication rules.
-   Keep trusted instructions separate from untrusted evidence.
-   Sanitise or encode content before display.
-   Do not execute scripts from fetched pages.
-   Preserve provenance for claims and evidence.

### File safety

-   Validate file signatures, not just extensions or client MIME.
-   Define maximum sizes and allowed types.
-   Stream uploads and enforce limits before buffering.
-   Limit archive expansion and decompression ratios.
-   Parse documents in restricted workers.
-   Scan files where feasible.
-   Store uploads privately.
-   Use short-lived signed URLs.
-   Apply retention and deletion policies.

### Personal data and abuse

-   Collect minimum necessary data.
-   Keep submissions private by default.
-   Avoid sensitive political preference collection.
-   Do not create partisan profiles or voter persuasion segments.
-   Never put personal data or raw media on-chain.
-   Rate-limit users and submissions.
-   Apply URL/file quotas and abuse escalation.
-   Do not let public users trigger unrestricted crawl jobs.

------------------------------------------------------------------------

## 13. Performance targets and observability

These are **provisional targets to test**, not claims of current
performance.

  ------------------------------------------------------------------------
  Measurement                     Provisional target How to measure
  --------------------- ---------------------------- ---------------------
  Cached public read                P95 below 500 ms Load test and
  API                                                production metrics

  High-priority source         Within 5 minutes when Source timestamp vs
  change detection             source/network permit fetch timestamp

  Initial triage after  Within 10 seconds, excluding Queue/worker
  fetch                        unavailable providers timestamps

  Ordinary text               Within 60 seconds when End-to-end trace
  evidence dossier              dependencies respond 

  Idempotent submission   One logical submission per Integration test
                                                 key 

  Client offline use            30 minutes of cached Device/network
                                    app/feed content interruption test
  ------------------------------------------------------------------------

Do not promise every claim will be verified within 60 seconds. External
availability, evidence conflicts, language complexity, model latency and
human review can extend processing time.

### Metrics

Instrument:

-   Crawl attempts and successes by source.
-   Crawl lag and pages fetched per minute by domain.
-   HTTP status distribution and changed-page yield.
-   Extraction duration and failure rate.
-   Claims per document and duplicate cluster rate.
-   Queue depth and oldest job age.
-   Worker throughput.
-   Gemini/JEV latency, errors and cost.
-   Evidence retrieval latency and evidence coverage.
-   Human review queue age.
-   Detection-to-publication time.
-   Notification latency and failure rate.
-   API p50/p95/p99.
-   Database connection pool use.
-   CPU, memory and storage.

Every request and background job needs a correlation ID. Avoid logging
personal data and secrets.

------------------------------------------------------------------------

## 14. Queue reliability and event design

Background tasks should be idempotent where possible, retry-safe,
bounded by time/resource limits and observable.

Do not retry forever. Configure retry count, backoff and jitter. Move
exhausted tasks to a failed/dead-letter state for inspection.

Suggested queues:

  Queue             Work                                    Priority
  ----------------- --------------------------------------- -------------
  `crawl_high`      Time-sensitive approved source checks   High
  `crawl_default`   Normal schedules                        Normal
  `extract`         Text/document extraction                Normal
  `media_process`   Audio/image/video processing            Controlled
  `claim_triage`    Relevance, urgency, duplicate triage    High/normal
  `evidence`        Evidence retrieval                      Normal
  `assessment`      Gemini/JEV orchestration                Normal
  `review_events`   Review and audit events                 High
  `notifications`   Delivery                                Normal
  `maintenance`     Cleanup and retention                   Low

Media jobs must not starve crawling or ordinary processing.

Use a transactional outbox for important events. Consumers must be
idempotent because messages may be delivered more than once.

Suggested events:

-   `source.document_changed`
-   `claim.created`
-   `claim.cluster_updated`
-   `assessment.completed`
-   `assessment.review_required`
-   `report.published`
-   `report.corrected`
-   `notification.requested`
-   `integrity.anchor_requested`
-   `integrity.anchor_confirmed`

------------------------------------------------------------------------

## 15. Blockchain integration

The blockchain engineer owns contracts and chain operations. Backend
responsibilities:

1.  Build canonical JSON for a report version.
2.  Agree canonicalisation rules and encoding with the blockchain
    engineer.
3.  Calculate SHA-256 over exact canonical bytes.
4.  Persist the hash with the immutable report version.
5.  Emit `integrity.anchor_requested` through the outbox.
6.  Receive transaction hash, chain ID, contract address, Merkle root
    and confirmation state.
7.  Expose proof metadata through the report API.

A hash proves that a record matches anchored content. It does not prove
the claim is true, source authentic or evidence sufficient.

Never put personal data, uploaded media or private submissions on-chain.

------------------------------------------------------------------------

## 16. Testing strategy

The backend is not complete because the server starts. Critical flows
and failure modes must be tested.

### Unit tests

-   Pydantic validation.
-   URL canonicalisation.
-   SSRF address and redirect checks.
-   Content hashing.
-   Duplicate detection.
-   Claim state transitions.
-   Label validation.
-   Permission rules.
-   Idempotency.
-   Report version numbering.
-   Canonical JSON hashing.
-   Retry classification.

### Integration tests

Use disposable PostgreSQL and Redis:

-   Source registration and scheduling.
-   Crawl persistence.
-   Extraction and claim creation.
-   Queue delivery and retry.
-   Submission processing.
-   Evidence and assessment persistence.
-   Reviewer decision flow.
-   Atomic publication and outbox insertion.
-   Notification deduplication.
-   Correction and version history.

### Security tests

-   SSRF attempts via localhost, private IP, IPv6, redirects and DNS
    changes.
-   Oversized/malicious uploads and MIME spoofing.
-   Archive/decompression bombs.
-   SQL injection.
-   Broken object-level authorisation.
-   Rate-limit bypass.
-   Prompt injection in crawled pages.
-   Secret leakage in logs and API errors.
-   Unauthorised source registration and crawl triggering.

### Load and resilience tests

-   Concurrent feed reads and submissions.
-   Queue backlog recovery.
-   Slow/unavailable Gemini and JEV.
-   Redis interruption.
-   Database connection exhaustion.
-   Source rate limiting and repeated 429 responses.
-   Worker restart mid-task.
-   Duplicate message delivery.
-   Object storage timeout.
-   Reconnect and idempotent submission retry.

### Endpoint definition of done

Every endpoint needs request/response schemas, server-side permissions,
validation, consistent errors, tests, OpenAPI documentation, appropriate
rate limits, logs/metrics and a documented frontend contract.

------------------------------------------------------------------------

## 17. Implementation sequence and exit criteria

Build vertical slices. Do not create every table and endpoint before
testing a complete flow.

### Phase 1: Foundation

-   FastAPI project and configuration.
-   PostgreSQL, SQLAlchemy and Alembic.
-   Redis and Celery.
-   Structured logging and request IDs.
-   Health/readiness endpoints.
-   CI checks, formatting, linting and pytest.
-   Initial user, source and audit tables.

**Exit:** API, database and workers run locally. Migrations work from an
empty database.

### Phase 2: Source registry and crawler

-   Source CRUD and admin permissions.
-   Source approval metadata and rate limits.
-   RSS/API/sitemap-first fetchers.
-   SSRF-safe URL validation.
-   Fetch history.
-   ETag, Last-Modified and content hashes.
-   Per-domain schedules and backoff.

**Exit:** A permitted test source can be fetched repeatedly without
duplicate documents when content has not changed.

### Phase 3: Extraction and claims

-   Document normalisation.
-   Claim extraction and provenance.
-   Deterministic duplicate detection.
-   Claim clusters.
-   Triage and assessment task queues.

**Exit:** A changed document creates traceable candidate claims; repeat
fetches do not create uncontrolled duplicates.

### Phase 4: User submissions

-   Authenticated submission endpoint.
-   URL, text and file validation.
-   Private object storage.
-   Idempotency.
-   Asynchronous processing and status endpoint.
-   Ownership checks.

**Exit:** User can submit supported content, receive a job ID and
retrieve only their own status.

### Phase 5: AI and evidence

-   Agree typed contracts with AI engineer.
-   Gemini and JEV adapters.
-   Evidence provenance.
-   Timeouts, retries, fallbacks and model metadata.
-   Human-review routing.

**Exit:** Model failures do not crash ingestion; assessments link to
evidence and model metadata; uncertainty is preserved.

### Phase 6: Review and publication

-   Reviewer queue and permissions.
-   Review decisions.
-   Immutable report versions.
-   Transactional outbox.
-   Correction workflow.
-   Public feed/report APIs.

**Exit:** Reviewer can approve and publish a report, then issue a
correction without overwriting history.

### Phase 7: Notifications, integrity and hardening

-   Notification preferences and delivery records.
-   Blockchain outbox integration.
-   Rate limits and operational dashboards.
-   Security and load tests.
-   30-minute offline sync test with frontend engineer.
-   Failure demonstrations and operational runbook.

**Exit:** Critical flows are observable, retryable, secure and
demonstrable.

------------------------------------------------------------------------

## 18. Environment configuration

Maintain `.env.example` with safe placeholders only.

``` dotenv
APP_ENV=development
APP_NAME=electoral-information-backend
API_V1_PREFIX=/api/v1
LOG_LEVEL=INFO

DATABASE_URL=
REDIS_URL=

AUTH_ISSUER_URL=
AUTH_AUDIENCE=
AUTH_JWKS_URL=

OBJECT_STORAGE_ENDPOINT=
OBJECT_STORAGE_BUCKET=
OBJECT_STORAGE_ACCESS_KEY=
OBJECT_STORAGE_SECRET_KEY=

GEMINI_API_KEY=
JEV_API_KEY=

CRAWLER_USER_AGENT=
CRAWLER_GLOBAL_CONCURRENCY=8
CRAWLER_DEFAULT_DELAY_SECONDS=1
CRAWLER_CONNECT_TIMEOUT_SECONDS=10
CRAWLER_READ_TIMEOUT_SECONDS=20
CRAWLER_MAX_RESPONSE_BYTES=10485760

MAX_UPLOAD_BYTES=20971520
SIGNED_URL_TTL_SECONDS=300

RATE_LIMIT_ENABLED=true
```

These are example variable names and starting values, not final
production settings. Confirm provider-specific configuration with
current official documentation. Never commit real credentials.

------------------------------------------------------------------------

## 19. Local development and team workflow

The backend README must explain:

1.  Required Python version.
2.  Virtual environment creation.
3.  Dependency installation.
4.  Environment configuration.
5.  PostgreSQL and Redis startup.
6.  Migration commands.
7.  API startup.
8.  Worker startup.
9.  Test commands.
10. Running one crawler job against an approved test source.

A new team member must be able to run the backend from a clean checkout
using the README.

Engineering rules:

-   Use type hints at service and integration boundaries.
-   Keep functions small and responsibilities explicit.
-   Avoid circular imports.
-   Do not put business logic in route handlers.
-   Do not commit secrets, uploads or private database dumps.
-   Add migrations for schema changes.
-   Add tests with non-trivial features.
-   Use feature branches and pull requests.
-   Do not push directly to `main`.
-   Require review and passing checks before merge.
-   Document API contract changes and notify frontend, AI and blockchain
    owners.
-   Do not add infrastructure without explaining the problem it solves
    and its operational cost.

### Pull request checklist

-   [ ] Scope is limited and described.
-   [ ] API/schema changes are documented.
-   [ ] Migration included where needed.
-   [ ] Permissions and validation enforced server-side.
-   [ ] Tests cover success and failure.
-   [ ] No secrets or personal data committed.
-   [ ] Logs are useful and sanitised.
-   [ ] Retry and idempotency considered.
-   [ ] Performance impact measured where relevant.
-   [ ] Other workstream owners informed of contract changes.

------------------------------------------------------------------------

## 20. Decisions requiring team confirmation

Do not silently turn these into assumptions:

1.  Authentication provider and whether anonymous submissions are
    allowed.
2.  Initial approved source list and source approval owner.
3.  MVP media types and maximum file sizes.
4.  Notification channels for the first release.
5.  Exact Gemini model and supported modalities.
6.  JEV API contract, limits and evaluated use cases.
7.  Whether `pgvector` is needed in the MVP.
8.  Object storage provider and retention policy.
9.  Deployment provider, environments and backup policy.
10. Blockchain event payload and canonicalisation format.
11. Whether Rust is required for the hackathon MVP or remains a
    benchmark-gated extension.
12. Reviewer roles and publication authority.

Record decisions in the repository. Do not block foundational work on
optional integrations, but do not guess on security, publication
authority or data retention.

------------------------------------------------------------------------

## 21. Final engineering standard

The backend is not merely an API that returns `200 OK`. It must preserve
traceability from discovery to publication and be able to answer:

-   Where did this information come from?
-   When was it retrieved?
-   What changed?
-   Which claim was extracted?
-   Which evidence supports or contradicts it?
-   Which model and prompt versions were used?
-   Was human review required and completed?
-   Who approved publication?
-   Which report version did the public receive?
-   Does the published record still match its integrity anchor?

If the backend cannot answer these questions, the platform cannot
reliably defend its assessments.

Build for traceability, controlled failure, evidence quality and safe
publication first. Optimise throughput after measuring the actual
bottlenecks.
