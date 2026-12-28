"""Saves a converted book in one transaction and carries the reader's marks across versions."""
from django.db import transaction
from django.utils import timezone

from apps.library.models import Asset, Block, Book, Chapter
from apps.library.storage import book_prefix, get_storage

from .covers import draw_cover
from .document import Document, assign_ids

# Raise this when conversion improves. Books with a lower number can be reprocessed.
PIPELINE_VERSION = 1


def save_document(book: Book, doc: Document) -> None:
    from apps.annotations.anchors import capture_anchors, restore_anchors
    from apps.ask.index import forget_chapter_work

    assign_ids(doc.blocks)
    first_time = book.content_version == 0
    title = doc.title or book.title
    author = doc.author
    if not first_time:
        title, author = book.title, book.author
    cover_key = book.cover_key
    if first_time or not cover_key:
        cover_key = f"{book_prefix(book)}cover-{int(timezone.now().timestamp())}.jpg"
        get_storage().write(cover_key, doc.cover or draw_cover(title, author), "image/jpeg")

    with transaction.atomic():
        anchors = [] if first_time else capture_anchors(book)
        book.blocks.all().delete()
        book.chapters.all().delete()
        book.assets.all().delete()
        Block.objects.bulk_create(
            [
                Block(
                    book=book, bid=b.bid, ordinal=i, type=b.type, text=b.text, marks=b.marks,
                    page=b.page, extra=b.extra,
                )
                for i, b in enumerate(doc.blocks)
            ],
            batch_size=1000,
        )  # fmt: skip
        ends = [c.start - 1 for c in doc.chapters[1:]] + [len(doc.blocks) - 1]
        Chapter.objects.bulk_create(
            Chapter(book=book, title=c.title, kind=c.kind, start=c.start, end=end)
            for c, end in zip(doc.chapters, ends, strict=True)
        )
        Asset.objects.bulk_create(
            Asset(book=book, name=a.name, key=a.key, content_type=a.content_type, width=a.width, height=a.height)
            for a in doc.assets
        )
        Book.objects.filter(id=book.id).update(
            title=title[:500],
            author=author[:500],
            language=doc.language,
            page_count=doc.page_count,
            page_labels=doc.page_labels,
            word_count=doc.word_count,
            block_count=len(doc.blocks),
            confidence=doc.confidence,
            warnings=doc.warnings,
            pipeline_version=PIPELINE_VERSION,
            content_version=book.content_version + 1,
            cover_key=cover_key,
            mode=book.mode if not first_time else ("original" if doc.confidence < 0.7 and book.format == "pdf" else "text"),
            status=Book.Status.REVIEW if first_time else Book.Status.READY,
            error="",
        )
        book.refresh_from_db()
        if anchors:
            restore_anchors(book, anchors)
        if not first_time:
            forget_chapter_work(book)
