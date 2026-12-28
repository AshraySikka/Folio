import uuid

from django.conf import settings
from django.db import models

from apps.library.models import Book


class Highlight(models.Model):
    class Colour(models.TextChoices):
        SAND = "sand"
        SAGE = "sage"
        SKY = "sky"
        ROSE = "rose"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    book = models.ForeignKey(Book, models.CASCADE, related_name="highlights")
    start_bid = models.CharField(max_length=16, blank=True)
    start_offset = models.IntegerField(default=0)
    end_bid = models.CharField(max_length=16, blank=True)
    end_offset = models.IntegerField(default=0)
    ordinal = models.IntegerField(default=0)
    text = models.TextField()
    colour = models.CharField(max_length=5, choices=Colour, default=Colour.SAND)
    note = models.TextField(blank=True)
    source = models.CharField(max_length=6, default="folio")
    # True when the passage could not be found again after the book was reprocessed.
    detached = models.BooleanField(default=False)
    # Kept as a marker so that a late edit from another device does not bring it back.
    deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        ordering = ["ordinal", "start_offset"]


class Clipping(models.Model):
    """One entry from My Clippings.txt. Unmatched entries stay here and stay visible."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="clippings")
    book = models.ForeignKey(Book, models.SET_NULL, null=True, blank=True, related_name="clippings")
    highlight = models.ForeignKey(Highlight, models.SET_NULL, null=True, blank=True)
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=300, blank=True)
    kind = models.CharField(max_length=10)
    location = models.CharField(max_length=60, blank=True)
    added = models.CharField(max_length=120, blank=True)
    text = models.TextField(blank=True)
    digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "digest"], name="one_clipping")]
        ordering = ["title", "id"]
