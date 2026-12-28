import json
import tempfile
import zipfile
from pathlib import Path

from django.db import transaction

from apps.annotations.serializers import ClippingSerializer, HighlightSerializer
from apps.annotations.services import as_markdown
from apps.ingest.models import Job
from apps.ingest.queue import enqueue
from apps.library.serializers import BookDetailSerializer
from apps.library.storage import MissingFile, get_storage
from apps.reader.views import BookmarkSerializer, ReadingDaySerializer, WordSerializer


def export_data(user):
    """Everything held about the reader, with their original files, as one archive."""
    target = tempfile.SpooledTemporaryFile(max_size=10 * 1024 * 1024)  # noqa: SIM115
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:

        def write(name, data):
            archive.writestr(name, json.dumps(data, indent=2, default=str, ensure_ascii=False))

        write("account.json", {
            "email": user.email, "joined": user.date_joined, "preferences": user.preferences,
            "ask_enabled": user.ask_enabled,
        })  # fmt: skip
        write("vocabulary.json", WordSerializer(user.words.select_related("book"), many=True).data)
        write("reading-days.json", ReadingDaySerializer(user.reading_days.all(), many=True).data)
        write("kindle-clippings.json", ClippingSerializer(user.clippings.select_related("book"), many=True).data)
        for book in user.books.all():
            folder = f"books/{book.title[:60].replace('/', '-')} {str(book.id)[:8]}"
            write(f"{folder}/book.json", BookDetailSerializer(book).data)
            write(f"{folder}/highlights.json", HighlightSerializer(book.highlights.filter(deleted=False), many=True).data)
            write(f"{folder}/bookmarks.json", BookmarkSerializer(book.bookmarks.all(), many=True).data)
            write(f"{folder}/ask.json", list(book.turns.values("created_at", "question", "answer")))
            archive.writestr(f"{folder}/notes.md", as_markdown(book))
            try:
                with tempfile.NamedTemporaryFile() as original:
                    get_storage().fetch(book.file_key, Path(original.name))
                    archive.write(original.name, f"{folder}/original.{book.format}", zipfile.ZIP_STORED)
            except MissingFile:
                pass
    target.seek(0)
    return target


@transaction.atomic
def delete_account(user) -> None:
    enqueue(Job.Kind.DELETE_FILES, payload={"prefix": f"users/{user.id}/"}, max_attempts=12)
    user.delete()
