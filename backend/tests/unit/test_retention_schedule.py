"""The private-upload retention purge must actually be scheduled."""

from app.workers import maintenance_tasks  # noqa: F401  (registers the task)
from app.workers.celery_app import celery_app


def test_private_retention_purge_is_scheduled_and_registered():
    entries = [e for e in celery_app.conf.beat_schedule.values() if e["task"] == "maintenance.private_retention"]
    assert entries, "retention purge missing from beat schedule"
    assert entries[0]["schedule"] <= 24 * 60 * 60
    assert "maintenance.private_retention" in celery_app.tasks


def test_purge_uses_configured_storage_backend():
    import inspect
    assert "build_storage_from_settings" in inspect.getsource(maintenance_tasks.purge_private_uploads)
