"""Where the reader is, and when to ask again."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.library.models import Book
from config.errors import Problem

from .models import Boundary


def last_ordinal(book: Book) -> int:
    return max(0, book.block_count - 1)


def furthest(book: Book) -> int:
    state = getattr(book, "state", None)
    return state.furthest if state else -1


def block_length(book: Book, ordinal: int) -> int:
    text = book.blocks.filter(ordinal=ordinal).values_list("text", flat=True).first()
    return len(text or "")


def set_to_ordinal(boundary: Boundary, ordinal: int) -> None:
    boundary.ordinal, boundary.offset = ordinal, block_length(boundary.book, ordinal)
    boundary.save()


def needs_question(book: Book) -> bool:
    """True before the first question of a session, and after a jump."""
    if not book.guard_on:
        return False
    boundary = getattr(book, "boundary", None)
    if boundary is None:
        return True
    if boundary.confirmed_at < timezone.now() - timedelta(hours=settings.ASK_SESSION_HOURS):
        return True
    state = getattr(book, "state", None)
    return bool(state and state.jumped_at and state.jumped_at > boundary.confirmed_at)


def resolve_answer(book: Book, answer: dict) -> tuple[int, int]:
    """Turns the reader's choice into (last block read, characters of it)."""
    if answer["kind"] == "finished":
        end = last_ordinal(book)
        return end, block_length(book, end)
    if answer["kind"] == "chapter":
        chapter = book.chapters.filter(id=answer.get("chapter_id")).first()
        if chapter is None:
            raise Problem("Choose a chapter.")
        return chapter.end, block_length(book, chapter.end)
    block = book.blocks.filter(bid=answer.get("bid", "")).first()
    if block is None:
        raise Problem("That place is no longer in the book.")
    return block.ordinal, min(len(block.text), answer.get("offset", len(block.text)))


@transaction.atomic
def set_boundary(book: Book, answer: dict) -> Boundary:
    ordinal, offset = resolve_answer(book, answer)
    tracked = furthest(book)
    margin = max(40, int(0.03 * book.block_count))
    if ordinal > tracked + margin and not answer.get("confirm"):
        raise Problem(
            "That is well past the furthest page opened here. Ask may then reveal what happens "
            "up to that point. Set it anyway?",
            "confirm_ahead",
            409,
        )
    # Boundaries move back when someone rereads. Turns that saw later text must go.
    book.turns.filter(max_used__gt=ordinal).delete()
    book.turns.filter(max_used=ordinal, limit=ordinal, limit_offset__gt=offset).delete()
    boundary, _ = Boundary.objects.update_or_create(
        book=book, defaults={"ordinal": ordinal, "offset": offset, "confirmed_at": timezone.now()}
    )
    return boundary


def effective_limit(book: Book) -> tuple[int, int]:
    """The limit every query is filtered by."""
    if not book.guard_on:
        end = last_ordinal(book)
        return end, block_length(book, end)
    boundary = getattr(book, "boundary", None)
    if boundary is None:
        raise Problem("Say where you are in the book first.", "needs_boundary", 409)
    return boundary.ordinal, boundary.offset


def label(book: Book, ordinal: int) -> str:
    """ "chapter title, page 112" using the printed page when it is known."""
    if ordinal >= last_ordinal(book):
        return "the end"
    chapter = book.chapters.filter(start__lte=ordinal, end__gte=ordinal).first()
    page = book.blocks.filter(ordinal__lte=ordinal).exclude(page=None).order_by("-ordinal").values_list("page", flat=True).first()
    place = f"page {book.page_labels.get(str(page), page)}" if page else f"{round(100 * ordinal / max(1, last_ordinal(book)))}%"
    title = (chapter.title if chapter else "") or "this chapter"
    return f"{title}, {place}"
