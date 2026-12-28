import subprocess
import sys
import time
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.ingest import queue, supervisor
from apps.ingest.models import Job

pytestmark = pytest.mark.django_db


def test_lease_expiry_returns_a_job():
    job = queue.enqueue("delete_files", payload={"prefix": "x/"})
    assert queue.claim().id == job.id
    assert queue.claim() is None
    Job.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
    again = queue.claim()
    assert again.id == job.id and again.attempts == 2


def test_gives_up_after_the_last_attempt():
    queue.enqueue("delete_files", payload={"prefix": "x/"}, max_attempts=1)
    queue.claim()
    Job.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
    assert queue.claim() is None
    assert Job.objects.get().status == "failed"


def test_nothing_waiting_means_no_wake_up():
    assert queue.next_due_at() is None
    job = queue.enqueue("delete_files", payload={"prefix": "x/"})
    assert queue.next_due_at() == job.run_at


@pytest.mark.django_db(transaction=True)
def test_job_process_reports_a_crash(monkeypatch):
    queue.enqueue("delete_files", payload={"prefix": "x/"})
    job = queue.claim()
    real = subprocess.Popen
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *a: real([sys.executable, "-c", "import os; os.kill(os.getpid(), 9)"]))
    supervisor.run_in_process(job)
    job.refresh_from_db()
    assert job.status == "queued" and "memory" in job.error


@pytest.mark.django_db(transaction=True)
def test_supervisor_thread_wakes_for_new_work(monkeypatch):
    """The embedded worker sleeps with no polling, then runs a job as soon as one is added."""
    import threading

    ran = []

    def fake(job):
        ran.append(job.id)
        queue.finish(job)

    monkeypatch.setattr(supervisor, "run_in_process", fake)
    threading.Thread(target=supervisor.run_forever, daemon=True).start()
    time.sleep(0.5)
    job = queue.enqueue("delete_files", payload={"prefix": "x/"})
    for _ in range(50):
        if ran:
            break
        time.sleep(0.1)
    assert ran == [job.id]


