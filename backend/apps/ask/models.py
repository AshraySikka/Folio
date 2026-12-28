import uuid

from django.conf import settings
from django.db import models
from pgvector.django import VectorField

from apps.library.models import Book


class Chunk(models.Model):
    """A run of blocks inside one chapter. Holds no text: passages are read from the blocks."""

    book = models.ForeignKey(Book, models.CASCADE, related_name="chunks")
    start = models.IntegerField()
    end = models.IntegerField()
    digest = models.CharField(max_length=64)
    model = models.CharField(max_length=60, blank=True)
    embedding = VectorField(dimensions=settings.EMBED_DIMENSIONS, null=True)

    class Meta:
        ordering = ["start"]
        indexes = [models.Index(fields=["book", "end"])]


class Boundary(models.Model):
    """The reader's own answer to "Where are you in the book?"."""

    book = models.OneToOneField(Book, models.CASCADE, related_name="boundary")
    ordinal = models.IntegerField()
    # Characters of the last block that count as read.
    offset = models.IntegerField(default=0)
    confirmed_at = models.DateTimeField()


class Turn(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        DONE = "done"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    book = models.ForeignKey(Book, models.CASCADE, related_name="turns")
    question = models.TextField()
    # [{"text": sentence, "refs": [bid]}]
    sentences = models.JSONField(default=list)
    answer = models.TextField(blank=True)
    status = models.CharField(max_length=7, choices=Status, default=Status.PENDING)
    error = models.TextField(blank=True)
    # The boundary this turn was answered under, and the last block it was given.
    limit = models.IntegerField()
    limit_offset = models.IntegerField(default=0)
    max_used = models.IntegerField(default=-1)
    # Why the safe reply was used. Never sent to the reader, since the reason itself is a hint.
    outcome = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ChapterNotes(models.Model):
    """Story so far and characters, made from one chapter's text up to `end` and nothing later."""

    book = models.ForeignKey(Book, models.CASCADE, related_name="chapter_notes")
    start = models.IntegerField()
    end = models.IntegerField()
    summary = models.TextField(blank=True)
    characters = models.JSONField(default=list)

    class Meta:
        ordering = ["start", "end"]
        constraints = [models.UniqueConstraint(fields=["book", "start", "end"], name="chapter_notes_range")]


class Usage(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="usage")
    kind = models.CharField(max_length=20)
    model = models.CharField(max_length=60)
    tokens_in = models.IntegerField(default=0)
    tokens_out = models.IntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "created_at"])]
