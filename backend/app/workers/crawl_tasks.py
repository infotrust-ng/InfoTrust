import uuid
import time
from urllib.parse import urlsplit

from celery.utils.log import get_task_logger
from redis import Redis

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.db.models import Source
from app.services.source_registry import crawl_source
from app.services.fetcher import FetchError
from app.workers.celery_app import celery_app


logger = get_task_logger(__name__)


@celery_app.task(bind=True, name="sources.crawl", max_retries=3, acks_late=True)
def crawl_source_task(self, source_id: str):
    with SessionLocal() as db:
        source = db.get(Source, uuid.UUID(source_id))
        if source is None or not source.is_enabled or source.approved_at is None:
            return {"status": "not_approved"}
        delay = max(1, 60 // source.rate_limit_per_minute)
        redis = Redis.from_url(get_settings().redis_url)

        def acquire_slot(url: str):
            domain = urlsplit(url).hostname or ""
            deadline = time.monotonic() + delay * 2
            while True:
                try:
                    if redis.set(f"crawl:domain:{domain}", self.request.id or source_id, nx=True, ex=delay):
                        return
                except Exception as exc:
                    raise FetchError("RATE_LIMITER_UNAVAILABLE", "Source rate limiter unavailable") from exc
                if time.monotonic() >= deadline:
                    raise FetchError("RATE_LIMITED", "Source domain rate limit reached")
                time.sleep(min(1, delay))

        try:
            result = crawl_source(db, source.id, before_fetch=acquire_slot, pace=lambda _: None)
        except Exception as exc:
            logger.exception("crawl failed")
            raise self.retry(exc=exc, countdown=min(300, 2 ** (self.request.retries + 1))) from exc
        if result["status"] == "failed":
            raise self.retry(countdown=min(300, 2 ** (self.request.retries + 1)))
        return result
