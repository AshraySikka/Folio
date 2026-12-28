import re

from django.conf import settings
from django.db import transaction

from apps.library.models import Book
from apps.library.storage import MissingFile, book_prefix, get_storage
from config.errors import Problem

from . import queue
from .models import Job, PageCache

CONTENT_TYPES = {"pdf": "application/pdf", "epub": "application/epub+zip"}
KINDLE_FILES = {"azw", "azw3", "kfx", "mobi", "kcr", "azw4", "prc"}


def start_upload(user, file_name: str, size: int) -> tuple[Book, str, str]:
    suffix = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if suffix in KINDLE_FILES:
        raise Problem(
            "Kindle files cannot be imported. For titles sold without DRM, Amazon offers an EPUB "
            "or PDF download. See Import from Kindle."
        )
    if suffix not in CONTENT_TYPES:
        raise Problem("Choose a PDF or EPUB file.")
    if size <= 0:
        raise Problem("This file is empty.")
    if size > settings.MAX_UPLOAD_BYTES:
        raise Problem(f"This file is over the {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    title = re.sub(r"[_\s]+", " ", file_name.rsplit(".", 1)[0]).strip() or "Untitled"
    book = Book(owner=user, title=title[:500], format=suffix, file_name=file_name[:300], file_size=size)
    book.file_key = f"{book_prefix(book)}original.{suffix}"
    book.save()
    url = get_storage().upload_url(book.file_key, CONTENT_TYPES[suffix], size)
    return book, url, CONTENT_TYPES[suffix]


def finish_upload(book: Book) -> Job:
    if book.status != Book.Status.UPLOADING:
        raise Problem("This upload is already finished.")
    try:
        size = get_storage().size(book.file_key)
    except MissingFile as error:
        raise Problem("The upload did not arrive. Please try again.") from error
    if size > settings.MAX_UPLOAD_BYTES or size != book.file_size:
        delete_book(book)
        raise Problem("The uploaded file is not the one that was announced. Please try again.")
    with transaction.atomic():
        book.status = Book.Status.PROCESSING
        book.save(update_fields=["status"])
        return queue.enqueue(Job.Kind.INGEST, book)


def reprocess(book: Book) -> Job:
    if book.jobs.filter(kind=Job.Kind.INGEST, status__in=["queued", "running"]).exists():
        raise Problem("This book is already being converted.")
    with transaction.atomic():
        PageCache.objects.filter(book=book).delete()
        if book.content_version == 0:
            Book.objects.filter(id=book.id).update(status=Book.Status.PROCESSING, error="")
        return queue.enqueue(Job.Kind.INGEST, book)


def delete_book(book: Book) -> None:
    """Rows and vectors go now by cascade. Files go in a job that retries until they are gone."""
    with transaction.atomic():
        queue.enqueue(Job.Kind.DELETE_FILES, payload={"prefix": book_prefix(book)}, max_attempts=12)
        book.delete()
