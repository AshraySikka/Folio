"""Finds passages. The boundary is part of every query, before any ranking happens."""
from collections import defaultdict
from dataclasses import dataclass

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from pgvector.django import CosineDistance

from apps.library.models import Book

from . import spending
from .index import SKIPPED_TYPES, ensure_chunks, identifying
from .providers import ProviderError, get_provider

CANDIDATES = 12
KEEP = 9
MAX_CHARACTERS = 26000
RECENT_BLOCKS = 14


@dataclass
class Passage:
    bid: str
    ordinal: int
    text: str
    group: int


def retrieve(book: Book, question: str, limit: tuple[int, int]) -> list[Passage]:
    ensure_chunks(book)
    ordinal, _ = limit
    # Only chunks that end before the boundary block can be ranked. The chunk that straddles it
    # was embedded with later words in it, so it is left out here and read directly below.
    allowed = book.chunks.filter(end__lt=ordinal)
    scores: dict[int, float] = defaultdict(float)
    ranges: dict[int, tuple[int, int]] = {}

    def vote(chunks):
        for rank, chunk in enumerate(chunks):
            scores[chunk.id] += 1 / (30 + rank)
            ranges[chunk.id] = (chunk.start, chunk.end)

    vote(by_meaning(book, question, allowed))
    vote(by_words(book, question, allowed, ordinal))
    best = sorted(scores, key=scores.get, reverse=True)[:KEEP]
    return read_passages(book, [ranges[i] for i in best], limit)


def by_meaning(book, question, allowed):
    provider = get_provider()
    ready = allowed.exclude(embedding=None)
    if not provider.can_embed or not ready.exists():
        return []
    try:
        vectors, spent = provider.embed([question], "query")
    except ProviderError:
        return []  # word search still works
    spending.record(book.owner, "embed", spent)
    return list(ready.order_by(CosineDistance("embedding", vectors[0]))[:CANDIDATES])


def by_words(book, question, allowed, ordinal):
    words = [w for w in "".join(c if c.isalnum() else " " for c in question).split() if len(w) > 2]
    if not words:
        return []
    query = SearchQuery(" OR ".join(words[:24]), config="english", search_type="websearch")
    hits = (
        book.blocks.filter(ordinal__lt=ordinal)
        .annotate(search=SearchVector("text", config="english"))
        .filter(search=query)
        .annotate(rank=SearchRank(SearchVector("text", config="english"), query))
        .order_by("-rank", "-ordinal")
        .values_list("ordinal", flat=True)[: CANDIDATES * 2]
    )
    found = []
    for at in hits:
        chunk = allowed.filter(start__lte=at, end__gte=at).first()
        if chunk and chunk not in found:
            found.append(chunk)
    return found[:CANDIDATES]


def read_passages(book, ranges, limit) -> list[Passage]:
    ordinal, offset = limit
    # What was just read is always supplied, cut at the exact character.
    chapter = book.chapters.filter(start__lte=ordinal, end__gte=ordinal).first()
    recent_start = max(chapter.start if chapter else 0, ordinal - RECENT_BLOCKS)
    groups = [(recent_start, ordinal), *ranges]
    passages: dict[int, Passage] = {}
    used = 0
    for number, (start, end) in enumerate(groups):
        rows = book.blocks.filter(ordinal__range=(start, min(end, ordinal)), ordinal__lte=ordinal)
        for block in rows.exclude(type__in=SKIPPED_TYPES):
            text = block.text[:offset] if block.ordinal == ordinal else block.text
            if not text.strip() or block.ordinal in passages or identifying(book, text):
                continue
            if used + len(text) > MAX_CHARACTERS and passages:
                break
            used += len(text)
            passages[block.ordinal] = Passage(block.bid, block.ordinal, text, number)
    return [passages[key] for key in sorted(passages)]
