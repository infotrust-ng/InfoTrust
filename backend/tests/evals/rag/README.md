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

To exercise the **production retrieval path** (PostgreSQL full-text search instead of
the SQLite `ILIKE` fallback), point the runner at a disposable PostgreSQL database.
The fixture evidence tables are dropped and recreated:

```bash
python tests/evals/rag/run_eval.py --split heldout \
  --database-url "postgresql+psycopg://user:pass@host:5432/disposable" \
  --output /tmp/rag-heldout-pg.json
```

CI runs both splits against PostgreSQL in `.github/workflows/rag-postgres.yml`, publishes the JSON as an artifact, and
**fails the job** if clean/noisy Recall@8 or answerable-hit rate drops below the configured floors (dev 0.90, held-out
0.80). The SQLite numbers must not be presented as the production retrieval result.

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
