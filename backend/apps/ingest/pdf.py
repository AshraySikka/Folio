"""Drives PDF conversion. Every finished page is saved, so a stopped job continues from there."""
from pathlib import Path

from django.conf import settings

from .document import Document, IngestError
from .epub import image_to_cover
from .models import PageCache
from .pdf_assemble import assemble
from .pdf_pages import PageReader, metadata, open_pdf, outline, render


def convert_pdf(book, path: Path, save_figure, progress) -> Document:
    pdf = open_pdf(path)
    total = len(pdf)
    entries, meta = outline(pdf), metadata(pdf)
    done = set(PageCache.objects.filter(book=book).values_list("number", flat=True))
    reader = PageReader(pdf, path, save_figure)
    for index in range(total):
        if index in done:
            continue
        data = reader.read(index)
        PageCache.objects.update_or_create(book=book, number=index, defaults={"data": data})
        stage = "Reading scanned pages" if data["ocr"] else "Reading pages"
        progress(stage, 0.05 + 0.8 * (index + 1) / total, f"Page {index + 1} of {total}")
        if (index + 1) % 100 == 0:
            # pdfium keeps parsed objects, so reopening holds memory flat on long books.
            pdf.close()
            pdf = open_pdf(path)
            reader.pdf = pdf
    progress("Finding paragraphs and chapters", 0.87, "")
    pages = [row.data for row in PageCache.objects.filter(book=book).order_by("number").iterator()]
    doc = assemble(pages, entries, meta)
    if not doc.blocks:
        raise IngestError("No text or pictures were found in this PDF.")
    doc.cover = first_page_cover(pdf, pages[0])
    pdf.close()
    return doc


def first_page_cover(pdf, first: dict) -> bytes | None:
    """The first page is a cover when it is mostly a picture. Otherwise one is drawn from type."""
    area = first["w"] * first["h"]
    pictures = sum(
        (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1]) for f in first["figs"] if f["kind"] != "table"
    )
    if pictures < 0.35 * area:
        return None
    page = pdf[0]
    image = render(page, dpi=min(150, settings.OCR_DPI))
    page.close()
    return image_to_cover(image)
