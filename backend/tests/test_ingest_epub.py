import io
import zipfile

import pytest

from apps.library.models import Book

from . import sample_files as files

pytestmark = pytest.mark.django_db


def test_novel(add_book):
    book = add_book(files.novel_epub(chapters=5), "pride.epub")
    assert [c.title for c in book.chapters.all()] == [f"Chapter {n}" for n in range(1, 6)]
    got = list(book.blocks.filter(type="paragraph").values_list("text", flat=True))
    wanted = [p for c in files.novel("pride")["chapters"][:5] for p in c["paragraphs"]]
    assert got == wanted


def test_marks_notes_and_images(add_book):
    image = io.BytesIO()
    files.picture().save(image, "PNG")
    body = (
        '<h1>One</h1><p>He <em>said</em> it <b>twice</b>.<sup><a href="#n1" epub:type="noteref">1</a></sup></p>'
        '<blockquote><p>Quoted.</p></blockquote><figure><img src="a.png" alt="Hills"/><figcaption>Some hills</figcaption></figure>'
        '<p>line one<br/>line two<br/>line three</p><aside epub:type="footnote" id="n1"><p>The note.</p></aside>'
    )
    book = add_book(files.epub({"c.xhtml": body}, {"OEBPS/a.png": image.getvalue()}), "b.epub")
    blocks = list(book.blocks.all())
    assert [b.type for b in blocks] == ["heading", "paragraph", "quote", "figure", "verse", "footnote"]
    said = blocks[1]
    assert [(m["t"], said.text[m["s"] : m["e"]]) for m in said.marks] == [("em", "said"), ("strong", "twice"), ("note", "1")]
    assert said.marks[-1]["ref"] == blocks[5].bid
    assert blocks[3].text == "Some hills" and blocks[3].extra["alt"] == "Hills"
    assert blocks[4].text == "line one\nline two\nline three"


def test_hostile_markup_leaves_no_trace(add_book):
    body = (
        "<p onclick=\"steal()\">Safe<script>alert('x')</script></p><style>p{}</style>"
        '<p><a href="javascript:alert(1)">link</a><iframe src="https://evil.example"></iframe></p>'
    )
    book = add_book(files.epub({"c.xhtml": body}), "b.epub")
    everything = str(list(book.blocks.values_list("text", "marks", "extra")))
    assert "Safe" in everything and "link" in everything
    for bad in ("alert", "javascript", "steal", "evil", "p{}"):
        assert bad not in everything


def test_entity_attack_reads_nothing(add_book, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET VALUE")
    head = f'<!DOCTYPE html [<!ENTITY x SYSTEM "file://{secret}"><!ENTITY a "ha"><!ENTITY b "&a;&a;&a;">]>'
    page = f'<?xml version="1.0"?>{head}<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Plain &x; &b; &nbsp;&eacute;</p></body></html>'
    book = add_book(files.epub({"c.xhtml": page}), "b.epub")
    text = " ".join(book.blocks.values_list("text", flat=True))
    assert "Plain" in text and "\u00e9" in text
    assert "SECRET" not in text and "haha" not in text


def test_drm_is_refused_and_font_obfuscation_is_not(add_book):
    assert "DRM" in add_book(files.drm_epub(), "b.epub").error
    fonts = files.epub({"c.xhtml": "<p>Fine.</p>"}, {"META-INF/encryption.xml": (
        '<encryption xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
        '<enc:EncryptionMethod Algorithm="http://www.idpf.org/2008/embedding"/></enc:EncryptedData></encryption>'
    )})  # fmt: skip
    assert add_book(fonts, "b.epub").status == Book.Status.READY


def test_zip_bomb_is_refused(add_book):
    bomb = files.epub({"c.xhtml": "<p>x</p>"}, {"OEBPS/huge.bin": b"\0" * 40_000_000})
    assert len(bomb) < 200_000
    assert "unsafe size" in add_book(bomb, "b.epub").error


def test_damaged_files_fail_cleanly(add_book):
    good = files.novel_epub(chapters=1)
    assert "damaged" in add_book(good[: len(good) // 2], "b.epub").error
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
    assert "damaged" in add_book(out.getvalue(), "b.epub").error


def test_path_escape_is_ignored(add_book):
    book = add_book(files.epub({"c.xhtml": '<p>Text</p><img src="../../../../etc/passwd"/>'}), "b.epub")
    assert book.status == Book.Status.READY and book.assets.count() == 0
