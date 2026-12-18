"""Application Prometheus metrics for evidence retrieval and embeddings."""

from prometheus_client import Counter, Histogram

QA_RETRIEVAL_RUNS = Counter(
    "qa_retrieval_runs_total",
    "Completed QA retrieval runs",
    ["outcome", "retriever"],
)
QA_RETRIEVAL_DURATION = Histogram(
    "qa_retrieval_duration_seconds",
    "QA retrieval duration (excluding answer generation)",
    ["retriever"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
QA_TRACE_FAILURES = Counter(
    "qa_trace_persist_failures_total",
    "Failures writing QA retrieval traces (answers are unaffected)",
)
EMBEDDING_QUERY = Counter(
    "embedding_query_requests_total",
    "Hosted query-embedding outcomes",
    ["status"],
)
