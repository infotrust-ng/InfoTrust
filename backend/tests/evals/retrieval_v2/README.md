# Phase-1 evaluation foundation (`retrieval_v2`)

Status: **infrastructure complete; dataset blocked on human reviewers and genuine approved evidence.**
No benchmark numbers are produced from this directory until every case is `human_reviewed`. The existing PostgreSQL
retrieval regression gate (`tests/evals/rag/` + `.github/workflows/rag-postgres.yml`) is unchanged.

## Why this exists

The existing RAG harness has 31 documents (21 genuine public-record excerpts, 10 synthetic fixtures), 36 dev and 14
held-out cases, almost all English, with agent-authored labels. That is a useful regression fixture, but it is **not** a
human-reviewed benchmark and cannot support operational accuracy claims. Phase 1 adds the structure, protocol and
reproducible runner for a real-corpus, human-labelled evaluation — and stops before fabricating labels.

## Layout

```
retrieval_v2/
  schema.py                 # strict JSONL schema; refuses unreviewed scoring
  metrics.py                # Recall/Precision/MRR/nDCG, abstention/conflict/temporal, citations, Wilson CI
  run_eval.py               # production-path runner (PostgreSQL FTS + unchanged evidence gate)
  build_candidate_pool.py   # genuine/synthetic candidate inventory + blank reviewer worksheet
  ANNOTATION_GUIDELINES.md  # protocol, slices, review records, agreement, prohibitions
  datasets/
    genuine_public/         # human-reviewed genuine cases only (currently empty + manifest)
    organiser_synthetic/    # separate category; never mixed with genuine evidence
    test_fixtures/          # unit-test fixtures only; never benchmarked
    case_template.json      # authoring template (not a case)
```

## Workflow

### 1. Build the candidate pool + blank worksheet

```bash
cd backend
python tests/evals/retrieval_v2/build_candidate_pool.py --output-dir /tmp/phase1-pool
# optional: include the committed public excerpts so a disposable DB can be seeded for a scored run
python tests/evals/retrieval_v2/build_candidate_pool.py --output-dir /tmp/phase1-pool --include-text
```

Outputs `candidate_pool.json` (document keys, provenance, source, URL, dates, language, text hash; text only with
`--include-text`) and `annotation_worksheet.csv` with **intentionally blank** question/label/reviewer columns.

### 2. Author and review cases

Follow `ANNOTATION_GUIDELINES.md`. Reviewers fill the worksheet, then convert reviewed cases to JSONL in
`datasets/genuine_public/cases.jsonl` and update `manifest.json` (`reviewed_cases`, agreement, limitations).

### 3. Validate (no scoring)

```bash
python tests/evals/retrieval_v2/run_eval.py \
  --dataset tests/evals/retrieval_v2/datasets/genuine_public/cases.jsonl \
  --manifest tests/evals/retrieval_v2/datasets/genuine_public/manifest.json \
  --validate-only
```

Validation checks the schema, duplicate IDs, slice/language vocabulary, abstention/evidence consistency, review records
and manifest counts. It does not need a database or provider.

### 4. Score on a disposable PostgreSQL database

```bash
python tests/evals/retrieval_v2/run_eval.py \
  --dataset .../genuine_public/cases.jsonl \
  --manifest .../genuine_public/manifest.json \
  --corpus /tmp/phase1-pool/candidate_pool.json \
  --database-url "postgresql+psycopg://user:pass@host:5432/disposable" \
  --k 8 --output /tmp/phase1-report.json
```

The runner seeds **only** the genuine documents from the candidate pool into a disposable schema, calls the production
`retrieve_qa_evidence` and `select_evidence` functions unchanged, and reports:

- Recall@K, Precision@K, MRR, nDCG@K with a Wilson 95% interval on answerable hit rate;
- abstention precision/recall/F1/accuracy;
- conflict-detection precision/recall/F1;
- temporal accuracy on temporal/outdated slices;
- citation correctness, supported-claim accuracy and unsupported-claim rate **only** when a live answer file is supplied
  (`--answers`); otherwise reported as `unverified`, never as zero;
- retrieval latency (mean/p50/p95) and provider cost per query (retrieval itself has no provider cost).

It **refuses to run** if any case is not `human_reviewed`, if the manifest count disagrees, or if organiser synthetic
cases are mixed into the genuine dataset.

## Safety: disposable database + smoke test

Scoring drops and recreates the full schema, so the runner refuses to start unless **all** of these hold:
`--confirm-disposable` is passed, `APP_ENV` is not production, the host is not a managed/production host
(Supabase/Render/AWS), and the database name contains `eval`, `test`, `tmp`, `disposable`, `ci` or `smoke`.

A plumbing-only smoke run is available without any human labels:

```bash
python tests/evals/retrieval_v2/run_eval.py   --dataset tests/evals/retrieval_v2/datasets/test_fixtures/smoke_cases.jsonl   --manifest tests/evals/retrieval_v2/datasets/test_fixtures/smoke_manifest.json   --corpus tests/evals/retrieval_v2/datasets/test_fixtures/smoke_corpus.json   --database-url "postgresql+psycopg://user:pass@localhost:5432/infotrust_eval"   --confirm-disposable --smoke-test --output /tmp/smoke.json
```

Smoke output always carries `"benchmark_valid": false`; its metrics are never model-quality claims. The
`.github/workflows/eval-foundation.yml` job runs this on PostgreSQL 16 together with the unit tests, dataset validation,
quality checker and negative refusal checks.

## Review quality checks

Before scoring, run `review_quality.py` with the candidate pool that includes text:

```bash
python tests/evals/retrieval_v2/review_quality.py   --dataset .../cases.jsonl --manifest .../manifest.json   --corpus /tmp/phase1-pool/candidate_pool.json --output /tmp/quality.json
```

It fails on non-human review records, synthetic contamination, quotes not found in evidence, offset mismatches, duplicate
questions, insufficient double review and missing native-review notes. `status=ready` is required for a genuine dataset;
an empty dataset reports `status=empty` (honest, no scoring).

## Current blocker (honest status)

- No human reviewers were available in this execution environment.
- The private INEC text snapshot (`INFOTRUST_FACTCHECK_SNAPSHOT`) is not available; only public excerpts already
  committed in the evaluation corpus can be used, and their licences still need owner confirmation.
- Therefore `datasets/genuine_public/cases.jsonl` is empty, the manifest records `reviewed_cases: 0`, and no Phase-1
  benchmark metrics exist. Per instructions, synthetic labels were **not** substituted.

Closing the blocker requires: (1) a reviewer/native-speaker panel, (2) confirmation that the approved/public evidence may
be used for offline evaluation, (3) ≥40 reviewed answer cases (target ≥200 retrieval cases) before any threshold or CI
gate is added.

## CI

No new gate is added. The existing PostgreSQL retrieval gate stays at its measured floors. A future `eval-foundation`
job should run unit tests + `--validate-only` now, and a scored job only after the human-reviewed dataset exists with
stable baselines; thresholds must be derived from that baseline and never lowered to pass.

## Metric definitions

See `metrics.py` (versioned `retrieval-v2/1`) and `ANNOTATION_GUIDELINES.md`. Binary relevance is deduplicated across the
retrieved list; missing slots count toward Precision@K; recall is undefined for unanswerable cases; citation metrics are
null unless human labels and live citations are supplied.
