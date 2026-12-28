"""Question in, checked answer out. Nothing unchecked is ever saved or shown."""
import logging
import re
import threading
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, connection
from django.utils import timezone

from apps.library.models import Book
from config.errors import Problem

from . import boundary, prompts, spending
from .index import request_embedding
from .models import Turn
from .providers import ProviderError, Refused, get_provider
from .retrieval import Passage, retrieve

log = logging.getLogger("folio.ask")

SAFE_REPLY = "Nothing up to this point answers that."
HISTORY = 4
STALE = timedelta(minutes=6)


def ask(book: Book, question: str) -> Turn:
    user = book.owner
    if not get_provider().can_answer:
        raise Problem("Ask is not set up on this server.", "not_configured", 503)
    if not user.ask_enabled:
        raise Problem("Turn on Ask first.", "needs_consent", 403)
    if boundary.needs_question(book):
        raise Problem("Say where you are in the book first.", "needs_boundary", 409)
    spending.check_rate(user)
    spending.check_budget(user)
    limit, offset = boundary.effective_limit(book)
    request_embedding(book)
    turn = Turn.objects.create(book=book, question=question, limit=limit, limit_offset=offset)
    if settings.ASK_INLINE:
        answer(turn)
    else:
        threading.Thread(target=_in_background, args=(turn.id,), daemon=True).start()
    return turn


def _in_background(turn_id) -> None:
    close_old_connections()
    try:
        answer(Turn.objects.select_related("book__owner").get(id=turn_id))
    except Turn.DoesNotExist:
        pass  # the chat was cleared
    finally:
        connection.close()


def answer(turn: Turn) -> None:
    try:
        passages = retrieve(turn.book, turn.question, (turn.limit, turn.limit_offset))
        sentences, outcome = compose(turn, passages)
        turn.sentences = sentences
        turn.answer = " ".join(s["text"] for s in sentences) if sentences else SAFE_REPLY
        turn.outcome = outcome
        turn.max_used = max((p.ordinal for p in passages), default=-1)
        turn.status = Turn.Status.DONE
    except ProviderError:
        turn.status, turn.error = Turn.Status.FAILED, "Ask could not be reached. Please try again."
    except Exception:
        log.exception("ask failed", extra={"turn": str(turn.id)})
        turn.status, turn.error = Turn.Status.FAILED, "Something went wrong. Please try again."
    # update() so that a turn deleted meanwhile, because the boundary moved back, stays deleted.
    Turn.objects.filter(id=turn.id).update(
        sentences=turn.sentences, answer=turn.answer, outcome=turn.outcome,
        max_used=turn.max_used, status=turn.status, error=turn.error,
    )  # fmt: skip


def compose(turn: Turn, passages: list[Passage]) -> tuple[list[dict], str]:
    """Two tries, then the safe reply."""
    if not passages:
        return [], "no_passages"
    history = previous_turns(turn)
    outcome = "not_in_passages"
    for attempt in (1, 2):
        try:
            sentences = draft(turn, passages, history, second_try=attempt == 2)
        except Refused:
            return [], "refused"
        if not sentences:
            return [], outcome
        verdict = well_formed(sentences, passages) or check(turn, passages, sentences)
        if verdict is None:
            return sentences, "answered" if attempt == 1 else "answered_second_try"
        outcome = verdict
        log.info("draft rejected", extra={"turn": str(turn.id), "reason": verdict, "attempt": attempt})
    return [], outcome


def previous_turns(turn: Turn) -> list[Turn]:
    earlier = turn.book.turns.filter(
        status=Turn.Status.DONE, created_at__lt=turn.created_at, max_used__lte=turn.limit
    ).exclude(sentences=[])
    return list(earlier.order_by("-created_at")[:HISTORY])[::-1]


def draft(turn, passages, history, second_try) -> list[dict]:
    prompt = prompts.answer_prompt(passages, turn.question, history, second_try)
    reply, spent = get_provider().complete(
        settings.ANSWER_MODEL, prompts.ANSWER_SYSTEM, prompt, prompts.ANSWER_SCHEMA
    )
    spending.record(turn.book.owner, "answer", spent)
    if not reply["answerable"]:
        return []
    return [
        {"text": tidy(s["text"]), "refs": list(dict.fromkeys(i.strip("[] ") for i in s["ids"]))}
        for s in reply["sentences"]
        if s["text"].strip()
    ]


def tidy(text: str) -> str:
    text = re.sub(r"\s*\u2014\s*", ", ", text.strip())
    return re.sub(r"\s*\[[0-9a-f]{12}\]", "", text)


def well_formed(sentences, passages) -> str | None:
    """Checks that need no model: every sentence cites a passage that was really supplied."""
    known = {p.bid for p in passages}
    if any(not s["refs"] or not set(s["refs"]) <= known for s in sentences):
        return "bad_citation"
    return None


def check(turn, passages, sentences) -> str | None:
    """None when the draft may be shown, otherwise the reason it may not."""
    prompt = prompts.check_prompt(passages, turn.question, sentences)
    try:
        verdict, spent = get_provider().complete(
            settings.CHECK_MODEL, prompts.CHECK_SYSTEM, prompt, prompts.CHECK_SCHEMA
        )
    except Refused:
        return "check_refused"
    spending.record(turn.book.owner, "check", spent)
    supported = {row["number"] for row in verdict["sentences"] if row["supported"]}
    if any(number not in supported for number in range(1, len(sentences) + 1)):
        return "unsupported"
    if turn.book.guard_on and verdict["hints_later"]:
        return "hints_later"
    return "outside_knowledge" if verdict["outside_knowledge"] else None


def expire_stale(book: Book) -> None:
    """A restart can lose a question that was being answered."""
    book.turns.filter(status=Turn.Status.PENDING, created_at__lt=timezone.now() - STALE).update(
        status=Turn.Status.FAILED, error="This question was interrupted. Please ask again."
    )
