import uuid

from django.db import models

from apps.library.models import Book


class Job(models.Model):
    class Kind(models.TextChoices):
        INGEST = "ingest"
        EMBED = "embed"
        DELETE_FILES = "delete_files"

    class Status(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        DONE = "done"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=20, choices=Kind)
    # Null for file deletion, which outlives its book.
    book = models.ForeignKey(Book, models.CASCADE, null=True, blank=True, related_name="jobs")
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=8, choices=Status, default=Status.QUEUED)
    stage = models.CharField(max_length=60, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    progress = models.FloatField(default=0)
    attempts = models.IntegerField(default=0)
    max_attempts = models.IntegerField(default=5)
    run_at = models.DateTimeField()
    locked_until = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "run_at"])]


class PageCache(models.Model):
    """One extracted page. Lets an interrupted job carry on from where it stopped."""

    book = models.ForeignKey(Book, models.CASCADE, related_name="page_cache")
    number = models.IntegerField()
    data = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["book", "number"], name="page_cache_page")]
