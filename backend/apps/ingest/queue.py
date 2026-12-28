"""A small PostgreSQL job queue: claim with SKIP LOCKED, hold a lease, retry with backoff.

Nothing here polls. See docs/DECISIONS.md for why this is not Procrastinate.
"""
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Min, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Job


def enqueue(kind: str, book=None, payload: dict | None = None, max_attempts: int = 5) -> Job:
    from . import supervisor

    job = Job.objects.create(
        kind=kind,
        book=book,
        payload=payload or {},
        run_at=timezone.now(),
        max_attempts=max_attempts,
    )
    transaction.on_commit(supervisor.wake)
    return job


def _due(now) -> Q:
    waiting = Q(status=Job.Status.QUEUED, run_at__lte=now)
    abandoned = Q(status=Job.Status.RUNNING, locked_until__lt=now)
    return waiting | abandoned


def claim() -> Job | None:
    now = timezone.now()
    with transaction.atomic():
        job = (
            Job.objects.select_for_update(skip_locked=True)
            .filter(_due(now))
            .order_by("run_at")
            .first()
        )
        if job is None:
            return None
        if job.attempts >= job.max_attempts:
            _give_up(job, "This job stopped several times. The file may need more memory.")
            return claim()
        job.status = Job.Status.RUNNING
        job.attempts += 1
        job.locked_until = now + timedelta(seconds=settings.JOB_LEASE_SECONDS)
        job.save(update_fields=["status", "attempts", "locked_until"])
        return job


def next_due_at() -> datetime | None:
    """When the supervisor should look again, or None when nothing is waiting."""
    active = Job.objects.filter(status__in=[Job.Status.QUEUED, Job.Status.RUNNING])
    return active.annotate(
        due=Coalesce("locked_until", "run_at")
    ).aggregate(first=Min("due"))["first"]


def extend_lease(job_id) -> None:
    until = timezone.now() + timedelta(seconds=settings.JOB_LEASE_SECONDS)
    Job.objects.filter(id=job_id, status=Job.Status.RUNNING).update(locked_until=until)


def report(job: Job, stage: str, progress: float, detail: str = "") -> None:
    job.stage, job.progress, job.detail = stage, round(progress, 4), detail
    Job.objects.filter(id=job.id).update(stage=stage, progress=job.progress, detail=detail)


def finish(job: Job) -> None:
    Job.objects.filter(id=job.id).update(
        status=Job.Status.DONE, progress=1, locked_until=None, finished_at=timezone.now(), error=""
    )


def retry_or_fail(job: Job, message: str) -> None:
    if job.attempts >= job.max_attempts:
        _give_up(job, message)
        return
    delay = min(60 * 60, 15 * 4 ** (job.attempts - 1))
    Job.objects.filter(id=job.id).update(
        status=Job.Status.QUEUED,
        run_at=timezone.now() + timedelta(seconds=delay),
        locked_until=None,
        error=message[:2000],
    )


def fail(job: Job, message: str) -> None:
    _give_up(job, message)


def _give_up(job: Job, message: str) -> None:
    from apps.library.models import Book

    Job.objects.filter(id=job.id).update(
        status=Job.Status.FAILED,
        error=message[:2000],
        locked_until=None,
        finished_at=timezone.now(),
    )
    if job.kind == Job.Kind.INGEST and job.book_id:
        # A failed reprocess leaves the readable version of the book in place.
        Book.objects.filter(id=job.book_id, content_version=0).update(
            status=Book.Status.FAILED, error=message[:2000]
        )
        Book.objects.filter(id=job.book_id, content_version__gt=0).update(
            status=Book.Status.READY, error=message[:2000]
        )


def refund_attempt(job_id) -> None:
    """A deploy or a sleeping host is not the job's fault."""
    Job.objects.filter(id=job_id, attempts__gt=0).update(attempts=F("attempts") - 1)
