"""Search that knows how far the reader has got."""
import re

from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db.models import F, Q

from apps.annotations.models import Highlight
from apps.reader.progress import spoiler_limit

from .models import Book

RESULTS = 60


def snippet(text: str, query: str, width: int = 160) -> dict:
    words = [re.escape(w) for w in re.findall(r"\w+", query)]
    exact = re.search(re.escape(query.strip()), text, re.I)
    match = exact or (re.search(r"\b(" + "|".join(words) + ")", text, re.I) if words else None)
    at, end = (match.start(), match.end()) if match else (0, 0)
    start = max(0, at - width // 2)
    piece = text[start : at + width]
    return {
        "before": ("..." if start else "") + text[start:at],
        "match": text[at:end],
        "after": text[end : at + width] + ("..." if start + len(piece) < len(text) else ""),
        "offset": at,
    }


def text_matches(query: str) -> Q:
    return Q(search=SearchQuery(query, config="english", search_type="websearch")) | Q(text__icontains=query)


def search_book(book: Book, query: str, include_ahead: bool) -> dict:
    blocks = book.blocks.annotate(search=SearchVector("text", config="english")).filter(text_matches(query))
    limit = spoiler_limit(book)
    ahead = 0
    if limit is not None and not include_ahead:
        ahead = blocks.filter(ordinal__gt=limit).count()
        blocks = blocks.filter(ordinal__lte=limit)
    rows = blocks.order_by("ordinal").values("bid", "ordinal", "text", "page")[:RESULTS]
    results = [
        {"bid": r["bid"], "ordinal": r["ordinal"], "page": r["page"], **snippet(r["text"], query)} for r in rows
    ]
    return {"results": results, "hidden_ahead": ahead}


def search_library(user, query: str) -> dict:
    books = Book.objects.filter(owner=user, content_version__gt=0)
    titles = books.filter(Q(title__icontains=query) | Q(author__icontains=query))[:20]
    notes = (
        Highlight.objects.filter(book__owner=user, deleted=False)
        .filter(Q(text__icontains=query) | Q(note__icontains=query))
        .select_related("book")
        .order_by("-updated_at")[:20]
    )
    passages, hidden = [], 0
    for book in books.order_by(F("opened_at").desc(nulls_last=True)):
        if len(passages) >= RESULTS:
            break
        found = search_book(book, query, include_ahead=False)
        hidden += found["hidden_ahead"]
        for result in found["results"][:5]:
            passages.append({**result, "book_id": book.id, "book_title": book.title})
    return {
        "books": [{"id": b.id, "title": b.title, "author": b.author} for b in titles],
        "notes": [
            {"id": h.id, "book_id": h.book_id, "book_title": h.book.title, "text": h.text[:300],
             "note": h.note[:300], "bid": h.start_bid}
            for h in notes
        ],
        "passages": passages,
        "hidden_ahead": hidden,
    }  # fmt: skip
