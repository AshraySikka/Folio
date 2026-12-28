import uuid

from django.conf import settings
from django.db import models

from apps.library.models import Book


class ReadingState(models.Model):
    """Where the reader is, and the furthest block reached by turning pages."""

    book = models.OneToOneField(Book, models.CASCADE, related_name="state")
    bid = models.CharField(max_length=16)
    offset = models.IntegerField(default=0)
    ordinal = models.IntegerField(default=0)
    # Last block visible on the page.
    reached = models.IntegerField(default=0)
    at = models.DateTimeField()
    furthest = models.IntegerField(default=0)
    furthest_bid = models.CharField(max_length=16, blank=True)
    jumped_at = models.DateTimeField(null=True, blank=True)

    @property
    def fraction(self) -> float:
        total = max(1, self.book.block_count - 1)
        return round(min(1, self.reached / total), 4)


class ReadingDay(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="reading_days")
    date = models.DateField()
    seconds = models.IntegerField(default=0)
    words = models.IntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "date"], name="reading_day")]


class Bookmark(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    book = models.ForeignKey(Book, models.CASCADE, related_name="bookmarks")
    bid = models.CharField(max_length=16)
    offset = models.IntegerField(default=0)
    ordinal = models.IntegerField(default=0)
    snippet = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField()


class VocabularyWord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="words")
    book = models.ForeignKey(Book, models.SET_NULL, null=True, blank=True, related_name="words")
    word = models.CharField(max_length=100)
    definition = models.TextField(blank=True)
    context = models.TextField(blank=True)
    # Leitner box: 0 is new, each correct answer moves up one.
    box = models.IntegerField(default=0)
    due_at = models.DateTimeField()
    created_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "word"], name="one_word")]
