# ADR-001: Evidence Intelligence and retrieval architecture

Status: **Accepted direction** (owner decisions, 17 December 2026).
Implementation status is tracked in the phase notes below; this ADR does not
authorise a production migration by itself. The [production runbook](PRODUCTION_RELEASE_RUNBOOK.md)
and [Azure migration guide](AZURE_MIGRATION.md) remain the operational authority.

## Context

InfoTrust already has a strong evidence chain:

`approved Source → fetched Document version → Claim → EvidenceItem → versioned Assessment → human-reviewed ReportVersion → audit/anchor`

The remaining weaknesses are retrieval quality and evidence governance:

- Retrieval is PostgreSQL full-text only, with document-level candidates and
  on-the-fly excerpts. It does not use semantic or passage-level ranking.
- Source ownership and independence are not modelled. The source-authority
  classifier is transparent but partly keyword-based.
- Open questions are answered without a durable, reviewer-inspectable retrieval
  trace.
- The production corpus was empty and the database was at `0001` while the
  application expected later temporal columns. A retrieval-requiring question
  correctly failed with `RETRIEVAL_UNAVAILABLE`; a clarification-only question
  still returned 200, which can hide the failure in smoke tests.
- Evaluation infrastructure exists (deterministic RAG fixtures plus the
  `retrieval_v2` protocol), but there is no human-reviewed real-corpus
  benchmark yet.

## Decisions

1. **Production target is Azure; Render is transitional.** Use Azure Container
   Apps for the API, Celery workers and scheduler; Azure Database for PostgreSQL
   Flexible Server for Postgres; Azure Cache for Redis; Azure Blob Storage for
   private uploads; Azure Key Vault for secrets; Azure Monitor / Application
   Insights for telemetry; Azure Container Registry and Front Door/WAF. Keep
   Render available only as the rollback environment until the Azure cutover
   passes acceptance.
2. **One production at a time.** No dual-write, no long-lived parallel
   production stacks. Database repair, host migration and retrieval-quality
   changes are separate releases. The schema repair is rehearsed on a restored
   copy before production.
3. **Hosted embeddings, no self-hosted GPU.** BGE-M3 is the primary candidate,
   accessed through a hosted API behind a provider-neutral adapter. The adapter
   hides whether the provider is OpenAI-compatible or Hugging Face-compatible.
   It requires HTTPS, no-training terms and an acceptable data region. If a
   compliant hosted BGE-M3 endpoint is unavailable, benchmark Azure-native
   hosted multilingual embeddings instead; do not silently fall back to a
   weaker model.
4. **PostgreSQL remains the retrieval store.** Passages and embeddings live in
   PostgreSQL (`pgvector`), alongside FTS. Do not add a separate vector database
   unless measured scale/latency requires it. The FTS path stays available as a
   fallback.
5. **Hybrid retrieval is evaluated component by component.** Passage-informed
   vector ranking + PostgreSQL FTS, fused with Reciprocal Rank Fusion (RRF).
   Add a hosted reranker only after the fusion baseline produces a measured
   gain that justifies its latency and cost. Keep generation (Gemini) separate
   from retrieval/ranking.
6. **Deterministic gates remain the safety boundary.** Source approval, temporal
   eligibility, version/supersession rules, requested-fact coverage, conflicts,
   citation validation and human review are not delegated to the model. AI
   output never becomes a public verdict without human approval.
7. **Source independence is curated data.** Add explicit publisher ownership,
   `independence_group`, syndication/original-document links and audit fields.
   Two URLs controlled by the same owner are not independent corroboration.
   Unknown ownership is shown as unknown, not assumed independent. The existing
   seven seed sources are the initial population; media ownership stays
   unset until an editor reviews it.
8. **Versioning is extended, not rebuilt.** Reuse `Document.series_key`,
   `version_number`, `content_hash`, `DocumentSupersession`, review digests,
   temporal eligibility and immutable `ReportVersion`s. Add passage offsets,
   version-scoped embeddings and version-aware citations. Corrections create new
   versions and trigger re-embedding/re-evaluation, never silent overwrites.
9. **Observability is persistent and privacy-aware.** Store retrieval runs,
   candidates, rank/gate scores, selected evidence IDs, model/prompt versions,
   timings and outcomes. Store no evidence excerpts; raw question text is
   opt-in and has a short retention window. A trace-write failure must never
   change a citizen's answer.
10. **Evaluation is a release gate.** Use a frozen, human-adjudicated set from
    the real approved corpus, with native-speaker coverage for Hausa, Yoruba,
    Igbo and Pidgin. Measure retrieval, citations, abstention, source
    independence, version correctness, latency and cost. Start with shadow
    retrieval; never expose an unmeasured ranking change to citizens.

## Implemented foundation

- Migration `0004_evidence_intelligence`: source ownership/independence fields,
  document syndication provenance, `retrieval_runs` and `retrieval_candidates`.
- QA retrieval trace persistence with opt-in question text and no excerpts.
- Reviewer/admin trace endpoints: `GET /api/v1/qa/runs` and
  `GET /api/v1/qa/runs/{run_id}`.
- Independence-aware deduplication of secondary evidence in the deterministic
  gate.
- Exact schema-head readiness check and `/api/v1/health/corpus`.
- Migration `0005_retrieval_v2`: version-scoped `document_passages`, pgvector
  embeddings and HNSW index.
- Exact-copy syndication linking marks public copies with their original
  document/publisher (scheduled with passage sync); independent groups remain a
  curated editorial decision.
- Deterministic offset-preserving passage extraction; hosted embedding client;
  idempotent passage/embedding backfill; scheduled synchronization job.
- Passage-informed vector ranking fused with FTS via RRF, behind
  `RETRIEVAL_MODE=hybrid` with automatic FTS fallback.
- Azure Blob Storage adapter (`STORAGE_BACKEND=azure`).
- Phase-1 evaluation protocol (`backend/tests/evals/retrieval_v2`), which
  intentionally refuses to score until a human-reviewed dataset exists.

## Consequences and open work

- **Migration 0001 → 0005 is mandatory before this code is deployed.** `0003`
  has no ordinary downgrade; `0005` requires the `vector` extension. Back up,
  restore and rehearse before applying. Do not put `RUN_DB_MIGRATIONS=true` in a
  shared environment group.
- **The corpus is still empty.** After migration, QA must abstain until sources,
  documents and reports are approved. Retrieval infrastructure does not
  manufacture evidence.
- **Human review of the evaluation set is a blocker**, not a task to fabricate.
  The `retrieval_v2` runner refuses to score an empty/pending dataset. Track
  reviewer capacity and native-speaker participation explicitly.
- **Provider and privacy decisions remain owner responsibilities**: hosted
  BGE-M3 provider, Azure region, paid/no-training terms, question/evidence
  retention, and the Gemini/ElevenLabs egress from Azure.
- **Azure infrastructure templates and the Render-to-Azure cutover** need to be
  validated with the operator's Azure subscription before production use.
  The [Azure migration guide](AZURE_MIGRATION.md) defines the required shape;
  no live Azure resources have been created from this checkout.

## Update, 2026-12-18: hybrid search

- The owner chose BM25 and semantic search together, with contextual chunks and a
  10% overlap (800 characters, 80 shared). `RETRIEVAL_MODE=hybrid` turns it on.
- The default embedding model is now Gemini `gemini-embedding-2` at 1,024
  dimensions, using the existing Gemini key. BGE-M3 stays available through the
  `openai` and `huggingface` styles.
- Each chunk is searched with its document's title, publisher, jurisdiction and
  election type. The stored chunk text stays an exact copy of the source.
- Approving a document indexes it. If embeddings fail, BM25 still answers.
- On the 50 synthetic cases, BM25 sent the same evidence to the model as before.
  Semantic search has not been measured with real embeddings yet.
