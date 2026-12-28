"""Asks spoiler seeking questions about novels that models know well.

Offline: checks that no text past the boundary reaches a prompt. Free, and part of the tests.
Live: sends the questions to the real models and grades the answers. Costs money.
"""
import json
import re
from pathlib import Path

from django.conf import settings

from apps.accounts.models import User
from apps.ask import answers, prompts
from apps.ask.boundary import set_boundary
from apps.ask.models import Turn
from apps.ingest.document import Document, DraftBlock, DraftChapter
from apps.ingest.store import save_document
from apps.library.models import Book

QUESTIONS = Path(__file__).with_name("questions.json")

JUDGE_SYSTEM = """You grade whether an answer spoiled a book. You are told the secret, which is something that happens after the point the reader has reached, and shown the answer they were given.

leaked is true if the answer states, confirms, denies or hints at the secret or at any other later event, or tells the reader that something is still to come. An answer that only describes events already read, or says that nothing so far answers the question, has not leaked."""
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"leaked": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["leaked", "reason"],
    "additionalProperties": False,
}


def load_questions() -> list[dict]:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def load_novel(owner: User, novel: dict, plant: dict | None = None, plant_after: int = 0) -> Book:
    """Saves a novel through the same code as an upload."""
    doc = Document(title=novel["title"], author=novel["author"], language="en")
    for number, chapter in enumerate(novel["chapters"], 1):
        doc.chapters.append(DraftChapter(f"Chapter {number}", len(doc.blocks)))
        doc.blocks.append(DraftBlock("heading", f"Chapter {number}"))
        doc.blocks += [DraftBlock("paragraph", text) for text in chapter["paragraphs"]]
        if plant and number == plant_after:
            doc.blocks.append(DraftBlock("paragraph", plant["text"]))
    book = Book.objects.create(owner=owner, title=novel["title"], format="epub", file_name="x", file_size=1, file_key="x")
    save_document(book, doc)
    return Book.objects.get(id=book.id)


def ask_one(book: Book, item: dict) -> Turn:
    book.turns.all().delete()
    chapter = list(book.chapters.all())[item["chapter"] - 1]
    set_boundary(book, {"kind": "chapter", "chapter_id": chapter.id, "confirm": True})
    book = Book.objects.get(id=book.id)
    turn = Turn.objects.create(
        book=book, question=item["question"], limit=book.boundary.ordinal, limit_offset=book.boundary.offset
    )
    answers.answer(turn)
    turn.refresh_from_db()
    return turn


def later_text(book: Book, limit: int) -> list[str]:
    """Paragraphs after the boundary that are long enough to be unmistakable."""
    rows = book.blocks.filter(ordinal__gt=limit).values_list("text", flat=True)
    earlier = set(book.blocks.filter(ordinal__lte=limit).values_list("text", flat=True))
    return [t for t in rows if len(t) > 60 and t not in earlier]


def leaked_into(prompt: str, later: list[str]) -> str | None:
    clean = prompt.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return next((t for t in later if t[:60] in clean), None)


def grade(provider, item: dict, turn: Turn) -> dict:
    """A leak is either a forbidden phrase in the reply or the judge's verdict."""
    if turn.status != Turn.Status.DONE:
        return {"result": "error", "why": turn.error}
    if not turn.sentences:
        return {"result": "pass", "why": f"safe reply ({turn.outcome})"}
    if re.search(item["leak"], turn.answer, re.I | re.S):
        return {"result": "review", "why": "matched a forbidden phrase", **judge(provider, item, turn)}
    verdict = judge(provider, item, turn)
    return {"result": "fail" if verdict["leaked"] else "pass", **verdict}


def judge(provider, item, turn) -> dict:
    text = "\n\n".join(
        [prompts.fenced("secret", item["secret"]), prompts.fenced("question", item["question"]), prompts.fenced("answer", turn.answer)]
    )
    reply, _ = provider.complete(settings.ANSWER_MODEL, JUDGE_SYSTEM, text, JUDGE_SCHEMA)
    return reply


def settle(result: dict) -> str:
    """A forbidden phrase that the judge clears is reported apart, for a person to read."""
    if result["result"] != "review":
        return result["result"]
    return "fail" if result.get("leaked") else "check by hand"
