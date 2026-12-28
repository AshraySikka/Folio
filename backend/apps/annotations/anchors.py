"""Finds passages again by their words, after reprocessing or from a Kindle export."""
import re
from bisect import bisect_right
from dataclasses import dataclass

_FOLD = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2014": "-", "\u2013": "-", "\u00ad": ""})


@dataclass
class Place:
    start_bid: str
    start_offset: int
    end_bid: str
    end_offset: int
    ordinal: int


class TextIndex:
    """The whole book as letters and digits only, with a way back to block and offset."""

    def __init__(self, book):
        self.blocks = list(book.blocks.order_by("ordinal").values_list("bid", "ordinal", "text"))
        self.starts, parts, total = [], [], 0
        for _, _, text in self.blocks:
            folded = squeeze(text)[0]
            self.starts.append(total)
            parts.append(folded)
            total += len(folded)
        self.text = "".join(parts)

    def find(self, passage: str, near: float | None = None) -> Place | None:
        wanted = squeeze(passage)[0]
        if len(wanted) < 3:
            return None
        found = [m.start() for m in re.finditer(re.escape(wanted), self.text)]
        length = len(wanted)
        if not found and len(wanted) > 60:
            # The ends may have changed. Anchor on the opening words instead.
            opening = wanted[:40]
            found = [m.start() for m in re.finditer(re.escape(opening), self.text)]
        if not found:
            return None
        target = near * len(self.text) if near is not None else 0
        start = min(found, key=lambda at: abs(at - target))
        return self.place(start, min(len(self.text), start + length))

    def place(self, start: int, end: int) -> Place:
        first = bisect_right(self.starts, start) - 1
        last = bisect_right(self.starts, end - 1) - 1
        begin = self._offset(first, start - self.starts[first])
        finish = self._offset(last, end - 1 - self.starts[last]) + 1
        return Place(self.blocks[first][0], begin, self.blocks[last][0], finish, self.blocks[first][1])

    def _offset(self, index: int, squeezed: int) -> int:
        positions = squeeze(self.blocks[index][2])[1]
        return positions[squeezed] if squeezed < len(positions) else len(self.blocks[index][2])


def squeeze(text: str) -> tuple[str, list[int]]:
    letters, positions = [], []
    for i, char in enumerate(text.translate(_FOLD) if "\u00ad" not in text else text):
        if char.isalnum():
            folded = char.lower()
            letters.append(folded[0])
            positions.append(i)
    return "".join(letters), positions


def capture_anchors(book) -> list[dict]:
    """Remembers words and rough places before the old text is replaced."""
    total = max(1, book.block_count)
    texts = dict(book.blocks.values_list("bid", "text"))
    anchors = []
    for item in book.highlights.filter(detached=False):
        anchors.append({"kind": "highlight", "item": item, "text": item.text, "near": item.ordinal / total})
    for item in book.bookmarks.all():
        text = texts.get(item.bid, "")
        anchors.append({"kind": "bookmark", "item": item, "text": text[item.offset :][:120] or text[:120], "near": item.ordinal / total})
    state = getattr(book, "state", None)
    if state:
        by_ordinal = dict(book.blocks.filter(ordinal__in=[state.furthest]).values_list("ordinal", "text"))
        text = texts.get(state.bid, "")
        anchors.append({
            "kind": "state", "item": state, "text": text[state.offset :][:120] or text[:120],
            "near": state.ordinal / total, "far": by_ordinal.get(state.furthest, "")[:120], "far_near": state.furthest / total,
        })  # fmt: skip
    boundary = getattr(book, "boundary", None)
    if boundary:
        text = book.blocks.filter(ordinal=boundary.ordinal).values_list("text", flat=True).first() or ""
        anchors.append({"kind": "boundary", "item": boundary, "text": text[:120], "near": boundary.ordinal / total})
    return anchors


def restore_anchors(book, anchors: list[dict]) -> None:
    index = TextIndex(book)
    last = len(index.blocks) - 1

    def nearest(fraction: float) -> tuple[str, int]:
        ordinal = max(0, min(last, int(fraction * last)))
        return index.blocks[ordinal][0], ordinal

    for anchor in anchors:
        item, place = anchor["item"], index.find(anchor["text"], anchor["near"])
        if anchor["kind"] == "highlight":
            if place is None:
                item.detached = True
            else:
                item.start_bid, item.start_offset = place.start_bid, place.start_offset
                item.end_bid, item.end_offset, item.ordinal = place.end_bid, place.end_offset, place.ordinal
        elif anchor["kind"] == "bookmark":
            item.bid, item.ordinal = (place.start_bid, place.ordinal) if place else nearest(anchor["near"])
            item.offset = place.start_offset if place else 0
        elif anchor["kind"] == "state":
            item.bid, item.ordinal = (place.start_bid, place.ordinal) if place else nearest(anchor["near"])
            item.offset = place.start_offset if place else 0
            item.reached = max(item.ordinal, min(item.reached, last))
            far = index.find(anchor["far"], anchor["far_near"])
            # When in doubt, round down. Too early is safe and too late is a spoiler.
            item.furthest_bid, item.furthest = (far.start_bid, far.ordinal) if far else nearest(anchor["far_near"] * 0.97)
        else:
            item.ordinal = place.ordinal if place else nearest(anchor["near"] * 0.97)[1]
            item.offset = 0 if not place else item.offset
        item.save()
