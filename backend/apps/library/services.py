import io

from django.db import transaction
from django.utils import timezone
from PIL import Image

from config.errors import Problem

from .models import Block, Book, Chapter, Collection, Tag
from .storage import book_prefix, get_storage

MAX_COVER = 8 * 1024 * 1024


def accept_review(book: Book) -> None:
    if book.status == Book.Status.REVIEW:
        book.status = Book.Status.READY
        book.save(update_fields=["status"])


def rename_chapter(book: Book, chapter_id: int, title: str) -> None:
    if not book.chapters.filter(id=chapter_id).update(title=title.strip()[:500]):
        raise Problem("That chapter no longer exists.", status=404)


@transaction.atomic
def merge_chapter(book: Book, chapter_id: int) -> None:
    """Joins a chapter to the one before it."""
    chapters = list(book.chapters.select_for_update())
    index = next((i for i, c in enumerate(chapters) if c.id == chapter_id), None)
    if index is None:
        raise Problem("That chapter no longer exists.", status=404)
    if index == 0:
        raise Problem("The first chapter has nothing before it to join.")
    before, chapter = chapters[index - 1], chapters[index]
    before.end = chapter.end
    before.save(update_fields=["end"])
    chapter.delete()
    chapters_changed(book)


@transaction.atomic
def split_chapter(book: Book, chapter_id: int, bid: str, title: str) -> None:
    chapter = book.chapters.select_for_update().filter(id=chapter_id).first()
    block = book.blocks.filter(bid=bid).first()
    if chapter is None or block is None or not chapter.start < block.ordinal <= chapter.end:
        raise Problem("Choose a paragraph inside the chapter.")
    name = title.strip() or (block.text[:80] if block.type == "heading" else f"{chapter.title}, continued")
    Chapter.objects.create(book=book, title=name[:500], kind=chapter.kind, start=block.ordinal, end=chapter.end)
    chapter.end = block.ordinal - 1
    chapter.save(update_fields=["end"])
    chapters_changed(book)


def chapters_changed(book: Book) -> None:
    from apps.ask.index import forget_chapter_work

    book.content_version += 1
    book.save(update_fields=["content_version"])
    forget_chapter_work(book)


def set_cover(book: Book, upload) -> None:
    if upload.size > MAX_COVER:
        raise Problem("Choose a picture under 8 MB.")
    try:
        image = Image.open(upload)
        if image.format not in ("JPEG", "PNG", "WEBP"):
            raise Problem("Choose a JPEG, PNG or WebP picture.")
        image = image.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise Problem("This picture could not be read.") from error
    image.thumbnail((900, 1400))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=86, optimize=True)
    # A new name each time, because covers are cached for good.
    book.cover_key = f"{book_prefix(book)}cover-{int(timezone.now().timestamp())}.jpg"
    get_storage().write(book.cover_key, out.getvalue(), "image/jpeg")
    book.save(update_fields=["cover_key"])


def set_labels(book: Book, user, model: type[Collection] | type[Tag], names: list[str]) -> None:
    """Replaces a book's tags or collections by name, creating new ones as needed."""
    relation = book.tags if model is Tag else book.collections
    limit = model._meta.get_field("name").max_length
    wanted = list(dict.fromkeys(n.strip()[:limit] for n in names if n.strip()))
    relation.set([model.objects.get_or_create(owner=user, name=name)[0] for name in wanted])
    if model is Tag:
        Tag.objects.filter(owner=user, books=None).delete()


def block_payload(block: Block) -> dict:
    """Short keys, because a chapter is sent whole and kept offline."""
    data = {"id": block.bid, "n": block.ordinal, "t": block.type, "x": block.text}
    if block.marks:
        data["m"] = block.marks
    if block.page:
        data["p"] = block.page
    if block.extra:
        data["e"] = block.extra
    return data
