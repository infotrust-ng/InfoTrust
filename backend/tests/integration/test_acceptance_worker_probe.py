"""Private disposable worker probe. Requires an isolated Redis socket and election_test."""
import os
from threading import Event

import pytest

from celery.contrib.testing.worker import start_worker
from sqlalchemy import select

from app.db.models import Assessment
from app.workers import assessment_tasks
from tests.integration.test_claim_verification_e2e import database_engine, disposable, env


pytestmark = pytest.mark.skipif(
    not (os.getenv('PHASE3_TEST_DATABASE_URL') and os.getenv('REDIS_URL', '').startswith('redis+socket:///tmp/infotrust-codex-accept-')),
    reason='private probe: needs disposable PostgreSQL (PHASE3_TEST_DATABASE_URL) and an isolated Redis socket',
)


def test_concurrent_worker_redelivery(env, database_engine, monkeypatch):
    assert database_engine.dialect.name == 'postgresql'
    assert os.environ['REDIS_URL'].startswith('redis+socket:///tmp/infotrust-codex-accept-')
    fake = env['fake']
    original = fake.judge
    entered = Event()
    second = Event()
    def delayed(request):
        if entered.is_set():
            second.set()
        entered.set()
        second.wait(1)
        return original(request)
    monkeypatch.setattr(fake, 'judge', delayed)
    task = assessment_tasks.assess_claim_task
    claim = str(env['ids']['supported'])
    with start_worker(task.app, pool='threads', concurrency=2, queues=['default'],
                      perform_ping_check=False, shutdown_timeout=12):
        first = task.delay(claim)
        assert entered.wait(5)
        duplicate = task.delay(claim)
        results = [r.get(timeout=15) for r in (first, duplicate)]
        other = task.delay(str(env['ids']['false'])).get(timeout=10)
        assert other['label'] == 'CONTRADICTED'
    assert results[0]['assessment_id'] == results[1]['assessment_id']
    with env['sessions']() as db:
        assert len(db.scalars(select(Assessment).where(Assessment.claim_id == env['ids']['supported'])).all()) == 1
    assert len(fake.calls) == 2
