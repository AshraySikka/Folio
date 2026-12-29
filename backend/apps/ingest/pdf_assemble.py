"""Turns positioned lines from every page into paragraphs, headings, notes and chapters."""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from statistics import median

from .document import Document, DraftBlock, DraftChapter, RichText
from .pdf_pages import PAGE_LABEL

TERMINAL = re.compile(r"[.!?:;\u2026]['\"\u2019\u201d)\]]*$")
BULLET = re.compile(r"^(?:[\u2022\u25aa\u25cf\u2023\u25e6*]|\(?\d{1,2}[.)]|\(?[a-z]\))\s+\S")
CAPTION = re.compile(r"^(fig(ure|\.)?|plate|table|map|illustration|chart|diagram)\b", re.I)
NOTE_START = re.compile(r"^(\d{1,3}|[*\u2020\u2021\u00a7])[.)]?\s*(?=\S)")
WORD = re.compile(r"[A-Za-z\u00c0-\u024f]+(?:-[A-Za-z\u00c0-\u024f]+)*")
ROMAN = r"(?:[ivxlc]+)"
NUMBER_WORDS = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    "sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|the first|the last"
)
CHAPTER = re.compile(
    rf"^(chapter|letter|book|part|canto|act|volume|section)\s+(\d+|{ROMAN}|{NUMBER_WORDS})\b", re.I
)
NAMED = re.compile(
    r"^(prologue|epilogue|introduction|preface|foreword|afterword|conclusion|abstract|references|"
    r"bibliography|acknowledge?ments?|appendix(\s+\w+)?|notes|index|glossary|contents|"
    r"table of contents|dedication|works cited)\.?$",
    re.I,
)
BARE_NUMBER = re.compile(rf"^(\d{{1,3}}|{ROMAN})\.?$", re.I)
FRONT = re.compile(r"^(contents|table of contents|dedication|copyright|title page|list of)", re.I)
BACK = re.compile(r"^(index|bibliography|references|notes|works cited|about the author|glossary)", re.I)
MAX_CHAPTER_WORDS = 14000


@dataclass
class Line:
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    cl: float
    cr: float
    column: int
    text: str
    runs: list
    page: int = 0

    @property
    def indent(self):
        return self.x0 - self.cl

    @property
    def full(self):
        """How much of its column the line fills, from 0 to 1."""
        return (self.x1 - self.cl) / max(1, self.cr - self.cl)

    @property
    def centred(self):
        left, right = self.x0 - self.cl, self.cr - self.x1
        return left > self.size and abs(left - right) < max(self.size * 1.5, 0.12 * (self.cr - self.cl))

    def covered_by(self, kind):
        marked = sum(e - s for k, s, e in self.runs if k == kind)
        return marked / max(1, len(self.text)) > 0.8


@dataclass
class Page:
    number: int
    width: float
    height: float
    lines: list[Line]
    figures: list[dict]
    ocr: bool
    confidence: float


@dataclass
class Paragraph:
    kind: str
    lines: list[Line] = field(default_factory=list)
    figure: dict | None = None
    page: int = 0
    caption: str = ""


def load_page(number: int, data: dict) -> Page:
    lines = [Line(*row, page=number) for row in data["lines"]]
    return Page(number, data["w"], data["h"], lines, data["figs"], data["ocr"], data["conf"])


def assemble(raw_pages: list[dict], outline: list, meta: dict) -> Document:
    pages = [load_page(i + 1, data) for i, data in enumerate(raw_pages)]
    doc = Document(page_count=len(pages))
    settle_ocr_sizes(pages)
    body = body_size(pages)
    removed = strip_running_lines(pages, doc.page_labels, body)
    if removed:
        doc.warnings.append(f"Removed {plural(removed, 'repeated header, footer or page number', 'repeated headers, footers and page numbers')}.")
    vocabulary = collect_words(pages)
    join_drop_caps(pages, body, vocabulary)
    indented = uses_indents(pages, body)
    paragraphs: list[Paragraph] = []
    for page in pages:
        add_page(paragraphs, page, body, indented)
    build_blocks(doc, paragraphs, body, vocabulary)
    detect_chapters(doc, outline)
    describe_quality(doc, pages)
    guess_identity(doc, meta, paragraphs)
    return doc


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def settle_ocr_sizes(pages) -> None:
    """OCR measures ink, so line heights wobble. Lines near the usual size are given that size."""
    sizes = [line.size for page in pages if page.ocr for line in page.lines if len(line.text) > 25]
    if not sizes:
        return
    usual = median(sizes)
    for page in pages:
        for line in page.lines if page.ocr else []:
            if 0.72 * usual < line.size < 1.3 * usual:
                line.size = usual


def body_size(pages) -> float:
    weights: Counter = Counter()
    for page in pages:
        for line in page.lines:
            weights[round(line.size * 2) / 2] += len(line.text)
    return weights.most_common(1)[0][0] if weights else 12.0


# Drop caps


DROP_CAP = re.compile(r"^['\"\u2018\u201c]?[A-Z\u00c0-\u00de]$")


def join_drop_caps(pages, body: float, vocabulary) -> None:
    """A chapter's oversized first letter is its own line in the PDF. Put it back on its word."""
    for page in pages:
        for cap in [l for l in page.lines if l.size > 1.8 * body and DROP_CAP.match(l.text)]:
            beside_cap = [
                l
                for l in page.lines
                if l is not cap
                and l.size < 0.6 * cap.size
                and -0.2 * cap.size < l.x0 - cap.x1 < 0.6 * cap.size
                and cap.y0 - 0.5 * body < (l.y0 + l.y1) / 2 < cap.y1 + 0.3 * body
            ]
            if not beside_cap:
                continue
            first = min(beside_cap, key=lambda l: l.y0)
            word = WORD.match(first.text)
            rest = word.group().lower() if word else ""
            # "A man" keeps its space. "A" followed by "fter" does not get one.
            apart = (
                cap.text[-1] in "AIO"
                and len(rest) > 2
                and rest in vocabulary
                and cap.text[-1].lower() + rest not in vocabulary
            )
            prefix = cap.text + (" " if apart else "")
            first.text = prefix + first.text
            first.runs = [[k, s + len(prefix), e + len(prefix)] for k, s, e in first.runs]
            # Lines wrapped around the letter are not indented paragraphs.
            for line in beside_cap:
                line.x0 = cap.x0
            page.lines.remove(cap)


# Repeated headers, footers and page numbers


def strip_running_lines(pages, labels: dict, body: float) -> int:
    edges = []
    for page in pages:
        lines = sorted(page.lines, key=lambda l: l.y0)
        top = [l for l in lines[:2] if l.y1 < 0.14 * page.height]
        bottom = [l for l in lines[-2:] if l.y0 > 0.86 * page.height]
        edges.append(("top", page, top))
        edges.append(("bottom", page, bottom))

    def shape(text):
        """The text without the page number at either end."""
        return re.sub(r"^\W*(\d+|[ivxlc]+)\b\W*|\W*\b(\d+|[ivxlc]+)\W*$", "", text.lower()).strip()

    counts = Counter((band, shape(l.text)) for band, _, lines in edges for l in lines)
    needed = max(3, min(8, 0.08 * len(pages)))
    exact = Counter((band, l.text) for band, _, lines in edges for l in lines)
    removed = 0
    numbered = sum(1 for _, _, lines in edges for l in lines if PAGE_LABEL.match(l.text))
    for band, page, lines in edges:
        for line in lines:
            if line.size > 1.12 * body and exact[(band, line.text)] < needed:
                continue  # a chapter opening at the top of its page
            repeated = counts[(band, shape(line.text))] >= needed and shape(line.text)
            is_number = PAGE_LABEL.match(line.text) and numbered >= 3
            if not (repeated or is_number):
                continue
            digits = re.findall(r"\d{1,4}", line.text) or (
                [line.text.strip(" -[]()")] if PAGE_LABEL.match(line.text) else []
            )
            if digits:
                labels.setdefault(str(page.number), digits[-1] if band == "bottom" else digits[0])
            page.lines.remove(line)
            removed += 1
    return removed


# Lines into paragraphs


def collect_words(pages) -> Counter:
    words: Counter = Counter()
    for page in pages:
        for line in page.lines:
            found = WORD.findall(line.text)
            if line.text.endswith("-"):
                found = found[:-1]
            words.update(w.lower() for w in found)
    return words


def uses_indents(pages, body) -> bool:
    starts = indents = 0
    for page in pages:
        for before, line in zip(page.lines, page.lines[1:], strict=False):
            if before.column != line.column or not TERMINAL.search(before.text) or before.full > 0.85:
                continue
            starts += 1
            indents += 0.5 * body < line.indent < 5 * body
    return starts > 0 and indents / starts > 0.4


def add_page(paragraphs, page: Page, body: float, indented: bool) -> None:
    lines, notes = split_footnotes(page, body)
    figures = sorted(page.figures, key=lambda f: f["box"][1])
    captions = {id(f): take_caption(lines, f, body) for f in figures}
    leading = page_leading(lines, body)
    is_list_page = sum(1 for l in lines if re.search(r"\s\.*\s*(\d{1,4}|[ivxlc]+)$", l.text)) >= max(5, 0.5 * len(lines))
    # A sentence can run past the notes and figures at the foot of the page before.
    previous = next((p for p in reversed(paragraphs[-12:]) if p.kind not in ("footnote", "figure")), None)
    first_text = True
    for line in lines:
        while figures and figures[0]["box"][1] < line.y0 and not beside(figures[0], line):
            add_figure(paragraphs, figures.pop(0), captions, page)
        kind = line_kind(line, body)
        last = previous.lines[-1] if previous and previous.lines else None
        if first_text and last is not None:
            joins = kind == previous.kind == "paragraph" and carries_over(last, line, body, indented)
        else:
            joins = (
                last is not None
                and previous is paragraphs[-1]
                and not is_list_page
                and same_paragraph(previous, last, line, kind, leading, body, indented)
            )
        if joins:
            previous.lines.append(line)
        else:
            previous = Paragraph(kind, [line], page=page.number)
            paragraphs.append(previous)
        first_text = False
    for figure in figures:
        add_figure(paragraphs, figure, captions, page)
    for note in notes:
        paragraphs.append(Paragraph("footnote", note, page=page.number))


def beside(figure, line) -> bool:
    return line.y0 < figure["box"][3] and (line.x0 > figure["box"][2] or line.x1 < figure["box"][0])


def add_figure(paragraphs, figure, captions, page):
    paragraphs.append(
        Paragraph("figure", figure=figure, page=page.number, caption=captions[id(figure)])
    )


def take_caption(lines, figure, body) -> str:
    x0, y0, x1, y1 = figure["box"]
    below = [l for l in lines if 0 <= l.y0 - y1 < 2.6 * body and l.x1 > x0 and l.x0 < x1]
    above = [l for l in lines if 0 <= y0 - l.y1 < 2.2 * body and l.x1 > x0 and l.x0 < x1]
    for group, by_pattern in ((below, False), (above, True)):
        if not group:
            continue
        start = min(group, key=lambda l: l.y0) if group is below else max(group, key=lambda l: l.y0)
        looks = bool(CAPTION.match(start.text))
        italic = start.covered_by("em") and start.size <= 1.1 * body
        looks = looks or (not by_pattern and (start.size < 0.93 * body or italic))
        if not looks:
            continue
        taken = [start]
        index = lines.index(start)
        for line in lines[index + 1 : index + 6]:
            close = 0 <= line.y0 - taken[-1].y1 < 0.6 * line.size + 2
            if close and abs(line.size - start.size) < 0.6 and line.column == start.column:
                taken.append(line)
            else:
                break
        for line in taken:
            lines.remove(line)
        return " ".join(l.text for l in taken)
    return ""


def split_footnotes(page: Page, body):
    """Small text at the foot of the page that opens with a marker."""
    lines = list(page.lines)
    columns = defaultdict(list)
    for line in lines:
        columns[line.column].append(line)
    notes: list[list[Line]] = []
    for column in columns.values():
        tail: list[Line] = []
        for line in reversed(column):
            if line.size < 0.93 * body and line.y0 > 0.4 * page.height:
                tail.insert(0, line)
            else:
                break
        first = next((i for i, l in enumerate(tail) if NOTE_START.match(l.text)), None)
        if first is None or len(tail) == len(column):
            continue
        for line in tail[first:]:
            if NOTE_START.match(line.text) or not notes:
                notes.append([])
            notes[-1].append(line)
            lines.remove(line)
    return lines, notes


def page_leading(lines, body) -> float:
    steps = [
        b.y1 - a.y1
        for a, b in zip(lines, lines[1:], strict=False)
        if a.column == b.column and 0 < b.y1 - a.y1 < 3 * body
    ]
    return median(steps) if steps else 1.3 * body


def line_kind(line: Line, body: float) -> str:
    text = line.text.strip()
    if len(text) > 160 or not re.search(r"\w", text):
        return "break" if not re.search(r"\w", text) else "paragraph"
    if CHAPTER.match(text) and len(text) < 90 and (line.centred or line.size > 1.05 * body or line.covered_by("strong") or line.full < 0.6):
        return "heading"
    if line.size > 1.18 * body and len(text) < 120 and len(text) > 1:
        return "heading"
    if NAMED.match(text) and (line.centred or line.covered_by("strong") or text.isupper() or line.size > 1.05 * body):
        return "heading"
    if BARE_NUMBER.match(text) and line.centred:
        return "heading"
    short = line.full < 0.8 and len(text) < 80 and not TERMINAL.search(text)
    if short and (line.covered_by("strong") or (text.isupper() and line.centred and len(text) > 3)):
        return "heading"
    return "paragraph"


def carries_over(last: Line, line: Line, body, indented) -> bool:
    """Whether the first line of a page or column continues the paragraph before it."""
    if abs(last.size - line.size) > 0.12 * body or BULLET.match(line.text):
        return False
    if last.text.endswith("-") or not TERMINAL.search(last.text):
        return True
    return indented and line.indent < 0.5 * body and last.full > 0.85


def same_paragraph(paragraph, last, line, kind, leading, body, indented) -> bool:
    if kind != paragraph.kind or kind == "break":
        return False
    if last.column != line.column:
        return kind == "paragraph" and carries_over(last, line, body, indented)
    if kind == "heading":
        return abs(last.size - line.size) < 0.1 * body and line.y0 - last.y1 < 0.7 * line.size and not CHAPTER.match(line.text)
    if abs(last.size - line.size) > 0.14 * body:
        return False
    if line.y1 - last.y1 > 1.4 * leading:
        return False
    if BULLET.match(line.text) and (TERMINAL.search(last.text) or BULLET.match(paragraph.lines[0].text)):
        return False
    opens = indented and line.indent > 0.5 * body and paragraph.lines[-1] is paragraph.lines[0]
    if opens and last.indent > 0.5 * body and (TERMINAL.search(last.text) or last.full < 0.8):
        return False
    stepped_in = line.indent - last.indent
    if 0.5 * body < stepped_in < 6 * body and not BULLET.match(paragraph.lines[0].text) and (indented or last.full > 0.4):
        return not TERMINAL.search(last.text) and not indented
    ended = TERMINAL.search(last.text) and last.full < 0.8
    return not ended or is_verse([*paragraph.lines, line])


def is_verse(lines) -> bool:
    if len(lines) < 3:
        return False
    capital = sum(1 for l in lines if re.match(r"^[\"'\u2018\u201c(]?[A-Z]", l.text))
    short = sum(1 for l in lines if l.full < 0.8)
    return capital >= 0.85 * len(lines) and short >= 0.9 * len(lines)


# Paragraphs into blocks


def build_blocks(doc: Document, paragraphs, body, vocabulary) -> None:
    sizes = sorted({round(p.lines[0].size) for p in paragraphs if p.kind == "heading"}, reverse=True)
    for paragraph in paragraphs:
        if paragraph.kind == "figure":
            figure = paragraph.figure
            extra = {"asset": figure["name"], "w": figure["w"], "h": figure["h"]}
            if figure["alt"]:
                extra["alt"] = figure["alt"][:20000]
            doc.blocks.append(DraftBlock("figure", paragraph.caption, page=paragraph.page, extra=extra))
            continue
        if paragraph.kind == "break":
            doc.blocks.append(DraftBlock("break", page=paragraph.page))
            continue
        lines = merge_drop_cap(paragraph.lines, body)
        verse = paragraph.kind == "paragraph" and is_verse(lines)
        rich = join_lines(lines, vocabulary, "\n" if verse else " ")
        if not rich.text.strip():
            continue
        block = DraftBlock("verse" if verse else paragraph.kind, rich.text, rich.marks, paragraph.page)
        if paragraph.kind == "heading":
            block.marks = [m for m in block.marks if m["t"] not in ("strong", "em")]
            rank = sizes.index(round(lines[0].size)) if sizes else 0
            block.extra["level"] = min(3, 1 + rank)
        elif paragraph.kind == "paragraph" and not verse:
            if BULLET.match(rich.text):
                block.type = "list"
            elif len(lines) > 1 and all(l.indent > 1.1 * body and l.full < 0.97 for l in lines):
                block.type = "quote"
        doc.blocks.append(block)
    link_footnotes(doc.blocks)


def merge_drop_cap(lines, body):
    first = lines[0]
    if len(lines) > 1 and len(first.text) <= 2 and first.text.isalpha() and first.size > 1.5 * body:
        second = lines[1]
        second.text = first.text + second.text
        second.runs = [[k, s + len(first.text), e + len(first.text)] for k, s, e in second.runs]
        return lines[1:]
    return lines


def join_lines(lines, vocabulary, separator) -> RichText:
    rich = RichText()
    for i, line in enumerate(lines):
        if i:
            if rich.text.endswith("-") and separator == " " and line.text[:1].isalpha():
                if drops_hyphen(rich.text, line.text, vocabulary):
                    rich.drop_last(1)
            elif not rich.text.endswith(("\u2014", "\u2013")):
                rich.add(separator)
        rich.add(line.text, line.runs)
    return rich


def drops_hyphen(before: str, after: str, vocabulary) -> bool:
    if not after[0].islower():
        return False
    head = WORD.findall(before)
    tail = WORD.match(after)
    if not head or not tail:
        return False
    joined = (head[-1] + tail.group()).lower()
    hyphenated = f"{head[-1]}-{tail.group()}".lower()
    if vocabulary[joined]:
        return True
    return not vocabulary[hyphenated]


def link_footnotes(blocks) -> None:
    from .document import assign_ids

    assign_ids(blocks)
    by_page = defaultdict(dict)
    for block in blocks:
        if block.type == "footnote":
            marker = NOTE_START.match(block.text)
            if marker:
                by_page[block.page][marker.group(1)] = block
    for block in blocks:
        if block.type == "footnote":
            continue
        for mark in block.marks:
            if mark["t"] != "sup":
                continue
            marker = block.text[mark["s"] : mark["e"]].strip()
            # A paragraph that runs over a page can hold a marker from the next page.
            for page in (block.page, (block.page or 0) + 1):
                note = by_page.get(page, {}).get(marker)
                if note and not note.extra.get("referenced"):
                    mark.update(t="note", ref=note.bid)
                    note.extra["referenced"] = True
                    break


# Chapters


def detect_chapters(doc: Document, outline) -> None:
    starts = chapters_from_outline(doc.blocks, outline) or chapters_from_headings(doc.blocks)
    if not starts:
        doc.warnings.append("No chapters were found, so the book is split into even sections.")
        starts = {0: "Beginning" if doc.blocks else ""}
    if doc.blocks and 0 not in starts:
        starts[0] = "Front matter"
    doc.chapters = [
        DraftChapter(title, start, chapter_kind(title)) for start, title in sorted(starts.items())
    ]
    split_long_chapters(doc)


def chapter_kind(title: str) -> str:
    if title == "Front matter" or FRONT.match(title):
        return "front"
    return "back" if BACK.match(title) else "body"


def chapters_from_outline(blocks, outline) -> dict[int, str]:
    if len(outline) < 2:
        return {}
    levels = Counter(level for level, _, _ in outline)
    top = min(levels)
    # A single root entry (often the book title) or a few parts: use the next level too.
    keep = {top} if levels[top] >= 4 or len(levels) == 1 else {top, top + 1}
    first_on_page: dict[int, int] = {}
    for i, block in enumerate(blocks):
        first_on_page.setdefault(block.page, i)
    starts: dict[int, str] = {}
    pages = sorted(first_on_page)
    for level, title, index in outline:
        if level not in keep:
            continue
        page = next((p for p in pages if p >= index + 1), None)
        if page is None:
            continue
        starts.setdefault(match_on_page(blocks, first_on_page[page], page, title), title)
    return starts if len(starts) >= 2 else {}


def match_on_page(blocks, first, page, title) -> int:
    best, position = 0.6, first
    wanted = title.lower()
    for i in range(first, len(blocks)):
        block = blocks[i]
        if block.page != page:
            break
        if block.type == "heading" or len(block.text) < 160:
            score = SequenceMatcher(None, wanted, block.text.lower()).ratio()
            if score > best:
                best, position = score, i
    return position


def chapters_from_headings(blocks) -> dict[int, str]:
    headings = [(i, b) for i, b in enumerate(blocks) if b.type == "heading"]
    listed = contents_pages(blocks)
    strong = [
        (i, b)
        for i, b in headings
        if b.page not in listed or NAMED.match(b.text.strip())
        if CHAPTER.match(b.text) or NAMED.match(b.text.strip()) or BARE_NUMBER.match(b.text.strip())
    ]
    only_named = strong and all(NAMED.match(b.text.strip()) for _, b in strong)
    if len(strong) >= 2 and only_named:
        # A paper: "Introduction" and "References" are named, and the sections between match them.
        level = strong[0][1].extra.get("level")
        strong = [(i, b) for i, b in headings if b.extra.get("level") == level or (i, b) in strong]
    if len(strong) < 2:
        # No wording to go on. Use the most common of the larger heading levels.
        levels = Counter(b.extra.get("level", 3) for _, b in headings)
        level = next((lv for lv in (1, 2) if 2 <= levels[lv] <= 120), None)
        strong = [(i, b) for i, b in headings if b.extra.get("level", 3) == level] if level else []
    starts: dict[int, str] = {}
    previous = None
    for i, block in strong:
        title = " ".join(block.text.split())
        if previous is not None and i == previous + 1:
            earlier = next(reversed(starts))
            starts[earlier] = f"{starts[earlier]}: {title}"
        else:
            following = blocks[i + 1] if i + 1 < len(blocks) else None
            starts[i] = title
            plain = CHAPTER.fullmatch(title.rstrip(".")) or BARE_NUMBER.match(title)
            subtitle = following is not None and following.type == "heading" and following.page == block.page
            if plain and subtitle and (i + 1, following) not in strong:
                starts[i] = f"{title}: {' '.join(following.text.split())}"
        previous = i
    return starts


def contents_pages(blocks) -> set[int]:
    ends = Counter(b.page for b in blocks if re.search(r"\S\s+\.*\s*(\d{1,4})$", b.text) and len(b.text) < 140)
    return {page for page, count in ends.items() if count >= 5}


def split_long_chapters(doc: Document) -> None:
    """Very long stretches would be slow to paginate on a tablet."""
    result = []
    for n, chapter in enumerate(doc.chapters):
        end = doc.chapters[n + 1].start if n + 1 < len(doc.chapters) else len(doc.blocks)
        result.append(chapter)
        words, part = 0, 1
        for i in range(chapter.start, end):
            words += len(doc.blocks[i].text.split())
            if words > MAX_CHAPTER_WORDS and i + 1 < end:
                part += 1
                result.append(DraftChapter(f"{chapter.title}, part {part}", i + 1, chapter.kind))
                words = 0
    doc.chapters = result


# Quality and identity


def describe_quality(doc: Document, pages) -> None:
    score = 1.0
    scanned = [p for p in pages if p.ocr]
    if scanned:
        mean = sum(p.confidence for p in scanned) / len(scanned)
        doc.warnings.append(
            f"{plural(len(scanned), 'page was a scan', 'pages were scans')}. "
            "Text read from scans may contain mistakes."
        )
        score -= (1 - mean) * 1.5 * len(scanned) / len(pages)
    figures = [f for p in pages for f in p.figures]
    tables = sum(1 for f in figures if f["kind"] == "table")
    if tables:
        doc.warnings.append(f"{plural(tables, 'table is kept as a picture', 'tables are kept as pictures')} so the layout is not lost.")
        score -= min(0.25, tables / len(pages))
    columns = sum(1 for p in pages if len({l.column for l in p.lines}) > 1)
    if columns > 0.4 * len(pages):
        doc.warnings.append("Most pages have more than one column. Check that the text reads in order.")
        score -= 0.15
    lines = [l for p in pages for l in p.lines]
    symbols = sum(1 for l in lines if sum(c.isalpha() or c.isspace() for c in l.text) < 0.55 * len(l.text))
    if lines and symbols / len(lines) > 0.15:
        doc.warnings.append("Many lines hold formulas or figures that may not convert well.")
        score -= 0.3
    unread = sum(1 for p in pages[1:] if any(f["kind"] == "image" and f["box"][2] - f["box"][0] > 0.95 * p.width for f in p.figures))
    if unread:
        doc.warnings.append(f"{plural(unread, 'page', 'pages')} had no readable text and stayed as pictures.")
    if doc.word_count < 30 * len(pages):
        score -= 0.3
    doc.confidence = round(max(0.0, min(1.0, score)), 2)
    if doc.confidence < 0.7:
        doc.warnings.append("The conversion is uncertain. Original pages may be the better choice.")


def guess_identity(doc: Document, meta: dict, paragraphs) -> None:
    title = meta.get("Title", "")
    junk = re.search(r"\.(docx?|pdf|indd|tex|qxd)$|^untitled|^microsoft word|^\(?anonymous", title, re.I)
    if not title or junk:
        opening = [p for p in paragraphs if p.page <= 3 and p.kind == "heading" and p.lines]
        biggest = max(opening, key=lambda p: p.lines[0].size, default=None)
        title = " ".join(l.text for l in biggest.lines) if biggest else ""
    author = meta.get("Author", "")
    doc.title = " ".join(title.split())[:500]
    doc.author = "" if re.match(r"^\(?(anonymous|unknown|unspecified|user|admin)", author, re.I) else author[:500]
