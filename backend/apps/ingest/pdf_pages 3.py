"""Reads one PDF page at a time into plain JSON: positioned lines and saved figures.

Coordinates are points from the top left of the visible page, after rotation.
"""
import ctypes
import io
import os
import re
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytesseract
from django.conf import settings
from PIL import Image

from .document import IngestError, clean

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
MIN_FIGURE = 40


def open_pdf(path: Path) -> pdfium.PdfDocument:
    try:
        pdf = pdfium.PdfDocument(path)
        pages = len(pdf)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise IngestError(
                "This PDF is locked with a password. Folio does not open or remove protection."
            ) from error
        raise IngestError("This PDF is damaged and could not be opened.") from error
    if raw.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
        raise IngestError(
            "This PDF is encrypted or carries copy protection. "
            "Folio does not remove protection, so it cannot import this file."
        )
    if pages == 0:
        raise IngestError("This PDF has no pages.")
    if pages > settings.MAX_PAGES:
        raise IngestError(f"This PDF has {pages} pages. The limit is {settings.MAX_PAGES}.")
    return pdf


def outline(pdf: pdfium.PdfDocument) -> list[tuple[int, str, int]]:
    """(level, title, page index) for each entry in the PDF's own table of contents."""
    entries = []
    try:
        for item in pdf.get_toc(max_depth=4):
            dest = item.get_dest()
            index = dest.get_index() if dest else None
            title = " ".join(clean(item.get_title() or "").split())
            if index is not None and title:
                entries.append((item.level, title[:300], index))
    except pdfium.PdfiumError:
        return []
    return entries


def metadata(pdf: pdfium.PdfDocument) -> dict:
    try:
        return {k: clean(v).strip() for k, v in pdf.get_metadata_dict().items() if v}
    except pdfium.PdfiumError:
        return {}


class PageReader:
    def __init__(self, pdf, path: Path, save_figure):
        self.pdf = pdf
        self.path = path
        self.save_figure = save_figure

    def read(self, index: int) -> dict:
        page = self.pdf[index]
        try:
            return self._read(page, index)
        finally:
            page.close()

    def _read(self, page, index: int) -> dict:
        width, height = page.get_size()
        lines = extract_lines(page, width, height)
        characters = sum(len(line["text"].replace(" ", "")) for line in lines)
        images, drawings, rules = page_objects(page, width, height)
        result = {"w": round(width, 1), "h": round(height, 1), "ocr": False, "conf": 1.0, "figs": []}

        if characters < 12 or is_garbled(lines):
            text_lines, confidence, ink = ocr_page(page, width, height)
            # Cover art: a few words, badly read. The picture is better than the guess.
            words = sum(len(line["text"].split()) for line in text_lines)
            if text_lines and not (words < 40 and confidence < 0.75):
                result.update(lines=arrange(text_lines, width), ocr=True, conf=confidence)
                return result
            if not ink:
                result.update(lines=arrange(lines, width))
                return result
            if characters < 12:
                # Ink but no words: a plate or a photograph. Keep the whole page as a figure.
                lines, images, drawings, rules = [], [(0, 0, width, height)], [], 0

        tables = find_tables(self.path, index) if rules >= 4 else []
        lines = self._cut_figures(page, index, result, lines, images, drawings, tables, height)
        result["lines"] = arrange(lines, width)
        return result

    def _cut_figures(self, page, index, result, lines, images, drawings, tables, height):
        boxes = [("image", b) for b in images] + [("table", b) for b in tables]
        total = sum(len(line["text"]) for line in lines) or 1
        for box in drawings:
            inside = sum(len(line["text"]) for line in lines if within(line, box))
            if inside / total < 0.35:
                boxes.append(("drawing", box))
        kept = merge_boxes(boxes)
        for number, (kind, box) in enumerate(sorted(kept, key=lambda item: item[1][1])):
            swallowed = [] if kind == "image" else [line for line in lines if within(line, box)]
            if kind != "image":
                lines = [line for line in lines if line not in swallowed]
            picture = render(page, box, height, dpi=170)
            name = f"p{index + 1}-{number + 1}"
            saved = self.save_figure(name, picture, photo=kind == "image")
            words = " ".join(line["text"] for line in sorted(swallowed, key=lambda l: l["y0"]))
            result["figs"].append({**saved, "box": [round(v, 1) for v in box], "kind": kind, "alt": words})
        return lines


def to_view(page, width, height):
    """Maps PDF user space to top left coordinates, allowing for crop box and rotation."""
    left, bottom, right, top = page.get_cropbox()
    rotation = page.get_rotation()

    def convert(x0, y0, x1, y1):
        x0, x1, y0, y1 = x0 - left, x1 - left, y0 - bottom, y1 - bottom
        if rotation == 0:
            return x0, height - y1, x1, height - y0
        if rotation == 90:
            return y0, x0, y1, x1
        if rotation == 180:
            return width - x1, y0, width - x0, y1
        return width - y1, height - x1, width - y0, height - x0

    return convert


def extract_lines(page, width, height) -> list[dict]:
    textpage = page.get_textpage()
    try:
        return _extract_lines(textpage.raw, to_view(page, width, height), width, height)
    finally:
        textpage.close()


def _extract_lines(handle, convert, width, height) -> list[dict]:
    count = raw.FPDFText_CountChars(handle)
    box, matrix_flags = raw.FS_RECTF(), ctypes.c_int()
    buffer = ctypes.create_string_buffer(128)
    pieces, current, style, after_space = [], None, "", True
    for i in range(count):
        code = raw.FPDFText_GetUnicode(handle, i)
        if code in (10, 13):
            current = None
            continue
        if code in (0, 0xFFFE, 0xFFFF):
            continue
        char = "-" if code == 2 else clean(chr(code))
        if not char or not raw.FPDFText_GetLooseCharBox(handle, i, box):
            continue
        x0, y0, x1, y1 = convert(box.left, box.bottom, box.right, box.top)
        size = y1 - y0
        if char.isspace():
            if current and not current["text"].endswith(" "):
                current["text"] += " "
            after_space = True
            continue
        if size <= 0 or x1 < 0 or x0 > width or y1 < 0 or y0 > height:
            continue
        if after_space or current is None or abs(size - current["last"][3]) > 0.5:
            style = font_style(handle, i, buffer, matrix_flags)
        after_space = False
        if current is None or breaks_line(current, x0, y0, y1, size):
            current = {"text": "", "runs": [], "chars": 0, "sizes": 0.0}
            current.update(x0=x0, y0=y0, x1=x1, y1=y1)
            pieces.append(current)
        elif x0 - current["last"][1] > 0.16 * size and not current["text"].endswith(" "):
            current["text"] += " "
        add_character(current, char, style, (x0, x1, y0, size), y1)
    for piece in pieces:
        piece["size"] = piece.pop("sizes") / max(1, piece.pop("chars"))
        piece["text"] = piece["text"].rstrip()
        del piece["last"], piece["base"]
    return join_pieces([p for p in pieces if p["text"].strip()])


def add_character(line, char, style, position, bottom):
    x0, x1, y0, size = position
    at = len(line["text"])
    if line["chars"]:
        usual = line["sizes"] / line["chars"]
        if size < 0.8 * usual and bottom < line["base"] - 0.1 * usual:
            style = f"{style} sup"
        else:
            line["base"] = bottom
    else:
        line["base"] = bottom
    line["text"] += char
    runs = line["runs"]
    if style:
        for kind in style.split():
            last = next((r for r in reversed(runs) if r[0] == kind), None)
            if last and not line["text"][last[2] : at].strip():
                last[2] = at + len(char)
            else:
                runs.append([kind, at, at + len(char)])
    line["x0"], line["x1"] = min(line["x0"], x0), max(line["x1"], x1)
    line["y0"], line["y1"] = min(line["y0"], y0), max(line["y1"], bottom)
    line["chars"] += 1
    line["sizes"] += size
    line["last"] = (x0, x1, y0, size)


def breaks_line(line, x0, y0, y1, size) -> bool:
    _, last_x1, last_y0, last_size = line["last"]
    overlap = min(y1, last_y0 + last_size) - max(y0, last_y0)
    if overlap < 0.45 * min(size, last_size):
        return True
    gap = x0 - last_x1
    return gap > 1.4 * max(size, last_size) or gap < -1.5 * last_size


def font_style(handle, index, buffer, flags) -> str:
    raw.FPDFText_GetFontInfo(handle, index, buffer, len(buffer), ctypes.byref(flags))
    name = buffer.value.decode("latin-1", "ignore").lower()
    weight = raw.FPDFText_GetFontWeight(handle, index)
    italic = "italic" in name or "oblique" in name or bool(flags.value & 64)
    bold = "bold" in name or "black" in name or weight >= 600
    return " ".join(kind for kind, on in (("em", italic), ("strong", bold)) if on)


def join_pieces(pieces: list[dict]) -> list[dict]:
    """Rejoins fragments of one line, and marks small raised digits as superscripts."""
    pieces.sort(key=lambda p: (round(p["y1"] / 3), p["x0"]))
    lines: list[dict] = []
    for piece in pieces:
        host = None
        for line in reversed(lines[-12:]):
            shorter = min(line["y1"] - line["y0"], piece["y1"] - piece["y0"])
            overlap = min(line["y1"], piece["y1"]) - max(line["y0"], piece["y0"])
            gap = piece["x0"] - line["x1"]
            big = max(line["size"], piece["size"])
            if overlap > 0.45 * shorter and -0.3 * big < gap < 0.9 * big:
                host = line
                break
        if host is None:
            lines.append(piece)
            continue
        raised = piece["size"] < 0.8 * host["size"] and piece["y1"] < host["y1"] - 0.12 * host["size"]
        spaced = piece["x0"] - host["x1"] > 0.16 * host["size"] and not raised
        base = len(host["text"]) + spaced
        host["text"] += (" " if spaced else "") + piece["text"]
        host["runs"] += [[k, s + base, e + base] for k, s, e in piece["runs"]]
        if raised and piece["text"].strip().isalnum():
            host["runs"].append(["sup", base, base + len(piece["text"])])
        host["x1"] = max(host["x1"], piece["x1"])
        host["y0"], host["y1"] = min(host["y0"], piece["y0"]), max(host["y1"], piece["y1"])
        host["size"] = max(host["size"], piece["size"])
    return lines


def is_garbled(lines) -> bool:
    text = "".join(line["text"] for line in lines).replace(" ", "")
    if len(text) < 40:
        return False
    odd = sum(1 for c in text if c == "\ufffd" or 0xE000 <= ord(c) <= 0xF8FF)
    return odd / len(text) > 0.2


def page_objects(page, width, height):
    """Image boxes, clusters of vector drawing, and a count of ruled lines."""
    convert = to_view(page, width, height)
    images, paths, rules = [], [], 0
    for count, item in enumerate(page.get_objects(max_depth=3)):
        if count > 6000:
            break
        if item.type not in (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_PATH):
            continue
        try:
            box = convert(*item.get_bounds())
        except pdfium.PdfiumError:
            continue
        box = (max(0, box[0]), max(0, box[1]), min(width, box[2]), min(height, box[3]))
        w, h = box[2] - box[0], box[3] - box[1]
        if item.type == raw.FPDF_PAGEOBJ_IMAGE:
            if w >= MIN_FIGURE and h >= MIN_FIGURE:
                images.append(box)
        elif w * h < 0.8 * width * height and w >= 0 and h >= 0:
            paths.append(box)
            rules += (h < 3 and w > 60) or (w < 3 and h > 12)
    clusters = cluster(paths) if 5 <= len(paths) <= 3000 else []
    big = [b for b, n in clusters if n >= 5 and b[2] - b[0] > 90 and b[3] - b[1] > 60]
    return images, big, rules


def cluster(boxes, reach=12):
    groups: list[list] = []
    for box in boxes:
        merged, count = box, 1
        rest = []
        for other, n in groups:
            if near(merged, other, reach):
                merged = union(merged, other)
                count += n
            else:
                rest.append([other, n])
        groups = rest + [[merged, count]]
    return groups


def near(a, b, reach):
    return a[0] - reach < b[2] and b[0] - reach < a[2] and a[1] - reach < b[3] and b[1] - reach < a[3]


def union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def merge_boxes(boxes):
    """Overlapping figures become one. A table wins over the drawing that rules it."""
    kept: list = []
    for kind, box in sorted(boxes, key=lambda item: {"table": 0, "image": 1, "drawing": 2}[item[0]]):
        for i, (other_kind, other) in enumerate(kept):
            if near(box, other, -2):
                kept[i] = (other_kind if other_kind == kind else "drawing" if "image" in (kind, other_kind)
                           else other_kind, union(box, other))
                break
        else:
            kept.append((kind, box))
    return kept


def within(line, box) -> bool:
    x, y = (line["x0"] + line["x1"]) / 2, (line["y0"] + line["y1"]) / 2
    return box[0] - 2 <= x <= box[2] + 2 and box[1] - 2 <= y <= box[3] + 2


def find_tables(path: Path, index: int):
    import pdfplumber

    with pdfplumber.open(path, pages=[index + 1]) as pdf:
        page = pdf.pages[0]
        found = [t.bbox for t in page.find_tables() if len(t.rows) >= 2 and len(t.cells) >= 4]
        page.close()
    return [tuple(float(v) for v in box) for box in found]


def render(page, box=None, height=0, dpi=200, gray=False) -> Image.Image:
    width, page_height = page.get_size()
    crop = (0, 0, 0, 0)
    if box:
        pad = 3
        crop = (
            max(0, box[0] - pad),
            max(0, page_height - box[3] - pad),
            max(0, width - box[2] - pad),
            max(0, box[1] - pad),
        )
    # Guards against pages with absurd dimensions.
    scale = min(dpi / 72, 3600 / max(width, page_height))
    bitmap = page.render(scale=scale, crop=crop, grayscale=gray)
    image = bitmap.to_pil().copy()
    bitmap.close()
    return image


def encode(image: Image.Image, photo: bool, limit=1600) -> tuple[bytes, str, str]:
    image.thumbnail((limit, limit * 2))
    out = io.BytesIO()
    if photo:
        image.convert("RGB").save(out, "JPEG", quality=84, optimize=True)
        return out.getvalue(), "image/jpeg", "jpg"
    image.convert("RGB").quantize(64).save(out, "PNG", optimize=True)
    return out.getvalue(), "image/png", "png"


def ocr_page(page, width, height):
    """Returns (lines, confidence, whether the page has any ink)."""
    image = render(page, dpi=settings.OCR_DPI, gray=True)
    ink = sum(image.histogram()[:140]) > 0.0004 * image.width * image.height
    if not ink:
        return [], 1.0, False
    # The render may be capped for huge pages, so measure the real scale.
    scale = image.width / width
    data = pytesseract.image_to_data(
        image, lang=settings.OCR_LANGUAGES, output_type=pytesseract.Output.DICT, timeout=180
    )
    lines: dict = {}
    scores = []
    for i, word in enumerate(data["text"]):
        word, score = clean(word).strip(), float(data["conf"][i])
        if not word or score < 20:
            continue
        scores.append(score)
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x0, y0 = data["left"][i] / scale, data["top"][i] / scale
        x1, y1 = x0 + data["width"][i] / scale, y0 + data["height"][i] / scale
        line = lines.get(key)
        if line is None:
            lines[key] = {"text": word, "runs": [], "x0": x0, "y0": y0, "x1": x1, "y1": y1, "hs": [y1 - y0]}
        else:
            line["text"] += " " + word
            line["hs"].append(y1 - y0)
            line.update(x0=min(line["x0"], x0), y0=min(line["y0"], y0))
            line.update(x1=max(line["x1"], x1), y1=max(line["y1"], y1))
    found = list(lines.values())
    letters = sum(c.isalpha() for line in found for c in line["text"])
    confidence = (sum(scores) / len(scores) / 100) if scores else 0
    if letters < 12 or confidence < 0.35:
        return [], confidence, True
    for line in found:
        heights = sorted(line.pop("hs"))
        # Word boxes hug the ink, so their height is roughly 0.8 of a font's full height.
        line["size"] = heights[int(len(heights) * 0.75)] / 0.8
    return found, round(confidence, 3), True


def arrange(lines: list[dict], width: float) -> list[list]:
    """Puts lines in reading order and records the column each belongs to."""
    ordered: list[dict] = []
    for column in split_columns(lines, width):
        column = join_rows(column)
        lefts = sorted(line["x0"] for line in column)
        rights = sorted(line["x1"] for line in column)
        left, right = lefts[len(lefts) // 10], rights[-1 - len(rights) // 10]
        for line in column:
            line["cl"], line["cr"] = left, right
        ordered += column
    column_ids: dict = {}
    result = []
    for line in ordered:
        column = column_ids.setdefault((line["cl"], line["cr"]), len(column_ids))
        numbers = [round(line[k], 1) for k in ("x0", "y0", "x1", "y1", "size", "cl", "cr")]
        result.append([*numbers, column, line["text"], line["runs"]])
    return result


def split_columns(lines, width, depth=0) -> list[list[dict]]:
    lines = sorted(lines, key=lambda l: (l["y0"], l["x0"]))
    gutter = find_gutter(lines) if depth < 2 else None
    if gutter is None:
        return [lines] if lines else []
    groups, left, right = [], [], []

    def flush():
        for side in (left, right):
            if side:
                groups.extend(split_columns(side, width, depth + 1))
        left.clear()
        right.clear()

    for line in lines:
        if line["x1"] <= gutter + 3:
            left.append(line)
        elif line["x0"] >= gutter - 3:
            right.append(line)
        else:
            flush()
            groups.append([line])
    flush()
    # Full width lines that touch each other are one group.
    joined: list = []
    for group in groups:
        crossing = all(l["x0"] < gutter - 3 and l["x1"] > gutter + 3 for l in group)
        if joined and crossing and joined[-1][0]:
            joined[-1][1].extend(group)
        else:
            joined.append([crossing, list(group)])
    return [group for _, group in joined]


def find_gutter(lines):
    if len(lines) < 12:
        return None
    x0, x1 = min(l["x0"] for l in lines), max(l["x1"] for l in lines)
    span = x1 - x0
    best = None
    position = x0 + 0.3 * span
    while position < x0 + 0.7 * span:
        left = [l for l in lines if l["x1"] <= position + 3]
        right = [l for l in lines if l["x0"] >= position - 3]
        crossing = len(lines) - len(left) - len(right)
        score = min(len(left), len(right)) - 2 * crossing
        if min(len(left), len(right)) >= 6 and (best is None or score > best[0]):
            best = (score, position, left, right, crossing)
        position += 3
    if best is None:
        return None
    _, position, left, right, crossing = best
    if crossing > 0.35 * (len(left) + len(right)):
        return None
    widths = sorted(l["x1"] - l["x0"] for l in right)
    if widths[len(widths) // 2] < 0.18 * span:
        return None  # page numbers of a contents list, not a column
    beside = sum(1 for l in left if any(abs(l["y0"] - r["y0"]) < l["size"] for r in right))
    return position if beside >= 5 else None


def join_rows(lines):
    """Fragments that share a baseline inside one column, such as a title and its page number."""
    rows: list[dict] = []
    for line in sorted(lines, key=lambda l: (l["y1"], l["x0"])):
        last = rows[-1] if rows else None
        same = last and abs(last["y1"] - line["y1"]) < 0.3 * min(last["size"], line["size"])
        if same and line["x0"] > last["x1"]:
            base = len(last["text"]) + 2
            last["text"] += "  " + line["text"]
            last["runs"] = last["runs"] + [[k, s + base, e + base] for k, s, e in line["runs"]]
            last["x1"] = line["x1"]
        else:
            rows.append(line)
    return rows


PAGE_LABEL = re.compile(r"^[\[\(\-\s]*(\d{1,4}|[ivxlc]{1,8})[\]\)\-\s]*$", re.I)
