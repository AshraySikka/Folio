"""The shape every converter produces before anything is saved."""
import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufeff\ufffe\uffff]")
_LIGATURES = {c: unicodedata.normalize("NFKC", chr(c)) for c in range(0xFB00, 0xFB07)}


class IngestError(Exception):
    """A problem with the file itself. The message is shown to the reader and is not retried."""


def clean(text: str) -> str:
    return _CONTROL.sub("", text).translate(_LIGATURES)


@dataclass
class DraftBlock:
    type: str
    text: str = ""
    marks: list = field(default_factory=list)
    page: int | None = None
    extra: dict = field(default_factory=dict)
    bid: str = ""


@dataclass
class DraftChapter:
    title: str
    start: int
    kind: str = "body"


@dataclass
class DraftAsset:
    name: str
    key: str
    content_type: str
    width: int
    height: int


@dataclass
class Document:
    title: str = ""
    author: str = ""
    language: str = ""
    blocks: list[DraftBlock] = field(default_factory=list)
    chapters: list[DraftChapter] = field(default_factory=list)
    assets: list[DraftAsset] = field(default_factory=list)
    cover: bytes | None = None
    warnings: list[str] = field(default_factory=list)
    confidence: float = 1.0
    page_count: int = 0
    page_labels: dict = field(default_factory=dict)

    @property
    def word_count(self) -> int:
        return sum(len(block.text.split()) for block in self.blocks)


def assign_ids(blocks: list[DraftBlock]) -> None:
    """Ids come from the words, so the same paragraph keeps its id when a book is reprocessed."""
    seen: Counter = Counter()
    for block in blocks:
        if block.bid:
            continue
        basis = " ".join(block.text.split()).lower() or f"{block.type}:{block.extra.get('asset', '')}"
        count = seen[basis]
        seen[basis] += 1
        block.bid = hashlib.sha256(f"{basis}#{count}".encode()).hexdigest()[:12]


class RichText:
    """Joins styled fragments while keeping mark offsets correct."""

    def __init__(self):
        self.text = ""
        self.marks: list[dict] = []

    def add(self, text: str, runs=()):
        base = len(self.text)
        self.text += text
        for kind, start, end, *ref in runs:
            mark = {"t": kind, "s": base + start, "e": base + end}
            if ref:
                mark["ref"] = ref[0]
            last = next((m for m in reversed(self.marks) if m["t"] == kind), None)
            joined = last and last.get("ref") == mark.get("ref") and kind in ("em", "strong")
            if joined and not self.text[last["e"] : mark["s"]].strip():
                last["e"] = mark["e"]
            else:
                self.marks.append(mark)

    def drop_last(self, count: int):
        self.text = self.text[: len(self.text) - count]
        end = len(self.text)
        for mark in self.marks:
            mark["e"] = min(mark["e"], end)
        self.marks = [m for m in self.marks if m["e"] > m["s"]]
