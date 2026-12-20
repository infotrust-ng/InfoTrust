# Evidence Intelligence phase status

Last updated: 2026-12-20. This is an engineering status, not a claim that the
production migration or Azure cutover has been executed.

## Completed in the feature branch

| Phase | Delivered | Evidence |
|---|---|---|
| **0 — Production repair** | Exact schema-head readiness check; `/api/v1/health/corpus`; migration path documented through `0005`; Render/Azure runbook updates; production migration explicitly *not* auto-applied | `backend/app/api/v1/health.py`, `Docs/PRODUCTION_RELEASE_RUNBOOK.md` |
| **1 — Evidence foundations** | Source ownership/independence metadata; syndication provenance; `retrieval_runs`/`retrieval_candidates`; persisted QA traces; reviewer trace API/UI; version-aware citations; independence-group deduplication | `0004_evidence_intelligence`, `qa_observability.py`, `ReviewView.tsx` |
| **2 — Retrieval experiment** | Offset-preserving passage extraction; hosted embedding adapter; idempotent backfills; pgvector passage index; passage-informed vector ranking fused with FTS via RRF; `RETRIEVAL_MODE=fts|hybrid` flag with FTS fallback | `0005_retrieval_v2`, `passages.py`, `embeddings.py`, `qa_retrieval.py` |
| **3 — EIE capabilities** | Curated source independence groups; exact-copy syndication linking (`original_document_id`); persistence of per-candidate gate decisions; reviewer-visible trace; versioned document references | `syndication.py`, models + trace UI/API, `test_source_independence.py`, `test_qa_observability.py`, `test_syndication.py` |
| **4 — Operations/Azure** | Azure Blob Storage adapter; Azure target architecture/runbook; scheduled passage/embedding sync and trace retention; Prometheus retrieval/embedding metrics; phase-1 evaluation runner support for hybrid variants | `azure_storage.py`, `Docs/AZURE_MIGRATION.md`, `intelligence_tasks.py`, `core/metrics.py` |

## Verification

- Backend unit/integration subsets: passage extraction, embedding client/index,
  RRF, source independence, observability, Azure storage, QA retrieval/gate,
  health readiness, Phase-1 evaluation tests.
- Frontend: 110 unit tests, production build and lint.
- Alembic offline generation reaches `0005_retrieval_v2`; CI uses
  `pgvector/pgvector:pg16`.
- **All GitHub checks are green on commit `e7aa0c1`** (backend/frontend,
  blockchain, repository, RAG PostgreSQL, temporal PostgreSQL, Phase-1
  evaluation).
- The PostgreSQL integration test `test_hybrid_vector_retrieval_uses_version_passage`
  exercises the vector path with a 1024-dimensional passage embedding; the
  complete temporal PostgreSQL suite (4 tests) passes locally against a
  disposable pgvector container.

## Not done / requires an owner

These are **external or production actions**, not hidden code failures:

1. **Apply production migrations 0001→0005 (done 2026-12-18).** Back up, restore, rehearse, then
   migrate once in a window. `0005` needs pgvector and `0003` has no ordinary
   downgrade. The live database is not changed by this branch.
2. **Create and validate the Azure environment.** No Azure resources were
   created from this checkout. The adapter and guide exist; infrastructure
   approvals, Key Vault/private networking, DNS and the cutover window are
   operator work.
3. **Configure the hosted embedding endpoint.** BGE-M3 is the primary candidate;
   the provider, region, no-training terms and API key still need owner
   approval. Keep `RETRIEVAL_MODE=fts` until the benchmark passes.
4. **Populate and review the evidence corpus.** Done in part by 2026-12-19: 14 INEC
   documents are approved and indexed; the other six sources have not been crawled.
   Seed the starter sources, crawl, review and approve documents before expecting
   factual answers.
5. **Human-review the retrieval evaluation set.** `retrieval_v2` refuses to
   score until cases are human-reviewed; no synthetic labels are substituted.
6. **Reranker.** Deliberately deferred until the FTS/embedding/RRF baseline is
   measured. No claim is made that a reranker improves quality yet.
7. **Azure IaC.** The target architecture and operational steps are documented;
   subscription-validated Bicep/Terraform templates are still a follow-up.
