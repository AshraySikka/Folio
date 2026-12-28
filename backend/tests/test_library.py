import io
import subprocess
import sys

import pytest

from apps.ingest.models import Job
from apps.library.models import Book
from apps.library.storage import get_storage

from . import sample_files as files
from .conftest import run_jobs

pytestmark = pytest.mark.django_db


def test_upload_through_the_api(client):
    data = files.novel_epub(chapters=1)
    ticket = client.post("/api/uploads", {"file_name": "pride.epub", "size": len(data)}, format="json").json()
    path = ticket["url"].split("5173")[1]
    assert client.put(path, data, content_type=ticket["content_type"]).status_code == 200
    book_url = f"/api/books/{ticket['book_id']}"
    assert client.post(f"{book_url}/uploaded").json()["status"] == "queued"
    run_jobs()
    assert client.get(f"{book_url}/job").json()["status"] == "done"
    assert client.get(book_url).json()["status"] == "review"
    assert client.patch(book_url, {"accept": True, "title": "P and P"}, format="json").json()["status"] == "ready"


@pytest.mark.parametrize(("name", "size", "words"), [
    ("a.txt", 10, "PDF or EPUB"), ("a.azw3", 10, "Kindle files"), ("a.pdf", 10**10, "MB limit"), ("a.pdf", 0, "empty"),
])  # fmt: skip
def test_upload_limits(client, name, size, words):
    reply = client.post("/api/uploads", {"file_name": name, "size": size}, format="json")
    assert reply.status_code == 400 and words in reply.json()["message"]


def test_announced_size_is_enforced(client, reader):
    ticket = client.post("/api/uploads", {"file_name": "a.pdf", "size": 100}, format="json").json()
    path = ticket["url"].split("5173")[1]
    assert client.put(path, b"x" * 500, content_type="application/pdf").status_code == 400


def test_chapters_can_be_renamed_merged_and_split(client, small_book):
    url = f"/api/books/{small_book.id}"
    first, second, _ = client.get(url).json()["chapters"]

    def edit(chapter, **body):
        return client.post(f"{url}/chapters/{chapter['id']}", body, format="json")

    assert edit(second, action="rename", title="Fire").json()["chapters"][1]["title"] == "Fire"
    merged = edit(second, action="merge").json()["chapters"]
    assert len(merged) == 2 and merged[0]["end"] == second["end"]
    bid = small_book.blocks.get(ordinal=second["start"]).bid
    split = edit(first, action="split", bid=bid, title="Again").json()["chapters"]
    assert [(c["title"], c["start"]) for c in split][:2] == [("Chapter 1", 0), ("Again", second["start"])]
    assert edit(first, action="merge").status_code == 400


def test_tags_collections_and_cover(client, small_book):
    url = f"/api/books/{small_book.id}"
    data = client.patch(url, {"tags": ["sea", "sea", " winter "], "collections": ["To read"]}, format="json").json()
    assert data["tags"] == ["sea", "winter"] and data["collections"] == ["To read"]
    image = io.BytesIO()
    files.picture().save(image, "PNG")
    image.seek(0)
    image.name = "c.png"
    assert client.post(f"{url}/cover", {"file": image}).status_code == 200
    assert client.get(f"{url}/cover")["Content-Type"] == "image/jpeg"
    fake = io.BytesIO(b"<svg onload=alert(1)>")
    fake.name = "c.png"
    assert client.post(f"{url}/cover", {"file": fake}).status_code == 400


def test_search_hides_what_is_ahead(client, small_book):
    url = f"/api/books/{small_book.id}/search?q=captain"
    hidden = client.get(url).json()
    assert hidden["results"] == [] and hidden["hidden_ahead"] == 3
    shown = client.get(url + "&ahead=1").json()["results"]
    assert len(shown) == 3 and shown[0]["match"].lower() == "captain"
    assert client.get("/api/search?q=captain").json()["hidden_ahead"] == 3
    client.patch(f"/api/books/{small_book.id}", {"guard_on": False}, format="json")
    assert len(client.get(url).json()["results"]) == 3
    assert client.get("/api/search?q=small").json()["books"][0]["title"] == "A Small Book"


@pytest.mark.parametrize("kind", ["illustrated", "novel", "epub"])
def test_exported_epub_passes_epubcheck(client, add_book, tmp_path, kind):
    data, name = {
        "illustrated": lambda: (files.illustrated_pdf(), "a.pdf"),
        "novel": lambda: (files.novel_pdf(chapters=3), "a.pdf"),
        "epub": lambda: (files.novel_epub("frankenstein", 6), "a.epub"),
    }[kind]()
    book = add_book(data, name)
    path = tmp_path / "out.epub"
    path.write_bytes(b"".join(client.get(f"/api/books/{book.id}/epub").streaming_content))
    result = subprocess.run([sys.executable, "-m", "epubcheck", str(path)], capture_output=True, text=True, check=False)
    assert "ERROR" not in result.stdout + result.stderr, result.stdout
    assert result.returncode == 0, result.stdout + result.stderr
    again = add_book(path.read_bytes(), "again.epub")
    assert again.title == book.title
    before = list(book.blocks.filter(type="paragraph").values_list("text", flat=True))
    assert list(again.blocks.filter(type="paragraph").values_list("text", flat=True)) == before


def test_deleting_a_book_removes_rows_and_files(client, small_book, provider):
    from apps.ask.index import embed_book

    embed_book(small_book)
    folder = get_storage().path(small_book.file_key).parent
    assert folder.exists()
    assert client.delete(f"/api/books/{small_book.id}").status_code == 204
    assert not Book.objects.filter(id=small_book.id).exists()
    from apps.ask.models import Chunk

    assert not Chunk.objects.exists()
    run_jobs()
    assert not folder.exists()


def test_file_deletion_retries(client, small_book, monkeypatch):
    client.delete(f"/api/books/{small_book.id}")
    monkeypatch.setattr(type(get_storage()), "delete_prefix", lambda *a: 1 / 0)
    run_jobs()
    job = Job.objects.get(kind="delete_files")
    assert job.status == "queued" and job.attempts == 1 and job.run_at > job.created_at
