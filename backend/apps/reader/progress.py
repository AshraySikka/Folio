"""Reading position, the furthest point reached, and reading speed."""
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from apps.library.models import Book

from .models import ReadingDay, ReadingState

MIN_WORDS_FOR_SPEED = 2500


def spoiler_limit(book: Book) -> int | None:
    """The last block ordinal it is safe to show, or None when nothing needs hiding."""
    if not book.guard_on or book.finished_at:
        return None
    boundary = getattr(book, "boundary", None)
    if boundary is not None:
        return boundary.ordinal
    state = getattr(book, "state", None)
    return state.furthest if state else -1


def body_start(book: Book) -> int:
    first = book.chapters.exclude(kind="front").order_by("start").first()
    return first.start if first else 0


def record_position(book: Book, event: dict) -> ReadingState | None:
    """Applies one position event. Events may arrive late and out of order from other devices."""
    wanted = [event["bid"], event["reached_bid"], event.get("from_bid") or event["bid"]]
    ordinals = dict(book.blocks.filter(bid__in=wanted).values_list("bid", "ordinal"))
    if event["bid"] not in ordinals:
        return None
    ordinal = ordinals[event["bid"]]
    reached = max(ordinal, ordinals.get(event["reached_bid"], ordinal))
    began = ordinals.get(wanted[2], ordinal)
    at = min(event["at"], timezone.now())
    state, created = ReadingState.objects.get_or_create(
        book=book, defaults={"bid": event["bid"], "ordinal": ordinal, "at": at, "furthest": -1}
    )
    sequential = event["kind"] == "turn"
    # Skipping a preface or contents list to reach the first chapter is not a jump ahead.
    if sequential and began <= max(state.furthest + 1, body_start(book)) and reached > state.furthest:
        state.furthest = reached
        advance_boundary(book, began, reached)
    if created or at >= state.at:
        state.bid, state.offset, state.ordinal = event["bid"], event["offset"], ordinal
        state.reached, state.at = reached, at
        if event["kind"] == "jump":
            state.jumped_at = at
    state.furthest_bid = (
        book.blocks.filter(ordinal=max(0, state.furthest)).values_list("bid", flat=True).first() or ""
    )
    state.save()
    Book.objects.filter(id=book.id).update(opened_at=timezone.now())
    if state.furthest >= book.block_count - 1 and not book.finished_at and book.block_count:
        Book.objects.filter(id=book.id).update(finished_at=timezone.now())
    record_speed(book.owner_id, event)
    return state


def advance_boundary(book: Book, began: int, reached: int) -> None:
    """Reading on from the answer the reader gave moves the Ask boundary with them."""
    boundary = getattr(book, "boundary", None)
    if boundary is not None and began <= boundary.ordinal + 1 and reached > boundary.ordinal:
        from apps.ask.boundary import set_to_ordinal

        set_to_ordinal(boundary, reached)


def record_speed(owner_id: int, event: dict) -> None:
    seconds, words = event.get("seconds", 0), event.get("words", 0)
    # Ignore pages that were flicked past or left open.
    if seconds <= 0 or words <= 0 or not 60 <= words / seconds * 60 <= 900:
        return
    day, _ = ReadingDay.objects.get_or_create(owner_id=owner_id, date=event["at"].date())
    day.seconds += int(seconds)
    day.words += int(words)
    day.save()


def words_per_minute(user) -> int | None:
    since = timezone.now().date() - timedelta(days=60)
    total = user.reading_days.filter(date__gte=since).aggregate(s=Sum("seconds"), w=Sum("words"))
    if (total["w"] or 0) < MIN_WORDS_FOR_SPEED:
        return None
    return round(total["w"] / total["s"] * 60)
