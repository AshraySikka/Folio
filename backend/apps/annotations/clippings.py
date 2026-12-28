"""Reads My Clippings.txt from a Kindle and places its highlights in the reader's books."""
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

from django.db import transaction
from django.utils import timezone

from apps.library.models import Book
from config.errors import Problem

from .anchors import TextIndex, squeeze
from .models import Clipping, Highlight

MAX_SIZE = 20 * 1024 * 1024

# Words for each kind in the languages Kindle ships with. Checked in this order.
KINDS = {
    "bookmark": "bookmark|lesezeichen|signet|marcador|segnalibro|bladwijzer|favorito|\u30d6\u30c3\u30af\u30de\u30fc\u30af|\u4e66\u7b7e|\u0437\u0430\u043a\u043b\u0430\u0434\u043a",
    "highlight": "highlight|markierung|surlignement|surlign|subrayado|evidenziazione|destaque|markering|"
    "\u30cf\u30a4\u30e9\u30a4\u30c8|\u6807\u6ce8|\u6a19\u8a3b|\u0432\u044b\u0434\u0435\u043b",
    "note": "note|notiz|nota|notitie|\u30e1\u30e2|\u7b14\u8bb0|\u7b46\u8a18|\u0437\u0430\u043c\u0435\u0442\u043a",
}
LOCATION = (
    r"location|loc\.|position|pos\.|emplacement|posici\u00f3n|posizione|posi\u00e7\u00e3o|locatie|"
    r"\u4f4d\u7f6e|\u043c\u0435\u0441\u0442\u043e|\u043c\u0435\u0441\u0442\u0435"
)


@dataclass
class Entry:
    title: str
    author: str
    kind: str
    location: str
    added: str
    text: str

    @property
    def digest(self) -> str:
        basis = "\n".join([self.title, self.kind, self.location, self.text])
        return hashlib.sha256(basis.encode()).hexdigest()

    @property
    def span(self) -> tuple[int, int] | None:
        numbers = [int(n) for n in re.findall(r"\d+", self.location)]
        if not numbers:
            return None
        first = numbers[0]
        last = numbers[1] if len(numbers) > 1 else first
        if last < first:  # older Kindles shorten ranges: 1406-07
            short = str(last)
            last = int(str(first)[: -len(short)] + short)
        return first, last


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        if encoding == "utf-16" and data[:2] not in (b"\xff\xfe", b"\xfe\xff"):
            continue
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def parse(data: bytes) -> list[Entry]:
    entries = []
    for part in re.split(r"^={6,}\s*$", decode(data).replace("\r\n", "\n"), flags=re.M):
        lines = part.replace("\ufeff", "").strip("\n").split("\n")
        if len(lines) < 2 or not lines[1].lstrip().startswith("-"):
            continue
        header = lines[1].lstrip("- ").strip()
        # The first section names the kind. Later sections hold location and date.
        sections = [s.strip() for s in header.split("|")]
        kind = next((k for k, words in KINDS.items() if re.search(words, sections[0], re.I)), None)
        if kind is None:
            continue
        title, author = split_title(lines[0].strip())
        located = next((s for s in sections if re.search(LOCATION, s, re.I)), sections[0])
        match = re.search(rf"(?:{LOCATION})\D*([\d-]+)", located, re.I) or re.search(r"(\d[\d-]*)", located)
        added = sections[-1] if len(sections) > 1 else ""
        text = "\n".join(lines[2:]).strip().replace("\x00", "")
        entries.append(Entry(title[:500], author[:300], kind, (match.group(1) if match else "")[:60], added[:120], text))
    return entries


def split_title(line: str) -> tuple[str, str]:
    match = re.match(r"^(.*)\(([^()]*(?:\([^()]*\)[^()]*)?)\)\s*$", line)
    if not match:
        return line, ""
    author = match.group(2).strip()
    if "," in author and ";" not in author:
        last, _, first = author.partition(",")
        author = f"{first.strip()} {last.strip()}"
    return match.group(1).strip(), author


def drop_superseded(entries: list[Entry]) -> list[Entry]:
    """Kindle writes a new entry each time a highlight is stretched. Keep the longest."""
    kept: list[Entry] = []
    groups = defaultdict(list)
    for entry in entries:
        if entry.kind == "highlight" and entry.text and entry.span:
            groups[entry.title].append(entry)
        else:
            kept.append(entry)
    for group in groups.values():
        chosen: list[Entry] = []
        for entry in sorted(group, key=lambda e: -len(e.text)):
            words = squeeze(entry.text)[0]
            start, end = entry.span
            covered = any(
                c.span[0] <= end and start <= c.span[1] and words in squeeze(c.text)[0] for c in chosen
            )
            if not covered:
                chosen.append(entry)
        kept += chosen
    return kept


def find_book(books: list[Book], title: str, author: str) -> Book | None:
    def plain(value):
        return squeeze(re.split(r"[:(\[]", value)[0])[0]

    best, score = None, 0.0
    for book in books:
        ratio = SequenceMatcher(None, plain(book.title), plain(title)).ratio()
        if author and book.author:
            surname = squeeze(author.split()[-1])[0]
            ratio += 0.1 if surname and surname in squeeze(book.author)[0] else -0.15
        if ratio > score:
            best, score = book, ratio
    return best if score >= 0.82 else None


@transaction.atomic
def import_clippings(user, data: bytes) -> dict:
    if len(data) > MAX_SIZE:
        raise Problem("This file is too large to be a clippings file.")
    entries = parse(data)
    if not entries:
        raise Problem("No Kindle clippings were found in this file. Choose My Clippings.txt from the Kindle.")
    unique = list({e.digest: e for e in drop_superseded(entries)}.values())
    known = set(user.clippings.values_list("digest", flat=True))
    fresh = [e for e in unique if e.digest not in known]
    Clipping.objects.bulk_create(
        Clipping(
            owner=user, title=e.title, author=e.author, kind=e.kind, location=e.location,
            added=e.added, text=e.text, digest=e.digest,
        )
        for e in fresh
    )  # fmt: skip
    placed = match_clippings(user)
    return {
        "read": len(entries),
        "new": len(fresh),
        "placed": placed,
        "unmatched": user.clippings.filter(highlight=None).exclude(kind="bookmark").count(),
    }


def match_clippings(user) -> int:
    """Places every waiting clipping it can. Also runs after a new book is added."""
    waiting = list(user.clippings.filter(highlight=None).exclude(kind="bookmark").order_by("id"))
    books = list(Book.objects.filter(owner=user, content_version__gt=0))
    groups = defaultdict(list)
    for clipping in waiting:
        groups[(clipping.title, clipping.author)].append(clipping)
    placed = 0
    for (title, author), clippings in groups.items():
        book = find_book(books, title, author)
        if book is not None:
            placed += place_group(book, TextIndex(book), clippings)
    return placed


def place_group(book: Book, index: TextIndex, clippings) -> int:
    placed = 0
    now = timezone.now()
    for clipping in clippings:
        clipping.book = book
        if clipping.kind != "highlight":
            continue
        place = index.find(clipping.text)
        if place:
            clipping.highlight = Highlight.objects.create(
                book=book, text=clipping.text, source="kindle", created_at=now, updated_at=now, **vars(place)
            )
            placed += 1
    for clipping in clippings:
        if clipping.kind == "note":
            host = note_host(clipping, clippings, book)
            if host:
                host.note = f"{host.note}\n{clipping.text}".strip()
                host.save(update_fields=["note"])
                clipping.highlight = host
                placed += 1
    Clipping.objects.bulk_update(clippings, ["book", "highlight"])
    return placed


def note_host(note, clippings, book) -> Highlight | None:
    """A Kindle note carries the location where its highlight ends."""
    at = Entry("", "", "", note.location, "", "").span
    if at is None:
        return None
    earlier = book.clippings.filter(kind="highlight", title=note.title).exclude(highlight=None)
    for item in [*clippings, *earlier.select_related("highlight")]:
        span = Entry("", "", "", item.location, "", "").span
        if item.kind == "highlight" and item.highlight and span and span[0] <= at[0] <= span[1]:
            return item.highlight
    return None
