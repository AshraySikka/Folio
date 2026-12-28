import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import models


class Collection(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="collections")
    name = models.CharField(max_length=120)

    class Meta:
        unique_together = [("owner", "name")]
        ordering = ["name"]


class Tag(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="tags")
    name = models.CharField(max_length=60)

    class Meta:
        unique_together = [("owner", "name")]
        ordering = ["name"]


class Book(models.Model):
    class Status(models.TextChoices):
        UPLOADING = "uploading"
        PROCESSING = "processing"
        REVIEW = "review"
        READY = "ready"
        FAILED = "failed"

    class Mode(models.TextChoices):
        TEXT = "text"
        ORIGINAL = "original"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="books")
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=500, blank=True)
    language = models.CharField(max_length=20, blank=True)
    format = models.CharField(max_length=4, choices=[("pdf", "pdf"), ("epub", "epub")])
    status = models.CharField(max_length=12, choices=Status, default=Status.UPLOADING)
    mode = models.CharField(max_length=8, choices=Mode, default=Mode.TEXT)
    error = models.TextField(blank=True)
    file_name = models.CharField(max_length=300)
    file_size = models.BigIntegerField()
    file_key = models.CharField(max_length=300)
    cover_key = models.CharField(max_length=300, blank=True)
    page_count = models.IntegerField(default=0)
    word_count = models.IntegerField(default=0)
    block_count = models.IntegerField(default=0)
    # Printed page numbers by PDF page index, where they could be read.
    page_labels = models.JSONField(default=dict, blank=True)
    confidence = models.FloatField(default=1)
    warnings = models.JSONField(default=list, blank=True)
    pipeline_version = models.IntegerField(default=0)
    # Changes when the text changes, so offline copies know to refresh.
    content_version = models.IntegerField(default=0)
    guard_on = models.BooleanField(default=True)
    hide_future_titles = models.BooleanField(default=False)
    collections = models.ManyToManyField(Collection, related_name="books", blank=True)
    tags = models.ManyToManyField(Tag, related_name="books", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "-opened_at"])]


class Chapter(models.Model):
    """A range of block ordinals. Merging and splitting never touches the blocks."""

    class Kind(models.TextChoices):
        FRONT = "front"
        BODY = "body"
        BACK = "back"

    book = models.ForeignKey(Book, models.CASCADE, related_name="chapters")
    title = models.CharField(max_length=500, blank=True)
    kind = models.CharField(max_length=5, choices=Kind, default=Kind.BODY)
    start = models.IntegerField()
    end = models.IntegerField(help_text="Last block ordinal, inclusive")

    class Meta:
        ordering = ["start"]


class Block(models.Model):
    class Type(models.TextChoices):
        HEADING = "heading"
        PARAGRAPH = "paragraph"
        QUOTE = "quote"
        VERSE = "verse"
        LIST = "list"
        CODE = "code"
        FIGURE = "figure"
        FOOTNOTE = "footnote"
        BREAK = "break"

    book = models.ForeignKey(Book, models.CASCADE, related_name="blocks")
    bid = models.CharField(max_length=16)
    ordinal = models.IntegerField()
    type = models.CharField(max_length=10, choices=Type)
    text = models.TextField(blank=True)
    # [{"t": "em|strong|sup|sub|note|link", "s": start, "e": end, "ref": bid or url}]
    marks = models.JSONField(default=list, blank=True)
    page = models.IntegerField(null=True, blank=True)
    extra = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["ordinal"]
        constraints = [
            models.UniqueConstraint(fields=["book", "bid"], name="block_bid"),
            models.UniqueConstraint(fields=["book", "ordinal"], name="block_ordinal"),
        ]
        indexes = [GinIndex(SearchVector("text", config="english"), name="block_text_search")]


class Asset(models.Model):
    """A figure cut from the book."""

    book = models.ForeignKey(Book, models.CASCADE, related_name="assets")
    name = models.CharField(max_length=80)
    key = models.CharField(max_length=300)
    content_type = models.CharField(max_length=60)
    width = models.IntegerField(default=0)
    height = models.IntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["book", "name"], name="asset_name")]
