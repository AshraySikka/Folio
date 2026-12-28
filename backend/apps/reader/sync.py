"""One batch endpoint for everything a reader changes, online or after being offline.

Every operation can be sent twice without harm. Results come back in order.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.annotations.models import Highlight
from apps.annotations.services import delete_highlight, put_highlight
from apps.library.models import Book

from .models import Bookmark, VocabularyWord
from .progress import record_position

REVIEW_DAYS = [0, 1, 3, 7, 16, 35, 80]


class PositionPayload(serializers.Serializer):
    bid = serializers.CharField(max_length=16)
    offset = serializers.IntegerField(min_value=0)
    reached_bid = serializers.CharField(max_length=16)
    from_bid = serializers.CharField(max_length=16, required=False, allow_blank=True)
    kind = serializers.ChoiceField(["turn", "jump", "open"])
    seconds = serializers.FloatField(min_value=0, max_value=36000, default=0)
    words = serializers.IntegerField(min_value=0, max_value=500000, default=0)


class HighlightPayload(serializers.Serializer):
    id = serializers.UUIDField()
    start_bid = serializers.CharField(max_length=16)
    start_offset = serializers.IntegerField(min_value=0)
    end_bid = serializers.CharField(max_length=16)
    end_offset = serializers.IntegerField(min_value=0)
    text = serializers.CharField(max_length=20000, trim_whitespace=False)
    colour = serializers.ChoiceField(Highlight.Colour.choices)
    note = serializers.CharField(max_length=20000, allow_blank=True, default="")
    # updated_at of the version this edit started from. Missing for a new highlight.
    base = serializers.DateTimeField(required=False, allow_null=True)


class BookmarkPayload(serializers.Serializer):
    id = serializers.UUIDField()
    bid = serializers.CharField(max_length=16)
    offset = serializers.IntegerField(min_value=0)
    snippet = serializers.CharField(max_length=200, allow_blank=True)


class IdPayload(serializers.Serializer):
    id = serializers.UUIDField()


class WordPayload(serializers.Serializer):
    id = serializers.UUIDField()
    word = serializers.CharField(max_length=100)
    definition = serializers.CharField(max_length=2000, allow_blank=True, default="")
    context = serializers.CharField(max_length=2000, allow_blank=True, default="")


class ReviewPayload(serializers.Serializer):
    id = serializers.UUIDField()
    known = serializers.BooleanField()


class Operation(serializers.Serializer):
    op = serializers.ChoiceField(
        ["position", "highlight.put", "highlight.delete", "bookmark.put", "bookmark.delete",
         "word.put", "word.review", "word.delete"]
    )  # fmt: skip
    book = serializers.UUIDField(required=False, allow_null=True)
    at = serializers.DateTimeField()
    data = serializers.DictField()


class SyncRequest(serializers.Serializer):
    operations = Operation(many=True, max_length=500)


class SyncResult(serializers.Serializer):
    ok = serializers.BooleanField()
    message = serializers.CharField(required=False)


def apply_all(user, operations: list[dict]) -> list[dict]:
    results = []
    for operation in operations:
        try:
            with transaction.atomic():
                apply(user, operation)
            results.append({"ok": True})
        except serializers.ValidationError:
            # A bad item must not block the rest of the queue.
            results.append({"ok": False, "message": "This change was not understood."})
        except (Book.DoesNotExist, LookupError):
            results.append({"ok": False, "message": "The book is no longer in your library."})
    return results


def parsed(serializer, data) -> dict:
    checked = serializer(data=data)
    checked.is_valid(raise_exception=True)
    return dict(checked.validated_data)


def apply(user, operation: dict) -> None:
    name, data, at = operation["op"], operation["data"], min(operation["at"], timezone.now())
    book = None
    if operation.get("book"):
        book = Book.objects.select_related("state", "boundary").get(id=operation["book"], owner=user)
    if name.startswith("word."):
        apply_word(user, book, name, data, at)
    elif book is None:
        raise LookupError
    elif name == "position":
        record_position(book, {**parsed(PositionPayload, data), "at": at})
    elif name == "highlight.put":
        put_highlight(book, parsed(HighlightPayload, data), at)
    elif name == "highlight.delete":
        delete_highlight(book, parsed(IdPayload, data)["id"], at)
    elif name == "bookmark.put":
        mark = parsed(BookmarkPayload, data)
        ordinal = book.blocks.filter(bid=mark["bid"]).values_list("ordinal", flat=True).first()
        if ordinal is None:
            raise LookupError
        if not Bookmark.objects.filter(id=mark["id"]).exists():
            Bookmark.objects.create(book=book, ordinal=ordinal, created_at=at, **mark)
    elif name == "bookmark.delete":
        book.bookmarks.filter(id=parsed(IdPayload, data)["id"]).delete()


def apply_word(user, book, name, data, at) -> None:
    if name == "word.put":
        item = parsed(WordPayload, data)
        item["word"] = item["word"].strip().lower()
        taken = VocabularyWord.objects.filter(id=item["id"]).exists()
        if not taken and not user.words.filter(word=item["word"]).exists():
            VocabularyWord.objects.create(owner=user, book=book, due_at=at, created_at=at, **item)
    elif name == "word.review":
        item = parsed(ReviewPayload, data)
        word = user.words.filter(id=item["id"]).first()
        if word:
            word.box = min(len(REVIEW_DAYS) - 1, word.box + 1) if item["known"] else 0
            word.due_at = at + (timedelta(days=REVIEW_DAYS[word.box]) if word.box else timedelta(minutes=10))
            word.save()
    else:
        user.words.filter(id=parsed(IdPayload, data)["id"]).delete()
