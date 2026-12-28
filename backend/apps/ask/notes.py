"""Story so far and characters, chapter by chapter, from text already read."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections, connection

from apps.library.models import Book

from . import prompts, spending
from .boundary import effective_limit
from .index import identifying
from .models import ChapterNotes
from .providers import ProviderError, get_provider

log = logging.getLogger("folio.ask")
MIN_WORDS = 120
_running: set = set()


def wanted_ranges(book: Book, limit: int, offset: int) -> list[tuple[int, int]]:
    """One range per chapter. The current chapter stops at the last block read in full."""
    ranges = []
    for chapter in book.chapters.filter(kind="body", start__lte=limit):
        end = chapter.end
        if end >= limit:
            whole = offset >= len(book.blocks.get(ordinal=limit).text)
            end = limit if whole else limit - 1
        if end >= chapter.start:
            ranges.append((chapter.start, end))
    return ranges


def existing_notes(book: Book) -> dict:
    """What can be shown now, and how much is still to be made."""
    limit, offset = effective_limit(book)
    chapters = {c.start: c.title for c in book.chapters.all()}
    # A row that ends past the boundary holds later text, so it is never read here.
    best: dict[int, ChapterNotes] = {}
    for row in book.chapter_notes.filter(end__lte=limit):
        best[row.start] = row
    wanted = wanted_ranges(book, limit, offset)
    missing = [r for r in wanted if r[0] not in best or best[r[0]].end < r[1]]
    return {
        "chapters": [
            {"start": s, "title": chapters.get(s, ""), "summary": n.summary, "characters": n.characters}
            for s, n in sorted(best.items())
            if n.summary
        ],
        "missing": len(missing),
        "working": book.id in _running,
    }


def start(book: Book) -> None:
    limit, offset = effective_limit(book)
    have = set(book.chapter_notes.values_list("start", "end"))
    todo = [r for r in wanted_ranges(book, limit, offset) if r not in have]
    if not todo or book.id in _running:
        return
    spending.check_budget(book.owner)
    if settings.ASK_INLINE:
        for item in todo:
            make(book, *item)
        return
    _running.add(book.id)
    threading.Thread(target=_make_all, args=(book, todo), daemon=True).start()


def _make_all(book, todo) -> None:
    def one(item):
        close_old_connections()
        try:
            make(book, *item)
        except Exception:
            log.exception("chapter notes failed")
        finally:
            connection.close()

    try:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(one, todo))
    finally:
        _running.discard(book.id)


def make(book: Book, start: int, end: int) -> None:
    rows = book.blocks.filter(ordinal__range=(start, end)).exclude(type="break").values_list("text", flat=True)
    text = "\n\n".join(t for t in rows if t.strip() and not identifying(book, t))
    summary, characters = "", []
    if len(text.split()) >= MIN_WORDS:
        spending.check_budget(book.owner)
        try:
            summary, characters = write_checked(book, text)
        except ProviderError:
            return  # not saved, so it is tried again next time
    ChapterNotes.objects.update_or_create(
        book=book, start=start, end=end, defaults={"summary": summary, "characters": characters}
    )


def write_checked(book: Book, text: str) -> tuple[str, list]:
    provider = get_provider()
    for _ in range(2):
        notes, spent = provider.complete(
            settings.NOTES_MODEL, prompts.NOTES_SYSTEM, prompts.fenced("text", text), prompts.NOTES_SCHEMA
        )
        spending.record(book.owner, "notes", spent)
        lines = [notes["summary"], *(f"{c['name']}: {c['about']}" for c in notes["characters"])]
        verdict, spent = provider.complete(
            settings.CHECK_MODEL,
            prompts.NOTES_CHECK_SYSTEM,
            prompts.fenced("text", text) + "\n\n" + prompts.fenced("notes", "\n".join(lines)),
            prompts.NOTES_CHECK_SCHEMA,
        )
        spending.record(book.owner, "check", spent)
        if verdict["supported"] and not verdict["hints_later"]:
            return notes["summary"].replace("\u2014", ", "), notes["characters"][:10]
    return "", []
