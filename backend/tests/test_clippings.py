import io

import pytest

from apps.annotations.clippings import parse
from apps.annotations.models import Highlight

from . import sample_files as files

SAMPLE = """\ufeffPride and Prejudice (Penguin Classics) (Austen, Jane)
- Your Highlight on page 3 | Location 101-102 | Added on Sunday, 4 January 2026 10:11:12

However little known the feelings
==========
Pride and Prejudice (Penguin Classics) (Austen, Jane)
- Your Highlight on page 3 | Location 101-104 | Added on Sunday, 4 January 2026 10:11:40

However little known the feelings or views of such a man may be on his first entering a neighbourhood
==========
Pride and Prejudice (Penguin Classics) (Austen, Jane)
- Your Note on page 3 | Location 104 | Added on Sunday, 4 January 2026 10:12:00

Irony from the start
==========
Pride and Prejudice (Penguin Classics) (Austen, Jane)
- Your Bookmark on page 9 | Location 140 | Added on Sunday, 4 January 2026 10:12:30


==========
A Book Not Here (Someone Else)
- Your Highlight on page 1 | Location 5-6 | Added on Sunday, 4 January 2026 10:13:00

Kept in the list
==========
"""


@pytest.mark.parametrize(("line", "kind", "location"), [
    ("- Ihre Markierung auf Seite 12 | bei Position 170-172 | Hinzugef\u00fcgt am Sonntag, 4. Januar 2026", "highlight", "170-172"),
    ("- Votre surlignement sur la page 12 | emplacement 170-172 | Ajout\u00e9 le dimanche 4 janvier 2026", "highlight", "170-172"),
    ("- Tu subrayado en la p\u00e1gina 12 | posici\u00f3n 170-172 | A\u00f1adido el domingo", "highlight", "170-172"),
    ("- La tua nota a pagina 12 | posizione 170 | Aggiunto in data", "note", "170"),
    ("- Seu destaque ou posi\u00e7\u00e3o 170-172 | Adicionado: domingo", "highlight", "170-172"),
    ("- \u4f4d\u7f6eNo. 170-172\u306e\u30cf\u30a4\u30e9\u30a4\u30c8 | \u4f5c\u6210\u65e5", "highlight", "170-172"),
    ("- \u60a8\u5728\u4f4d\u7f6e #170-172\u7684\u6807\u6ce8 | \u6dfb\u52a0\u4e8e", "highlight", "170-172"),
    ("- Je bladwijzer op pagina 3 | locatie 44 | Toegevoegd op", "bookmark", "44"),
])  # fmt: skip
def test_languages(line, kind, location):
    entry = parse(f"Title (Author)\r\n{line}\r\n\r\nWords\r\n==========\r\n".encode())[0]
    assert (entry.kind, entry.location, entry.author) == (kind, location, "Author")


@pytest.mark.django_db
def test_import_places_and_keeps_the_rest(client, add_book):
    book = add_book(files.novel_epub(chapters=2), "p.epub")

    def send():
        upload = io.BytesIO(SAMPLE.encode())
        upload.name = "My Clippings.txt"
        return client.post("/api/clippings", {"file": upload}).json()

    assert send() == {"read": 5, "new": 4, "placed": 2, "unmatched": 1}
    item = Highlight.objects.get()
    assert item.book == book and item.note == "Irony from the start" and item.source == "kindle"
    block = book.blocks.get(bid=item.start_bid)
    assert block.text[item.start_offset : item.end_offset] == item.text
    assert send()["new"] == 0 and Highlight.objects.count() == 1
    waiting = [c for c in client.get("/api/clippings").json() if not c["placed"]]
    assert [c["title"] for c in waiting] == ["A Book Not Here"]


@pytest.mark.django_db
def test_other_files_are_refused(client):
    upload = io.BytesIO(b"hello")
    upload.name = "x.txt"
    assert client.post("/api/clippings", {"file": upload}).status_code == 400
