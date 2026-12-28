"""Builds every test book from public domain text or from nothing. No third party files."""
import gzip
import io
import json
import zipfile
from functools import lru_cache
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A5, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus import Image as FlowImage

CORPORA = Path(__file__).parent / "corpora"
BODY = ParagraphStyle(
    "body", fontName="Times-Roman", fontSize=10.5, leading=13.5, alignment=TA_JUSTIFY, firstLineIndent=14,
    hyphenationLang="", allowWidows=1, allowOrphans=1,
)  # fmt: skip
HEAD = ParagraphStyle("head", fontName="Times-Bold", fontSize=16, leading=22, alignment=TA_CENTER, spaceBefore=50, spaceAfter=24)


@lru_cache
def novel(name: str) -> dict:
    return json.loads(gzip.decompress((CORPORA / f"{name}.json.gz").read_bytes()))


def _safe(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace("\u2015", "\u2014")
    return text.encode("cp1252", "ignore").decode("cp1252")


def novel_pdf(name="pride", chapters=8, outline=False, numeral=True) -> bytes:
    """Running heads, page numbers, justified text and first line indents, like a paperback."""
    book = novel(name)
    out = io.BytesIO()

    def furniture(page, doc):
        page.saveState()
        page.setFont("Times-Italic", 8.5)
        if doc.page > 1:
            page.drawCentredString(A5[0] / 2, A5[1] - 28, book["title"] if doc.page % 2 else book["author"])
            page.drawCentredString(A5[0] / 2, 24, str(doc.page))
        page.restoreState()

    doc = BaseDocTemplate(out, pagesize=A5, title=book["title"], author=book["author"])
    frame = Frame(48, 44, A5[0] - 96, A5[1] - 88, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(frames=[frame], onPage=furniture)])
    story = [Spacer(1, 150), Paragraph(_safe(book["title"]), HEAD), Paragraph(_safe(book["author"]), HEAD), PageBreak()]
    for i, chapter in enumerate(book["chapters"][:chapters]):
        story.append(Paragraph(f"Chapter {i + 1}" if numeral else _safe(chapter["title"]), HEAD))
        story += [Paragraph(_safe(p), BODY) for p in chapter["paragraphs"]]
        story.append(PageBreak())
    doc.build(story)
    data = out.getvalue()
    if outline:
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        n = 0
        for index, page in enumerate(writer.pages):
            if (page.extract_text() or "").find(f"Chapter {n + 1}\n") >= 0:
                writer.add_outline_item(f"Chapter {n + 1} (from outline)", index)
                n += 1
        buffer = io.BytesIO()
        writer.write(buffer)
        data = buffer.getvalue()
    return data


def scanned_pdf(pages=3, source: bytes | None = None, dpi=200) -> bytes:
    """Pages turned into slightly grey pictures, as a flatbed scanner would."""
    pdf = pdfium.PdfDocument(source or novel_pdf(chapters=2))
    images = []
    for i in range(1, min(len(pdf), pages + 1)):
        image = pdf[i].render(scale=dpi / 72).to_pil().convert("L").point(lambda v: 30 + int(v * 0.86))
        images.append(image.rotate(0.3, fillcolor=245))
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=dpi)
    return out.getvalue()


PAPER_WORDS = [
    "The left column opens the argument and the reader must finish it before moving right. ",
    "Measurements were taken at dawn, when the air above the lake was still and the light was even. ",
    "Each sample was weighed twice, and the smaller of the two results was kept in the table. ",
    "We found no difference between the northern and southern shores that chance could not explain. ",
]


def paper_pdf() -> bytes:
    """Two columns, a full width title and abstract, a ruled table, notes and references."""
    out = io.BytesIO()
    width, height = letter
    page = canvas.Canvas(out, pagesize=letter)
    page.setTitle("Still Water: A Study of Lake Light")
    page.setAuthor("A. Marsh and B. Reed")
    small = ParagraphStyle("p", fontName="Times-Roman", fontSize=9.5, leading=11.5, alignment=TA_JUSTIFY)
    head = ParagraphStyle("h", fontName="Times-Bold", fontSize=11, leading=15, spaceBefore=8, spaceAfter=4)
    title = ParagraphStyle("t", fontName="Times-Bold", fontSize=18, leading=22, alignment=TA_CENTER)
    top = Frame(54, height - 190, width - 108, 140, showBoundary=0)
    top.addFromList(
        [Paragraph("Still Water: A Study of Lake Light", title), Spacer(1, 12),
         Paragraph("Abstract. " + "".join(PAPER_WORDS), small)], page,
    )  # fmt: skip
    column = (width - 108 - 24) / 2
    table = Table([["Shore", "Lux", "Depth"], ["North", "410", "3.1"], ["South", "402", "2.9"], ["East", "398", "3.4"]])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.7, (0, 0, 0)), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    story = []
    for section in ("Introduction", "Methods", "Results", "Discussion"):
        story.append(Paragraph(section, head))
        for n in range(4):
            story.append(Paragraph(f"{section} paragraph {n + 1}. " + "".join(PAPER_WORDS[n:] + PAPER_WORDS[:n]), small))
        if section == "Results":
            story += [Spacer(1, 8), table, Spacer(1, 8)]
    story.append(Paragraph("References", head))
    story += [Paragraph(f"[{n}] Marsh, A. Notes on water, volume {n}. Reed Press, 19{60 + n}.", small) for n in range(1, 9)]
    first = True
    while story:
        y = 54
        tall = height - 200 - y if first else height - 54 - y
        for x in (54, 54 + column + 24):
            Frame(x, y, column, tall, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0).addFromList(story, page)
        page.showPage()
        first = False
    page.save()
    return out.getvalue()


def picture(seed=1, size=(600, 420)) -> Image.Image:
    image = Image.new("RGB", size, (214, 226, 232))
    draw = ImageDraw.Draw(image)
    for i in range(6):
        x = 40 + i * 90
        draw.ellipse([x, 120 + (i * seed * 37) % 140, x + 110, 330], fill=(90 + i * 18, 120, 100 + i * 9))
    draw.rectangle([0, 330, size[0], size[1]], fill=(96, 110, 84))
    return image


def illustrated_pdf() -> bytes:
    """A picture cover, captioned plates, a drop in footnote and a list."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=A5)
    page.setTitle("A Field Guide to Small Hills")
    page.setAuthor("Ada Marsh")
    page.drawImage(ImageReader(picture(3, (900, 1280))), 0, 0, *A5)
    page.showPage()
    caption = ParagraphStyle("c", fontName="Times-Italic", fontSize=8.5, leading=10, alignment=TA_CENTER, spaceAfter=10)
    note = ParagraphStyle("n", fontName="Times-Roman", fontSize=8, leading=9.5)
    paragraphs = novel("frankenstein")["chapters"][5]["paragraphs"]
    for n in range(1, 5):
        story = [Paragraph(f"Chapter {n}", HEAD), Paragraph(_safe(paragraphs[n]) + " The first hill is described elsewhere.<super size=7>1</super>", BODY)]
        story += [Spacer(1, 10), FlowImage(_image_file(n), 230, 160), Spacer(1, 4)]
        story += [Paragraph(f"Figure {n}. A hill seen from the south.", caption), Paragraph(_safe(paragraphs[n + 5][:300]) + ".", BODY)]
        Frame(48, 70, A5[0] - 96, A5[1] - 110, leftPadding=0, rightPadding=0).addFromList(story, page)
        Frame(48, 30, A5[0] - 96, 40, leftPadding=0, rightPadding=0).addFromList(
            [Paragraph(f"1. See the survey of 18{n}0, sheet {n}.", note)], page
        )
        page.showPage()
    page.save()
    return out.getvalue()


def _image_file(seed):
    out = io.BytesIO()
    picture(seed).save(out, "PNG")
    out.seek(0)
    return out


def broken_pdf() -> bytes:
    data = novel_pdf(chapters=1)
    return data[:700] + b"\x00" * 200


def locked_pdf(user_password="secret") -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(novel_pdf(chapters=1))))
    writer.encrypt(user_password=user_password, owner_password="owner", algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


CONTAINER = (
    '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
)


def epub(parts: dict[str, str], extra: dict[str, bytes | str] | None = None, title="A Small Book", author="Ada Marsh",
         nav: list[tuple[str, str]] | None = None) -> bytes:  # fmt: skip
    out = io.BytesIO()
    nav = nav if nav is not None else [(name.split(".")[0], name) for name in parts]
    items = "".join(f'<item id="p{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(parts))
    spine = "".join(f'<itemref idref="p{i}"/>' for i in range(len(parts)))
    links = "".join(f'<li><a href="{href}">{label}</a></li>' for label, href in nav)
    head = '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OEBPS/book.opf", (
            '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="i">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="i">x</dc:identifier>'
            f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>en</dc:language></metadata>"
            f'<manifest><item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>{items}</manifest>'
            f"<spine>{spine}</spine></package>"
        ))  # fmt: skip
        archive.writestr("OEBPS/nav.xhtml", f'{head}<body><nav epub:type="toc"><ol>{links}</ol></nav></body></html>')
        for name, body in parts.items():
            archive.writestr(f"OEBPS/{name}", body if body.startswith("<?xml") else f"{head}<body>{body}</body></html>")
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return out.getvalue()


def novel_epub(name="pride", chapters=8) -> bytes:
    from xml.sax.saxutils import escape

    book = novel(name)
    parts = {}
    for i, chapter in enumerate(book["chapters"][:chapters]):
        text = "".join(f"<p>{escape(p)}</p>" for p in chapter["paragraphs"])
        parts[f"c{i + 1}.xhtml"] = f'<section epub:type="chapter"><h2>Chapter {i + 1}</h2>{text}</section>'
    nav = [(f"Chapter {i + 1}", name) for i, name in enumerate(parts)]
    return epub(parts, title=book["title"], author=book["author"], nav=nav)


def drm_epub() -> bytes:
    encryption = (
        '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
        '<enc:EncryptedData><enc:EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/></enc:EncryptedData></encryption>'
    )
    return epub({"c1.xhtml": "<p>Locked.</p>"}, {"META-INF/encryption.xml": encryption})
