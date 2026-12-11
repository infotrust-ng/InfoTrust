# RAG evaluation harness

Deterministic Phase 1 evaluation for grounded question answering.

## Run

From `backend/`:

```bash
PYTHONPATH=. python tests/evals/rag/run_eval.py --split dev --output /tmp/rag-dev.json
PYTHONPATH=. python tests/evals/rag/run_eval.py --split heldout --output /tmp/rag-heldout.json
```

`dev` is for development and threshold investigation. `heldout` must not be used
to tune thresholds or expected answers.

## Data separation

- `corpus.py` contains genuine public-record excerpts and clearly labelled
  synthetic fixtures.
- `cases_dev.py` is the development set.
- `cases_heldout.py` is the held-out set.
- `run_eval.py` builds an isolated in-memory SQLite database and uses fixed
  deterministic UUIDs. It does not call a model or the network.

## Metrics

Reported for clean and noisy conditions:

- Recall@K, Precision@K, MRR, NDCG@K.
- Multi-passage evidence coverage.
- Retrieval-only abstention accuracy.
- Retrieval latency (mean/p50/p95).
- Citation validity and end-to-end latency are reported as `null` with an
  `unverified` status because no live generation provider or UI request is used.

Passing this harness does not establish live Gemini or PostgreSQL reliability.
