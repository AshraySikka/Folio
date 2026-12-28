"""Runs each job in its own process, so memory is returned and a crash cannot take the API down.

Inside the API it is one sleeping thread. It wakes when a job is added or due, never on a
timer of its own, so an idle app lets both Render and Neon sleep.
"""
import logging
import subprocess
import sys
import threading

from django.conf import settings
from django.db import close_old_connections, connection
from django.utils import timezone

from . import queue

log = logging.getLogger("folio.jobs")
_wake = threading.Event()
_started = False


def wake() -> None:
    _wake.set()


def start_if_embedded() -> None:
    global _started
    if settings.EMBEDDED_WORKER and not _started:
        _started = True
        threading.Thread(target=run_forever, name="job-supervisor", daemon=True).start()


def run_forever(poll_seconds: float | None = None) -> None:
    """poll_seconds is for a separate worker, which cannot hear wake() from the API."""
    while True:
        _wake.clear()
        try:
            close_old_connections()
            drain()
            due = queue.next_due_at()
        except Exception:
            log.exception("job supervisor error")
            due, wait = None, 30
        else:
            wait = None
            if due is not None:
                wait = max(1.0, (due - timezone.now()).total_seconds() + 1)
        finally:
            connection.close()
        if poll_seconds is not None:
            wait = min(wait or poll_seconds, poll_seconds)
        _wake.wait(wait)


def drain() -> None:
    while job := queue.claim():
        run_in_process(job)


def run_in_process(job) -> None:
    log.info("job started", extra={"job": str(job.id), "kind": job.kind, "attempt": job.attempts})
    process = subprocess.Popen(
        [sys.executable, str(settings.BASE_DIR / "manage.py"), "run_job", str(job.id)]
    )
    try:
        code = process.wait(timeout=settings.JOB_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        queue.fail(job, "This book took too long to convert, so the job was stopped.")
        return
    log.info("job ended", extra={"job": str(job.id), "exit": code})
    if code < 0:
        queue.retry_or_fail(job, "The conversion ran out of memory or was stopped.")
    elif code > 0:
        queue.retry_or_fail(job, "The conversion stopped unexpectedly.")
