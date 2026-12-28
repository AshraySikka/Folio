import uuid

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.ask import providers
from apps.ingest import handlers, queue, services
from apps.library.models import Book
from apps.library.storage import get_storage

from .fake_provider import FakeProvider


@pytest.fixture(autouse=True)
def environment(settings, tmp_path, monkeypatch):
    settings.LOCAL_STORAGE_DIR = tmp_path / "files"
    settings.S3_BUCKET = ""
    settings.EMBEDDED_WORKER = False
    settings.ASK_INLINE = True
    settings.ALLOWED_EMAILS = {"reader@example.com", "other@example.com"}
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    get_storage.cache_clear()
    cache.clear()
    yield
    get_storage.cache_clear()


@pytest.fixture
def provider(monkeypatch):
    fake = FakeProvider()
    for module in ("answers", "index", "notes", "retrieval", "views"):
        monkeypatch.setattr(f"apps.ask.{module}.get_provider", lambda: fake)
    providers.get_provider.cache_clear()
    return fake


@pytest.fixture
def reader(db):
    return User.objects.create_user("reader@example.com", "a long password here", ask_enabled=True)


@pytest.fixture
def other(db):
    return User.objects.create_user("other@example.com", "a long password here", ask_enabled=True)


def client_for(user) -> APIClient:
    client = APIClient()
    client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
    return client


@pytest.fixture
def client(reader):
    return client_for(reader)


@pytest.fixture
def other_client(other):
    return client_for(other)


def run_jobs() -> None:
    """Runs waiting jobs in this process, so they share the test transaction."""
    while job := queue.claim():
        handlers.run(job)


@pytest.fixture
def add_book(reader):
    def add(data: bytes, name="book.pdf", owner=None, accept=True) -> Book:
        book, _, _ = services.start_upload(owner or reader, name, len(data))
        get_storage().write(book.file_key, data, "application/octet-stream")
        services.finish_upload(book)
        run_jobs()
        book.refresh_from_db()
        if accept and book.status == Book.Status.REVIEW:
            book.status = Book.Status.READY
            book.save()
        return Book.objects.get(id=book.id)

    return add


@pytest.fixture
def small_book(add_book):
    from .sample_files import epub

    parts = {
        f"c{n}.xhtml": f"<h2>Chapter {n}</h2>" + "".join(f"<p>Chapter {n} line {i}. {TEXTS[n][i]}</p>" for i in range(3))
        for n in (1, 2, 3)
    }
    return add_book(epub(parts, nav=[(f"Chapter {n}", f"c{n}.xhtml") for n in (1, 2, 3)]), "small.epub")


TEXTS = {
    1: ["Anna walked to the harbour before dawn.", "The lamp in the window was lit.", "She carried a letter for the captain."],
    2: ["The captain read the letter twice.", "He burned it in the stove.", "Anna asked him nothing."],
    3: ["The captain drowned that winter.", "Anna married the lamplighter.", "The letter had been a warning."],
}


def new_id() -> str:
    return str(uuid.uuid4())


