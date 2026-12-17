from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger
from importlib.util import find_spec
from kombu import Queue

from app.core.config import get_settings
from app.core.logging import protect_provider_logs, provider_secrets, quiet_http_client_loggers

quiet_http_client_loggers()


settings = get_settings()
@after_setup_logger.connect
@after_setup_task_logger.connect
def _protect_worker_logs(logger, **kwargs):
    protect_provider_logs(logger, provider_secrets(settings))


celery_app = Celery("election", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_queues=[Queue(name, routing_key=name) for name in ("default", "crawl", "media", "notifications")],
    task_default_queue="default",
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
    # Bounded work: a stuck extraction/assessment must not pin a worker forever.
    task_time_limit=900,
    task_soft_time_limit=840,
    # Acknowledge after execution so a worker crash re-delivers instead of losing
    # the submission in "processing" forever. Tasks are idempotent by status
    # transitions and idempotency keys; redelivery re-checks the current state.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
)
celery_app.conf.imports = tuple(
    f"app.workers.{name}" for name in
    ("crawl_tasks", "extraction_tasks", "assessment_tasks", "notification_tasks",
     "maintenance_tasks", "intelligence_tasks")
    if find_spec(f"app.workers.{name}") is not None
)
celery_app.conf.beat_schedule = {
    "dispatch-notification-outbox": {"task": "outbox.dispatch", "schedule": 15.0},
    "sweep-integrity-batches": {"task": "integrity.batch_sweep", "schedule": 15.0},
    # Enforces PRIVATE_UPLOAD_RETENTION_DAYS: deletes private media objects and
    # redacts submission text/URLs and private derived documents after the TTL.
    "purge-private-uploads": {"task": "maintenance.private_retention", "schedule": 6 * 60 * 60.0},
    # Recovers submissions whose worker died mid-extraction (stuck queued/processing).
    "requeue-stuck-submissions": {"task": "maintenance.requeue_stuck", "schedule": 10 * 60.0},
    "sync-evidence-passages": {"task": "intelligence.sync", "schedule": 15 * 60.0},
    "purge-qa-traces": {"task": "intelligence.purge_traces", "schedule": 24 * 60 * 60.0},
}
