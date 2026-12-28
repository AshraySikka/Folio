"""What each kind of job does."""
import logging
import tempfile
from pathlib import Path

from django.conf import settings

from apps.library.models import Book
from apps.library.storage import MissingFile, book_prefix, get_storage

from . import queue
from .document import DraftAsset, IngestError
from .models import Job, PageCache

log = logging.getLogger("folio.jobs")


def run(job: Job) -> None:
    try:
        {
            Job.Kind.INGEST: ingest,
            Job.Kind.DELETE_FILES: delete_files,
            Job.Kind.EMBED: embed,
        }[job.kind](job)
    except IngestError as error:
        queue.fail(job, str(error))
    except MissingFile:
        queue.fail(job, "The uploaded file could not be found. Please upload it again.")
    except Exception:
        log.exception("job failed", extra={"job": str(job.id), "kind": job.kind})
        queue.retry_or_fail(job, "Something went wrong during conversion.")
    else:
        queue.finish(job)


def check_signature(path: Path, book: Book) -> None:
    with path.open("rb") as handle:
        head = handle.read(1024)
    if book.format == "pdf" and b"%PDF-" not in head:
        raise IngestError("This file is not a PDF, even though its name says so.")
    if book.format == "epub" and not head.startswith(b"PK\x03\x04"):
        raise IngestError("This file is not an EPUB, even though its name says so.")


def ingest(job: Job) -> None:
    from .epub import convert_epub
    from .pdf import convert_pdf
    from .pdf_pages import encode
    from .store import save_document

    book = job.book
    storage = get_storage()
    queue.report(job, "Checking the file", 0.02)
    assets: dict[str, DraftAsset] = {}

    def save_figure(name, image, photo):
        data, content_type, suffix = encode(image, photo)
        key = f"{book_prefix(book)}figures/v{settings_version()}/{name}.{suffix}"
        storage.write(key, data, content_type)
        assets[name] = DraftAsset(name, key, content_type, image.width, image.height)
        return {"name": name, "key": key, "type": content_type, "w": image.width, "h": image.height}

    def progress(stage, value, detail=""):
        queue.report(job, stage, value, detail)

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"book.{book.format}"
        storage.fetch(book.file_key, path)
        if path.stat().st_size > settings.MAX_UPLOAD_BYTES:
            raise IngestError("This file is over the size limit.")
        check_signature(path, book)
        if book.format == "pdf":
            doc = convert_pdf(book, path, save_figure, progress)
            # Pages read by an earlier attempt saved their figures then.
            for row in PageCache.objects.filter(book=book).iterator():
                for f in row.data["figs"]:
                    assets[f["name"]] = DraftAsset(f["name"], f["key"], f["type"], f["w"], f["h"])
        else:
            doc = convert_epub(
                path, save_figure, lambda n, total: progress("Reading chapters", 0.05 + 0.8 * n / total, f"Part {n} of {total}")
            )
    doc.assets = list(assets.values())
    progress("Saving the book", 0.92)
    save_document(book, doc)
    PageCache.objects.filter(book=book).delete()


def settings_version() -> int:
    from .store import PIPELINE_VERSION

    return PIPELINE_VERSION


def delete_files(job: Job) -> None:
    get_storage().delete_prefix(job.payload["prefix"])


def embed(job: Job) -> None:
    from apps.ask.index import embed_book

    embed_book(job.book, lambda value, detail: queue.report(job, "Preparing Ask", value, detail))
