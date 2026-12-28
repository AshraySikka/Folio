"""Cuts a book into chunks and embeds each one once."""
import hashlib

from django.db import transaction

from apps.library.models import Book

from . import spending
from .models import Chunk
from .providers import ProviderError, get_provider

CHUNK_WORDS = 260
BATCH = 64
SKIPPED_TYPES = ("break",)


def identifying(book: Book, text: str) -> bool:
    """Title pages would tell the model which book this is."""
    plain = " ".join(text.lower().split())
    title, author = book.title.lower().strip(), book.author.lower().strip()
    return len(plain) < 300 and (plain in (title, author) or (len(author) > 4 and author in plain))


def plan_chunks(book: Book) -> list[tuple[int, int, str]]:
    """(first block, last block, text). A chunk never crosses a chapter."""
    plans = []
    for chapter in book.chapters.exclude(kind="front"):
        start, words, texts, last = None, 0, [], None
        rows = book.blocks.filter(ordinal__range=(chapter.start, chapter.end)).exclude(type__in=SKIPPED_TYPES)
        for ordinal, text in rows.values_list("ordinal", "text").iterator():
            if not text.strip() or identifying(book, text):
                continue
            count = len(text.split())
            if start is not None and words + count > CHUNK_WORDS * 1.4:
                plans.append((start, last, "\n".join(texts)))
                start, words, texts = None, 0, []
            start = ordinal if start is None else start
            words, last = words + count, ordinal
            texts.append(text)
            if words >= CHUNK_WORDS:
                plans.append((start, last, "\n".join(texts)))
                start, words, texts = None, 0, []
        if start is not None:
            plans.append((start, last, "\n".join(texts)))
    return plans


def ensure_chunks(book: Book) -> None:
    """Chunks without vectors already allow word search, so Ask works while embedding runs."""
    if book.chunks.exists():
        return
    rebuild_chunks(book)


@transaction.atomic
def rebuild_chunks(book: Book, known: dict | None = None) -> None:
    known = known or {}
    book.chunks.all().delete()
    rows = []
    for start, end, text in plan_chunks(book):
        digest = hashlib.sha256(text.encode()).hexdigest()
        vector, model = known.get(digest, (None, ""))
        rows.append(Chunk(book=book, start=start, end=end, digest=digest, embedding=vector, model=model))
    Chunk.objects.bulk_create(rows, batch_size=200)


def refresh_chunks(book: Book) -> None:
    """After the text or chapters change. Vectors for unchanged text are kept, not bought again."""
    known = {
        c.digest: (c.embedding, c.model) for c in book.chunks.exclude(embedding=None)
    }
    if book.chunks.exists():
        rebuild_chunks(book, known)


def forget_chapter_work(book: Book) -> None:
    book.chapter_notes.all().delete()
    refresh_chunks(book)


def embed_book(book: Book, progress=lambda value, detail: None) -> None:
    provider = get_provider()
    ensure_chunks(book)
    if not provider.can_embed or not book.owner.ask_enabled:
        return
    waiting = list(book.chunks.filter(embedding=None))
    for at in range(0, len(waiting), BATCH):
        batch = waiting[at : at + BATCH]
        spending.check_budget(book.owner)
        vectors, spent = provider.embed([chunk_text(book, c) for c in batch], "document")
        if len(vectors) != len(batch):
            raise ProviderError("The search service gave an incomplete reply.")
        spending.record(book.owner, "embed", spent)
        for chunk, vector in zip(batch, vectors, strict=True):
            chunk.embedding, chunk.model = vector, spent.model
        # Saved batch by batch, so a stopped job never pays twice.
        Chunk.objects.bulk_update(batch, ["embedding", "model"])
        progress((at + len(batch)) / len(waiting), f"{at + len(batch)} of {len(waiting)} passages")


def chunk_text(book: Book, chunk: Chunk) -> str:
    rows = book.blocks.filter(ordinal__range=(chunk.start, chunk.end)).exclude(type__in=SKIPPED_TYPES)
    return "\n".join(t for t in rows.values_list("text", flat=True) if t.strip() and not identifying(book, t))


def request_embedding(book: Book) -> None:
    from apps.ingest import queue
    from apps.ingest.models import Job

    if not get_provider().can_embed or not book.owner.ask_enabled:
        return
    if book.chunks.exists() and not book.chunks.filter(embedding=None).exists():
        return
    if book.jobs.filter(kind=Job.Kind.EMBED, status__in=["queued", "running"]).exists():
        return
    queue.enqueue(Job.Kind.EMBED, book, max_attempts=3)
