from datetime import timedelta

import pytest
from django.utils import timezone

from apps.library.models import Book
from apps.reader.models import ReadingState

from . import sample_files as files
from .conftest import new_id

pytestmark = pytest.mark.django_db


def bid(book, ordinal):
    return book.blocks.get(ordinal=ordinal).bid


def sync(client, *operations):
    reply = client.post("/api/sync", {"operations": list(operations)}, format="json")
    assert reply.status_code == 200, reply.json()
    return reply.json()["results"]


def turn(book, start, end, kind="turn", minutes=0, **data):
    payload = {"bid": bid(book, start), "offset": 0, "reached_bid": bid(book, end), "kind": kind, **data}
    return {"op": "position", "book": str(book.id), "at": (timezone.now() - timedelta(minutes=minutes)).isoformat(), "data": payload}


def test_only_page_turns_move_the_furthest_point(client, small_book):
    sync(client, turn(small_book, 0, 2, minutes=9))
    sync(client, turn(small_book, 10, 11, kind="jump", minutes=8))
    state = ReadingState.objects.get()
    assert (state.furthest, state.ordinal) == (2, 10)
    sync(client, turn(small_book, 11, 11, minutes=7))
    assert ReadingState.objects.get().furthest == 2
    sync(client, turn(small_book, 3, 5, minutes=6))
    assert ReadingState.objects.get().furthest == 5


def test_late_events_do_not_move_the_position_back(client, small_book):
    sync(client, turn(small_book, 3, 4, minutes=1), turn(small_book, 0, 2, minutes=30))
    assert ReadingState.objects.get().ordinal == 3


def test_reading_to_the_end_finishes_the_book(client, small_book):
    sync(client, turn(small_book, 0, small_book.block_count - 1))
    assert Book.objects.get().finished_at


def test_speed_needs_enough_reading(client, small_book):
    sync(client, turn(small_book, 0, 1, seconds=60, words=250))
    assert client.get("/api/stats").json()["words_per_minute"] is None
    sync(client, turn(small_book, 0, 1, seconds=600, words=2500), turn(small_book, 0, 1, seconds=2, words=900))
    assert client.get("/api/stats").json()["words_per_minute"] == 250


def put(book, identity, note="", base=None, minutes=0):
    data = {"id": identity, "start_bid": bid(book, 1), "start_offset": 0, "end_bid": bid(book, 1), "end_offset": 9,
            "text": "Chapter 1", "colour": "sage", "note": note, "base": base}  # fmt: skip
    return {"op": "highlight.put", "book": str(book.id), "at": (timezone.now() - timedelta(minutes=minutes)).isoformat(), "data": data}


def highlights(client, book):
    return client.get(f"/api/books/{book.id}/marks").json()["highlights"]


def test_conflicting_notes_are_both_kept(client, small_book):
    one = new_id()
    sync(client, put(small_book, one, minutes=20))
    base = highlights(client, small_book)[0]["updated_at"]
    sync(client, put(small_book, one, "from the phone", base, minutes=10))
    edit = put(small_book, one, "from the iPad", base, minutes=5)
    sync(client, edit)
    sync(client, edit)  # sent twice after a lost reply
    assert sorted(h["note"] for h in highlights(client, small_book)) == ["from the iPad", "from the phone"]


def test_deleting_and_resending(client, small_book):
    one = new_id()
    create = put(small_book, one, minutes=5)
    remove = {"op": "highlight.delete", "book": str(small_book.id), "at": timezone.now().isoformat(), "data": {"id": one}}
    sync(client, create, create)
    assert len(highlights(client, small_book)) == 1
    sync(client, remove, create)
    assert highlights(client, small_book) == []


def test_one_bad_change_does_not_block_the_rest(client, small_book):
    results = sync(client, {"op": "highlight.put", "book": str(small_book.id), "at": timezone.now().isoformat(), "data": {}}, turn(small_book, 0, 1))
    assert [r["ok"] for r in results] == [False, True]


def test_bookmarks_and_words(client, small_book):
    mark, word = new_id(), new_id()
    now = timezone.now().isoformat()
    sync(
        client,
        {"op": "bookmark.put", "book": str(small_book.id), "at": now, "data": {"id": mark, "bid": bid(small_book, 2), "offset": 0, "snippet": "x"}},
        {"op": "word.put", "book": str(small_book.id), "at": now, "data": {"id": word, "word": "Harbour", "definition": "a port"}},
        {"op": "word.review", "at": now, "data": {"id": word, "known": True}},
    )
    assert client.get(f"/api/books/{small_book.id}/marks").json()["bookmarks"][0]["ordinal"] == 2
    saved = client.get("/api/words").json()[0]
    assert (saved["word"], saved["box"], saved["book_title"]) == ("harbour", 1, "A Small Book")


def test_notes_export_as_markdown(client, small_book):
    sync(client, put(small_book, new_id(), "worth another look"))
    text = client.get(f"/api/books/{small_book.id}/notes.md").content.decode()
    assert "# A Small Book" in text and "> Chapter 1" in text and "worth another look" in text


def test_marks_survive_reprocessing(client, reader, add_book):
    from apps.ingest import services
    from apps.library.storage import get_storage

    from .conftest import run_jobs

    book = add_book(files.novel_epub(chapters=3), "p.epub")
    target = book.blocks.get(ordinal=20)
    words = target.text[5:40]
    sync(client, {"op": "highlight.put", "book": str(book.id), "at": timezone.now().isoformat(), "data": {
        "id": new_id(), "start_bid": target.bid, "start_offset": 5, "end_bid": target.bid, "end_offset": 40,
        "text": words, "colour": "sky"}}, turn(book, 0, 20))  # fmt: skip
    # A new version of the converter adds a line before everything and changes one paragraph.
    parts = files.novel("pride")["chapters"][:3]
    body = {f"c{i}.xhtml": "<p>An added line.</p><h2>Chapter</h2>" + "".join(
        f"<p>{p.replace('&', 'and')}{' Added.' if n == 19 else ''}</p>" for n, p in enumerate(c["paragraphs"])) for i, c in enumerate(parts)}  # fmt: skip
    get_storage().write(book.file_key, files.epub(body), "application/epub+zip")
    services.reprocess(Book.objects.get(id=book.id))
    run_jobs()
    moved = highlights(client, book)[0]
    assert not moved["detached"]
    block = book.blocks.get(bid=moved["start_bid"])
    assert block.text[moved["start_offset"] : moved["end_offset"]] == words
    assert block.ordinal == 21
    assert ReadingState.objects.get(book=book).furthest <= 21
