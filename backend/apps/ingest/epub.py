"""Reads an EPUB into blocks. The archive and its markup are treated as hostile."""
import io
import posixpath
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import nh3
from lxml import etree, html
from PIL import Image

from .document import (
    Document,
    DraftBlock,
    DraftChapter,
    IngestError,
    RichText,
    assign_ids,
    clean,
)
from .pdf_assemble import BACK, FRONT, split_long_chapters

MAX_ENTRIES = 12000
MAX_TOTAL = 700 * 1024 * 1024
MAX_ENTRY = 120 * 1024 * 1024
MAX_MARKUP = 25 * 1024 * 1024
MAX_RATIO = 250
Image.MAX_IMAGE_PIXELS = 60_000_000

FONT_ALGORITHMS = {
    "http://www.idpf.org/2008/embedding",
    "http://ns.adobe.com/pdf/enc#RC",
}
DRM_MESSAGE = (
    "This book is protected by DRM. Folio does not remove protection, so it cannot import it. "
    "Look for a version sold without DRM."
)
BROKEN = "This EPUB is damaged and could not be opened."
OPF = "{http://www.idpf.org/2007/opf}"
DC = "{http://purl.org/dc/elements/1.1/}"
FRONT_TYPES = {
    "titlepage", "halftitlepage", "copyright-page", "imprint", "dedication", "epigraph", "cover",
    "toc", "loi", "frontmatter",
}  # fmt: skip
BACK_TYPES = {"colophon", "endnotes", "footnotes", "rearnotes", "index", "bibliography", "backmatter"}
NOTE_TYPES = {"footnote", "endnote", "rearnote", "note"}
BLOCK_TAGS = {
    "p", "div", "section", "article", "aside", "header", "footer", "blockquote", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6", "pre", "hr", "table", "figure", "figcaption", "img", "dl",
    "dt", "dd", "body", "main", "nav", "hgroup", "center",
}  # fmt: skip
ALLOWED_TAGS = BLOCK_TAGS - {"body"} | {
    "a", "em", "i", "strong", "b", "cite", "sup", "sub", "span", "small", "br", "q", "abbr", "dfn",
    "code", "tr", "td", "th", "tbody", "thead", "tfoot", "caption", "colgroup", "col", "u", "s",
    "tt", "kbd", "var", "mark", "time", "address",
}  # fmt: skip


class Archive:
    def __init__(self, path: Path):
        try:
            self.zip = zipfile.ZipFile(path)
            entries = self.zip.infolist()
        except (zipfile.BadZipFile, ValueError) as error:
            raise IngestError(BROKEN) from error
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL:
            raise IngestError("This EPUB unpacks to an unsafe size, so it was not opened.")
        for entry in entries:
            if entry.file_size > 1_000_000 and entry.file_size > MAX_RATIO * max(1, entry.compress_size):
                raise IngestError("This EPUB unpacks to an unsafe size, so it was not opened.")
        self.names = {entry.filename for entry in entries}
        self.lower = {name.lower(): name for name in self.names}

    def read(self, name: str, limit: int = MAX_ENTRY) -> bytes:
        name = name if name in self.names else self.lower.get(name.lower(), "")
        if not name:
            raise KeyError(name)
        try:
            with self.zip.open(name) as handle:
                # The declared size can lie, so the limit is applied to what is really read.
                data = handle.read(limit + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as error:
            raise IngestError(BROKEN) from error
        except Exception as error:  # zlib.error has no public base class
            raise IngestError(BROKEN) from error
        if len(data) > limit:
            raise IngestError("This EPUB unpacks to an unsafe size, so it was not opened.")
        return data


def parse_xml(data: bytes):
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False,
        huge_tree=False, recover=True,
    )  # fmt: skip
    root = etree.fromstring(data, parser)
    if root is None:
        raise IngestError(BROKEN)
    return root


def check_protection(archive: Archive) -> None:
    names = {name.lower() for name in archive.names}
    if "meta-inf/rights.xml" in names or any(name.endswith("sinf.xml") for name in names):
        raise IngestError(DRM_MESSAGE)
    if "meta-inf/license.lcpl" in names:
        raise IngestError(DRM_MESSAGE)
    if "meta-inf/encryption.xml" in names:
        root = parse_xml(archive.read("META-INF/encryption.xml", MAX_MARKUP))
        for method in root.iter("{http://www.w3.org/2001/04/xmlenc#}EncryptionMethod"):
            if method.get("Algorithm") not in FONT_ALGORITHMS:
                raise IngestError(DRM_MESSAGE)


def resolve(base: str, href: str) -> tuple[str, str]:
    """(path inside the archive, fragment). External links give an empty path."""
    parts = urlparse(href)
    if parts.scheme or parts.netloc:
        return "", ""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(parts.path))) if parts.path else base
    return ("" if path.startswith("..") else path), unquote(parts.fragment)


def load_markup(data: bytes):
    """XHTML in, a clean tree out. nh3 drops scripts, styles, handlers and unknown tags."""
    text = data.decode("utf-8", "replace") if not data.startswith((b"\xff\xfe", b"\xfe\xff")) else data.decode("utf-16", "replace")
    text = re.sub(r"<!DOCTYPE.*?(\[.*?\])?\s*>", "", text, count=1, flags=re.S | re.I)
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)
    text = re.sub(r"&(?!#|amp;|lt;|gt;|quot;|apos;)(\w+);", _named_entity, text)
    root = parse_xml(text.encode())
    for node in list(root.iter()):
        if not isinstance(node.tag, str):
            continue
        node.tag = etree.QName(node).localname.lower()
        kind = node.attrib.pop("{http://www.idpf.org/2007/ops}type", None)
        if kind:
            node.set("data-type", kind)
        if node.tag == "image":  # svg image
            href = node.attrib.pop("{http://www.w3.org/1999/xlink}href", None) or node.get("href", "")
            node.tag = "img"
            node.set("src", href)
    body = root if root.tag == "body" else root.find(".//body")
    if body is None:
        body = root
    markup = etree.tostring(body, method="html", encoding="unicode")
    safe = nh3.clean(
        markup,
        tags=ALLOWED_TAGS,
        clean_content_tags={"script", "style", "title"},
        attributes={
            "*": {"id", "class", "data-type"}, "a": {"href"}, "img": {"src", "alt"},
        },
        url_schemes={"http", "https", "mailto"},
        link_rel=None,
    )  # fmt: skip
    return html.fragment_fromstring(safe, create_parent="body")


def _named_entity(match):
    import html as html_module

    value = html_module.unescape(match.group(0))
    return value if value != match.group(0) else ""


class Reader:
    def __init__(self, path: Path, save_figure, progress=lambda done, total: None):
        self.archive = Archive(path)
        check_protection(self.archive)
        self.save_figure = save_figure
        self.progress = progress
        self.doc = Document()
        self.anchors: dict[str, int] = {}
        self.kinds: dict[int, str] = {}
        self.images: dict[str, dict | None] = {}
        self.pending_links: list[tuple[DraftBlock, dict, str]] = []
        self.missing_images = 0

    def read(self) -> Document:
        try:
            container = parse_xml(self.archive.read("META-INF/container.xml", MAX_MARKUP))
            self.opf_path = next(container.iter("{*}rootfile")).get("full-path")
            opf = parse_xml(self.archive.read(self.opf_path, MAX_MARKUP))
        except (KeyError, StopIteration, etree.XMLSyntaxError, TypeError) as error:
            raise IngestError(BROKEN) from error
        self.read_metadata(opf)
        manifest = {
            item.get("id"): item for item in opf.iter(f"{OPF}item") if item.get("href")
        }
        spine = [manifest[r.get("idref")] for r in opf.iter(f"{OPF}itemref") if r.get("idref") in manifest]
        if not spine:
            raise IngestError(BROKEN)
        if any(p.text == "pre-paginated" for p in opf.iter(f"{OPF}meta") if p.get("property") == "rendition:layout"):
            self.doc.warnings.append("This is a fixed layout book. Its design will not carry over.")
            self.doc.confidence = 0.5
        for number, item in enumerate(spine):
            path, _ = resolve(self.opf_path, item.get("href"))
            self.read_part(path, item.get("properties") or "")
            self.progress(number + 1, len(spine))
        if not self.doc.blocks:
            raise IngestError("No readable text was found in this EPUB.")
        assign_ids(self.doc.blocks)
        self.link_notes()
        self.find_chapters(opf, manifest, spine)
        self.find_cover(opf, manifest)
        if self.missing_images:
            self.doc.warnings.append(f"{self.missing_images} pictures could not be read.")
        return self.doc

    def read_metadata(self, opf) -> None:
        def first(name):
            node = next(opf.iter(DC + name), None)
            return " ".join(clean(node.text or "").split())[:500] if node is not None else ""

        self.doc.title, self.doc.language = first("title"), first("language")[:20]
        people = [" ".join(clean(n.text or "").split()) for n in opf.iter(DC + "creator")]
        self.doc.author = ", ".join(dict.fromkeys(p for p in people if p))[:500]

    # Content documents

    def read_part(self, path: str, properties: str) -> None:
        start = len(self.doc.blocks)
        try:
            body = load_markup(self.archive.read(path, MAX_MARKUP))
        except (KeyError, etree.XMLSyntaxError, etree.ParserError, ValueError):
            self.doc.warnings.append(f"One part of the book could not be read: {posixpath.basename(path)}")
            return
        self.anchors[path] = start
        kinds = set()
        for node in body.iter():
            kinds.update((node.get("data-type") or "").split())
            if len(kinds) > 40:
                break
        if "nav" not in properties.split():
            self.walk(body, path, "paragraph", {})
        first = next((n for n in body.iter() if n.get("data-type")), None)
        opening = set((first.get("data-type") or "").split()) if first is not None else set()
        if opening & FRONT_TYPES:
            self.kinds[start] = "front"
        elif opening & BACK_TYPES:
            self.kinds[start] = "back"

    def mark_anchor(self, node, path):
        if node.get("id"):
            self.anchors.setdefault(f"{path}#{node.get('id')}", len(self.doc.blocks))

    def walk(self, node, path, kind, extra) -> None:
        self.mark_anchor(node, path)
        tag = node.tag
        types = set((node.get("data-type") or "").split())
        if types & {"pagebreak"}:
            return
        if tag == "img":
            self.add_image(node, path)
            return
        if tag == "hr":
            self.add(DraftBlock("break"))
            return
        if tag == "table":
            rows = [" | ".join(" ".join(c.text_content().split()) for c in row.iter("td", "th")) for row in node.iter("tr")]
            self.add(DraftBlock("code", clean("\n".join(rows)), extra={"table": True}))
            return
        if tag == "figure":
            self.add_figure(node, path)
            return
        if tag == "pre":
            self.add(DraftBlock("code", clean(node.text_content()).strip("\n")))
            return
        if types & NOTE_TYPES or (tag == "li" and types & {"endnote", "footnote"}):
            kind = "footnote"
        elif tag == "blockquote" and kind != "footnote":
            kind = "verse" if types & {"z3998:poem", "z3998:verse", "z3998:song"} else "quote"
        elif types & {"z3998:poem", "z3998:verse", "z3998:song"}:
            kind = "verse"
        elif tag in ("li", "dt", "dd") and kind != "footnote":
            kind = "list"
        elif re.fullmatch(r"h[1-6]", tag):
            kind, extra = "heading", {"level": min(3, int(tag[1]))}
        self.walk_children(node, path, kind, extra)

    def walk_children(self, node, path, kind, extra) -> None:
        """Runs of inline content become one block. Block children are walked in turn."""
        rich = RichText()
        links: list = []

        def flush():
            nonlocal rich, links
            self.finish_text(rich, links, kind, extra)
            rich, links = RichText(), []

        def inline(element, marks):
            self.mark_anchor(element, path)
            if element.tag in BLOCK_TAGS:
                flush()
                self.walk(element, path, kind, extra)
                return
            if "pagebreak" in (element.get("data-type") or ""):
                return
            if element.tag == "br":
                rich.add("\n")
                return
            added = self.inline_marks(element, path)
            begin = len(rich.text)
            put(element.text, marks + added)
            for child in element:
                inline(child, marks + added)
                put(child.tail, marks + added)
            for name, target in added:
                if name in ("note", "link") and len(rich.text) > begin:
                    links.append((name, begin, len(rich.text), target))

        def put(text, marks):
            if not text:
                return
            text = re.sub(r"[ \t\r\n]+", " ", clean(text))
            if not rich.text or rich.text[-1].isspace():
                text = text.lstrip(" ")
            if text:
                runs = [(name, 0, len(text)) for name, target in marks if target is None]
                rich.add(text, runs)

        put(node.text, [])
        for child in node:
            inline(child, [])
            put(child.tail, [])
        flush()

    def inline_marks(self, element, path):
        tag, types = element.tag, (element.get("data-type") or "").split()
        if tag in ("em", "i", "cite", "dfn", "var"):
            return [("em", None)]
        if tag in ("strong", "b"):
            return [("strong", None)]
        if tag == "sub":
            return [("sub", None)]
        if tag == "sup":
            inner = element.find(".//a")
            return [] if inner is not None else [("sup", None)]
        if tag == "a" and element.get("href"):
            href = element.get("href")
            target, fragment = resolve(path, href)
            if not target:
                return [("link", href)] if href.startswith(("http://", "https://")) else []
            anchor = f"{target}#{fragment}" if fragment else target
            raised = element.getparent() is not None and element.getparent().tag == "sup"
            is_note = "noteref" in types or raised or element.find("sup") is not None
            return [("note" if is_note else "link", anchor)]
        return []

    def finish_text(self, rich, links, kind, extra) -> None:
        stripped = rich.text.rstrip()
        rich.drop_last(len(rich.text) - len(stripped))
        if not stripped:
            return
        block = DraftBlock(kind, rich.text, rich.marks, extra=dict(extra))
        if kind == "paragraph" and rich.text.count("\n") >= 2:
            block.type = "verse"
        if not re.search(r"\w", stripped) and len(stripped) < 12 and kind == "paragraph":
            block = DraftBlock("break")
        for name, start, end, target in links:
            mark = {"t": name, "s": start, "e": min(end, len(block.text)), "ref": target}
            if block.type == "break" or mark["e"] <= mark["s"]:
                continue
            block.marks.append(mark)
            if not target.startswith(("http://", "https://")):
                self.pending_links.append((block, mark, target))
        self.add(block)

    def add(self, block: DraftBlock) -> None:
        last = self.doc.blocks[-1] if self.doc.blocks else None
        if block.type == "break" and (last is None or last.type == "break"):
            return
        if block.type == "heading" and last is not None and last.type == "heading" and last.extra.get("open"):
            return
        self.doc.blocks.append(block)

    def add_figure(self, node, path) -> None:
        caption = node.find(".//figcaption")
        text = " ".join(clean(caption.text_content()).split()) if caption is not None else ""
        images = list(node.iter("img"))
        for i, image in enumerate(images):
            self.add_image(image, path, text if i == len(images) - 1 else "")
        if caption is not None:
            caption.getparent().remove(caption)
        for image in images:
            image.getparent().remove(image)
        if node.text_content().strip() or not images:
            self.walk_children(node, path, "paragraph", {})
            if not images and text:
                self.add(DraftBlock("paragraph", text))

    def add_image(self, node, path, caption="") -> None:
        source, _ = resolve(path, node.get("src") or "")
        saved = self.load_image(source)
        if saved is None:
            self.missing_images += 1
            return
        extra = {"asset": saved["name"], "w": saved["w"], "h": saved["h"]}
        alt = " ".join(clean(node.get("alt") or "").split())
        if alt:
            extra["alt"] = alt[:2000]
        self.doc.blocks.append(DraftBlock("figure", caption, extra=extra))

    def load_image(self, source: str):
        if source in self.images:
            return self.images[source]
        saved = None
        image = self.open_image(source)
        if image is not None:
            name = f"i{len(self.images) + 1}"
            saved = self.save_figure(name, image, photo=image.mode not in ("P", "1", "LA", "RGBA", "PA"))
        self.images[source] = saved
        return saved

    def open_image(self, source: str) -> Image.Image | None:
        try:
            image = Image.open(io.BytesIO(self.archive.read(source)))
            image.load()
            if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
                backing = Image.new("RGBA", image.size, "white")
                backing.alpha_composite(image.convert("RGBA"))
                image = backing
            return image
        except (KeyError, OSError, ValueError, Image.DecompressionBombError, SyntaxError):
            return None

    # Links, chapters, cover

    def target_block(self, anchor: str) -> int | None:
        index = self.anchors.get(anchor)
        if index is None:
            index = self.anchors.get(anchor.split("#")[0])
        return index if index is not None and index < len(self.doc.blocks) else None

    def link_notes(self) -> None:
        for block, mark, anchor in self.pending_links:
            index = self.target_block(anchor)
            if index is None or self.doc.blocks[index] is block:
                block.marks.remove(mark)
                continue
            target = self.doc.blocks[index]
            mark["ref"] = target.bid
            if target.type == "footnote":
                # A link from a note back to the text is an ordinary link.
                mark["t"] = "link" if block.type == "footnote" else "note"
            elif block.type == "footnote":
                mark["t"] = "link"

    def find_chapters(self, opf, manifest, spine) -> None:
        entries = self.toc_entries(opf, manifest)
        starts: dict[int, str] = {}
        for title, anchor in entries:
            index = self.target_block(anchor)
            if index is not None:
                starts.setdefault(index, title)
        if len(starts) < 2:
            starts = {}
            for item in spine:
                path, _ = resolve(self.opf_path, item.get("href"))
                index = self.target_block(path)
                if index is not None:
                    starts.setdefault(index, self.heading_near(index) or f"Section {len(starts) + 1}")
        if 0 not in starts:
            starts[0] = self.heading_near(0) or "Opening"
        for start, title in sorted(starts.items()):
            kind = self.kinds.get(start)
            if kind is None:
                kind = "front" if FRONT.match(title) else "back" if BACK.match(title) else "body"
            self.doc.chapters.append(DraftChapter(title[:500], start, kind))
        split_long_chapters(self.doc)

    def heading_near(self, index: int) -> str:
        for block in self.doc.blocks[index : index + 4]:
            if block.type == "heading":
                return " ".join(block.text.split())
        return ""

    def toc_entries(self, opf, manifest) -> list[tuple[str, str]]:
        for item in manifest.values():
            if "nav" in (item.get("properties") or "").split():
                path, _ = resolve(self.opf_path, item.get("href"))
                try:
                    root = parse_xml(self.archive.read(path, MAX_MARKUP))
                except KeyError:
                    break
                for nav in root.iter("{*}nav"):
                    if "toc" in (nav.get("{http://www.idpf.org/2007/ops}type") or "").split():
                        return self.unique_titles(
                            (" ".join("".join(a.itertext()).split()), resolve(path, a.get("href") or ""))
                            for a in nav.iter("{*}a")
                        )
        for item in manifest.values():
            if item.get("media-type") == "application/x-dtbncx+xml":
                path, _ = resolve(self.opf_path, item.get("href"))
                try:
                    root = parse_xml(self.archive.read(path, MAX_MARKUP))
                except KeyError:
                    break
                found = []
                for point in root.iter("{*}navPoint"):
                    label, content = point.find("{*}navLabel"), point.find("{*}content")
                    if label is not None and content is not None:
                        text = " ".join("".join(label.itertext()).split())
                        found.append((text, resolve(path, content.get("src") or "")))
                return self.unique_titles(found)
        return []

    @staticmethod
    def unique_titles(pairs):
        return [
            (clean(title), f"{path}#{fragment}" if fragment else path)
            for title, (path, fragment) in pairs
            if title and path
        ]

    def find_cover(self, opf, manifest) -> None:
        item = next((i for i in manifest.values() if "cover-image" in (i.get("properties") or "")), None)
        if item is None:
            reference = next((m.get("content") for m in opf.iter(f"{OPF}meta") if m.get("name") == "cover"), None)
            item = manifest.get(reference)
        if item is None:
            return
        path, _ = resolve(self.opf_path, item.get("href"))
        image = self.open_image(path)
        if image is not None:
            self.doc.cover = image_to_cover(image)


def image_to_cover(image: Image.Image) -> bytes:
    image = image.convert("RGB")
    image.thumbnail((900, 1400))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def convert_epub(path: Path, save_figure, progress) -> Document:
    return Reader(path, save_figure, progress).read()
