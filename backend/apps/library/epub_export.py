"""Writes a standard EPUB 3 with contents, figures, notes and a cover."""
import tempfile
import zipfile
from xml.sax.saxutils import escape, quoteattr

from django.utils import timezone

from .models import Block, Book
from .storage import MissingFile, get_storage

CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="EPUB/book.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""
CSS = """body{line-height:1.5;margin:0 5%}
p{margin:0;text-indent:1.4em}
h1+p,h2+p,h3+p,hr+p,figure+p{text-indent:0}
h1,h2,h3{text-align:center;font-weight:normal;margin:2em 0 1.2em;line-height:1.25}
blockquote{margin:1em 1.5em}
blockquote p,.verse,.list,.note{text-indent:0}
.verse{margin:1em 1.5em}
.list{margin:.3em 0 .3em 1.2em}
.note{font-size:.85em;margin:.8em 0}
pre{white-space:pre-wrap;font-size:.85em}
figure{margin:1.2em 0;text-align:center}
figure img{max-width:100%}
figcaption{font-size:.85em;font-style:italic}
hr{border:0;margin:1.5em 0;text-align:center}
.cover{margin:0;text-align:center}
.cover img{max-height:100%;max-width:100%}
sup{line-height:0}
"""
TAGS = {"em": "em", "strong": "strong", "sup": "sup", "sub": "sub"}


def page(title: str, body: str, language: str) -> str:
    lang = quoteattr(language or "en")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang={lang} xml:lang={lang}>'
        f'<head><title>{escape(title or "Untitled")}</title><link rel="stylesheet" href="style.css"/></head>'
        f"<body>{body}</body></html>"
    )


class Exporter:
    def __init__(self, book: Book):
        self.book = book
        self.chapters = list(book.chapters.all())
        self.assets = {a.name: a for a in book.assets.all()}
        self.file_of: dict[str, str] = {}
        self.used_images: dict[str, str] = {}

    def inline(self, block: Block) -> str:
        """Splits the text at every mark edge, so overlapping marks still nest correctly."""
        text = block.text
        marks = [m for m in block.marks if m["s"] < m["e"] <= len(text)]
        edges = sorted({0, len(text), *(m["s"] for m in marks), *(m["e"] for m in marks)})
        pieces = []
        for start, end in zip(edges, edges[1:], strict=False):
            piece = escape(text[start:end]).replace("\n", "<br/>")
            active = [m for m in marks if m["s"] <= start and m["e"] >= end]
            for mark in active:
                if mark["t"] in TAGS:
                    piece = f"<{TAGS[mark['t']]}>{piece}</{TAGS[mark['t']]}>"
            target = next((m for m in active if m["t"] in ("note", "link")), None)
            if target:
                piece = self.anchor(target, piece)
            pieces.append(piece)
        return "".join(pieces)

    def anchor(self, mark, inner: str) -> str:
        ref = mark.get("ref", "")
        if ref.startswith(("http://", "https://")):
            return f"<a href={quoteattr(ref.replace(' ', '%20'))}>{inner}</a>"
        file = self.file_of.get(ref)
        if not file:
            return f"<sup>{inner}</sup>" if mark["t"] == "note" else inner
        if mark["t"] == "note":
            return f'<sup><a epub:type="noteref" href="{file}#b{ref}">{inner}</a></sup>'
        return f'<a href="{file}#b{ref}">{inner}</a>'

    def block(self, block: Block) -> str:
        ident = f'id="b{block.bid}"'
        if block.type == "break":
            return f"<hr {ident}/>"
        if block.type == "figure":
            return self.figure(block, ident)
        if block.type == "code":
            return f"<pre {ident}>{escape(block.text)}</pre>"
        text = self.inline(block)
        if block.type == "heading":
            level = min(3, max(1, block.extra.get("level", 2)))
            return f"<h{level} {ident}>{text}</h{level}>"
        if block.type == "quote":
            return f"<blockquote {ident}><p>{text}</p></blockquote>"
        if block.type == "footnote":
            return f'<aside epub:type="footnote" class="note" {ident}><p class="note">{text}</p></aside>'
        style = f' class="{block.type}"' if block.type in ("verse", "list") else ""
        return f"<p{style} {ident}>{text}</p>"

    def figure(self, block, ident) -> str:
        asset = self.assets.get(block.extra.get("asset"))
        caption = f"<figcaption>{self.inline(block)}</figcaption>" if block.text else ""
        if asset is None:
            return f"<p {ident}>{self.inline(block)}</p>" if block.text else ""
        name = f"images/{asset.name}.{asset.key.rsplit('.', 1)[-1]}"
        self.used_images[name] = asset.key
        alt = quoteattr(" ".join(str(block.extra.get("alt") or block.text or "Figure").split())[:1000])
        return f'<figure {ident}><img src="{name}" alt={alt}/>{caption}</figure>'

    def write(self, target) -> None:
        for number, chapter in enumerate(self.chapters):
            for bid in self.book.blocks.filter(ordinal__range=(chapter.start, chapter.end)).values_list("bid", flat=True):
                self.file_of[bid] = f"c{number + 1}.xhtml"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
            archive.writestr("META-INF/container.xml", CONTAINER)
            archive.writestr("EPUB/style.css", CSS)
            has_cover = self.write_cover(archive)
            files = []
            for number, chapter in enumerate(self.chapters):
                name = f"c{number + 1}.xhtml"
                blocks = self.book.blocks.filter(ordinal__range=(chapter.start, chapter.end)).iterator()
                body = "\n".join(self.block(b) for b in blocks) or "<p></p>"
                archive.writestr(f"EPUB/{name}", page(chapter.title, body, self.book.language))
                files.append((name, chapter.title or f"Section {number + 1}"))
            for name, key in list(self.used_images.items()):
                try:
                    archive.writestr(f"EPUB/{name}", get_storage().read(key))
                except MissingFile:
                    archive.writestr(f"EPUB/{name}", BLANK_PNG)
            self.write_contents(archive, files)
            self.write_package(archive, files, has_cover)

    def write_cover(self, archive) -> bool:
        try:
            archive.writestr("EPUB/cover.jpg", get_storage().read(self.book.cover_key))
        except (MissingFile, IsADirectoryError):
            return False
        body = '<section epub:type="cover" class="cover"><img src="cover.jpg" alt="Cover"/></section>'
        archive.writestr("EPUB/cover.xhtml", page("Cover", body, self.book.language))
        return True

    def write_contents(self, archive, files) -> None:
        items = "".join(f'<li><a href="{name}">{escape(title)}</a></li>' for name, title in files)
        nav = f'<nav epub:type="toc" id="toc"><h1>Contents</h1><ol>{items}</ol></nav>'
        archive.writestr("EPUB/nav.xhtml", page("Contents", nav, self.book.language))
        points = "".join(
            f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{escape(title)}</text></navLabel><content src="{name}"/></navPoint>'
            for i, (name, title) in enumerate(files, 1)
        )
        archive.writestr(
            "EPUB/toc.ncx",
            '<?xml version="1.0" encoding="UTF-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f'<head><meta name="dtb:uid" content="urn:uuid:{self.book.id}"/></head>'
            f"<docTitle><text>{escape(self.book.title)}</text></docTitle><navMap>{points}</navMap></ncx>",
        )

    def write_package(self, archive, files, has_cover) -> None:
        manifest = [
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
            '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
            '<item id="css" href="style.css" media-type="text/css"/>',
        ]
        spine = []
        if has_cover:
            manifest.append('<item id="cover-image" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>')
            manifest.append('<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>')
            spine.append('<itemref idref="cover"/>')
        for i, (name, _) in enumerate(files, 1):
            manifest.append(f'<item id="c{i}" href="{name}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{i}"/>')
        for i, name in enumerate(self.used_images, 1):
            kind = "image/jpeg" if name.endswith("jpg") else "image/png"
            manifest.append(f'<item id="img{i}" href="{name}" media-type="{kind}"/>')
        author = f"<dc:creator>{escape(self.book.author)}</dc:creator>" if self.book.author else ""
        modified = timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        archive.writestr(
            "EPUB/book.opf",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier id="id">urn:uuid:{self.book.id}</dc:identifier>'
            f"<dc:title>{escape(self.book.title)}</dc:title>{author}"
            f"<dc:language>{escape(self.book.language or 'en')}</dc:language>"
            f'<meta property="dcterms:modified">{modified}</meta>'
            + ('<meta name="cover" content="cover-image"/>' if has_cover else "")
            + f'</metadata><manifest>{"".join(manifest)}</manifest><spine toc="ncx">{"".join(spine)}</spine></package>',
        )


BLANK_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c63f8ffff3f0005fe02fea735816d0000000049454e44ae426082"
)


def export_epub(book: Book):
    """Spools to disk past 20 MB, so a long illustrated book does not fill memory."""
    target = tempfile.SpooledTemporaryFile(max_size=20 * 1024 * 1024)  # noqa: SIM115
    Exporter(book).write(target)
    target.seek(0)
    return target
