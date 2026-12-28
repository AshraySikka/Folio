import pytest

from apps.ingest.models import Job, PageCache
from apps.library.models import Book

from . import sample_files as files

pytestmark = pytest.mark.django_db


def paragraphs(name, chapters):
    wanted = [p for c in files.novel(name)["chapters"][:chapters] for p in c["paragraphs"]]
    return [" ".join(files._safe(p).replace("&amp;", "&").split()) for p in wanted]


def test_novel_keeps_words_paragraphs_and_chapters(add_book):
    book = add_book(files.novel_pdf(chapters=8))
    assert (book.title, book.author) == ("Pride and Prejudice", "Jane Austen")
    assert [c.title for c in book.chapters.all()] == ["Front matter", *(f"Chapter {n}" for n in range(1, 9))]
    wanted = paragraphs("pride", 8)
    got = list(book.blocks.exclude(type="heading").values_list("text", flat=True))
    assert "".join(got).replace(" ", "") == "".join(wanted).replace(" ", "")
    assert len(set(wanted) & set(got)) / len(wanted) > 0.97
    assert book.page_labels["5"] == "5"
    assert book.confidence > 0.9 and book.mode == "text"


def test_outline_names_win(add_book):
    book = add_book(files.novel_pdf(chapters=3, outline=True))
    assert [c.title for c in book.chapters.all()][1:] == [f"Chapter {n} (from outline)" for n in (1, 2, 3)]


def test_chapters_cover_every_block_once(add_book):
    book = add_book(files.novel_pdf(chapters=3))
    covered = [n for c in book.chapters.all() for n in range(c.start, c.end + 1)]
    assert covered == list(range(book.block_count))


def test_scan_is_read_by_ocr(add_book):
    book = add_book(files.scanned_pdf(pages=2))
    text = " ".join(book.blocks.values_list("text", flat=True))
    assert "truth universally acknowledged" in text
    assert "must be in want of a wife" in text
    assert any("scan" in w for w in book.warnings)


def test_two_columns_read_in_order_and_suggest_original_pages(add_book):
    book = add_book(files.paper_pdf())
    text = "\n".join(book.blocks.values_list("text", flat=True))
    order = [text.index(f"{s} paragraph {n}.") for s in ("Introduction", "Methods", "Results", "Discussion") for n in (1, 2, 3, 4)]
    assert order == sorted(order)
    assert {"Introduction", "Methods", "Results", "References"} <= {c.title for c in book.chapters.all()}
    table = book.blocks.get(type="figure")
    assert "410" in table.extra["alt"]
    assert book.mode == "original"


def test_illustrated_book_keeps_figures_captions_notes_and_cover(add_book):
    book = add_book(files.illustrated_pdf())
    captions = [b.text for b in book.blocks.filter(type="figure") if b.text]
    assert captions == [f"Figure {n}. A hill seen from the south." for n in (1, 2, 3, 4)]
    notes = list(book.blocks.filter(type="footnote"))
    assert len(notes) == 4
    marked = [m for b in book.blocks.all() for m in b.marks if m["t"] == "note"]
    assert {m["ref"] for m in marked} == {n.bid for n in notes}
    assert book.assets.count() == 5


@pytest.mark.parametrize(
    ("make", "words"),
    [(files.broken_pdf, "damaged"), (files.locked_pdf, "password"), (lambda: files.locked_pdf(""), "protection")],
)
def test_unusable_files_fail_with_a_reason(add_book, make, words):
    book = add_book(make())
    assert book.status == Book.Status.FAILED
    assert words in book.error
    assert Job.objects.get(book=book).attempts == 1


def test_wrong_signature_is_refused(add_book):
    book = add_book(b"MZ this is not a pdf at all")
    assert book.status == Book.Status.FAILED and "not a PDF" in book.error


def test_page_limit(add_book, settings):
    settings.MAX_PAGES = 3
    assert "limit is 3" in add_book(files.novel_pdf(chapters=2)).error


def test_interrupted_job_resumes_from_saved_pages(add_book, reader, monkeypatch):
    from apps.ingest import handlers, pdf, queue, services
    from apps.library.storage import get_storage

    data = files.novel_pdf(chapters=3)
    book, _, _ = services.start_upload(reader, "b.pdf", len(data))
    get_storage().write(book.file_key, data, "application/pdf")
    services.finish_upload(book)
    read = []
    original = pdf.PageReader.read

    def dies_at_five(self, index):
        if index == 5 and len(read) == 5:
            read.append("stopped")
            raise MemoryError
        read.append(index)
        return original(self, index)

    monkeypatch.setattr(pdf.PageReader, "read", dies_at_five)
    handlers.run(queue.claim())
    assert PageCache.objects.filter(book=book).count() == 5
    job = Job.objects.get(book=book)
    assert job.status == "queued"
    Job.objects.filter(id=job.id).update(run_at=job.created_at)
    handlers.run(queue.claim())
    book.refresh_from_db()
    assert book.status == "review"
    assert read[6:] == list(range(5, book.page_count))
    assert not PageCache.objects.filter(book=book).exists()
