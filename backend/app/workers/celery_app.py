from celery import Celery
from importlib.util import find_spec
from kombu import Queue

from app.core.config import get_settings


settings = get_settings()
celery_app = Celery("election", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_queues=[Queue(name, routing_key=name) for name in ("default", "crawl", "media", "notifications")],
    task_default_queue="default",
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
)
celery_app.conf.imports = tuple(
    f"app.workers.{name}" for name in
    ("crawl_tasks", "extraction_tasks", "assessment_tasks", "notification_tasks", "maintenance_tasks")
    if find_spec(f"app.workers.{name}") is not None
)
celery_app.conf.beat_schedule = {
    "dispatch-notification-outbox": {"task": "outbox.dispatch", "schedule": 15.0},
    "sweep-integrity-batches": {"task": "integrity.batch_sweep", "schedule": 15.0},
}
