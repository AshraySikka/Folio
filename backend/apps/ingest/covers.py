"""Typographic covers for books without one: a plain cloth colour, a rule, title and author."""
import hashlib
import io

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

COLOURS = ["#3d4a45", "#5a3d3a", "#36435a", "#5c5340", "#4a3f55", "#2f4f52", "#6b4a34", "#454545"]
PAPER = "#f3eee3"
SIZE = (800, 1200)


def _font(size: int, italic=False):
    name = "Newsreader-Italic.ttf" if italic else "Newsreader-Medium.ttf"
    return ImageFont.truetype(str(settings.BASE_DIR / "assets" / name), size)


def _wrap(draw, text, font, width):
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    return [*lines, current] if current else lines


def draw_cover(title: str, author: str) -> bytes:
    digest = hashlib.sha256(f"{title}{author}".encode()).digest()
    image = Image.new("RGB", SIZE, COLOURS[digest[0] % len(COLOURS)])
    draw = ImageDraw.Draw(image)
    margin, width = 90, SIZE[0] - 180
    for size in (104, 88, 74, 62, 50, 40):
        font = _font(size)
        lines = _wrap(draw, title or "Untitled", font, width)
        fits = len(lines) * size * 1.12 < 620 and all(draw.textlength(l, font=font) <= width for l in lines)
        if fits:
            break
    y = 150
    for line in lines[:14]:
        draw.text((margin, y), line, font=font, fill=PAPER)
        y += int(size * 1.12)
    draw.line([(margin, y + 46), (margin + 120, y + 46)], fill=PAPER, width=3)
    small = _font(42, italic=True)
    y = SIZE[1] - 130 - 50 * max(0, len(_wrap(draw, author, small, width)[:3]) - 1)
    for line in _wrap(draw, author, small, width)[:3]:
        draw.text((margin, y), line, font=small, fill=PAPER)
        y += 50
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()
