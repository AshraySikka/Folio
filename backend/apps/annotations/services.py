import uuid

from .models import Highlight


def put_highlight(book, data: dict, at) -> Highlight | None:
    """Creates or edits a highlight. When two devices changed the note, both notes are kept."""
    base = data.pop("base", None)
    places = dict(book.blocks.filter(bid__in=[data["start_bid"], data["end_bid"]]).values_list("bid", "ordinal"))
    existing = Highlight.objects.select_for_update().filter(id=data["id"]).first()
    if existing is None:
        if len(places) < len({data["start_bid"], data["end_bid"]}):
            raise LookupError("unknown block")
        data["ordinal"] = places[data["start_bid"]]
        return Highlight.objects.create(book=book, created_at=at, updated_at=at, **data)
    if existing.book_id != book.id:
        raise LookupError("not this reader's highlight")
    if existing.deleted:
        # The note was edited on one device after the highlight was removed on another.
        if not data["note"] or data["note"] == existing.note:
            return None
        existing.deleted = False
    changed_elsewhere = base is not None and existing.updated_at > base
    if changed_elsewhere and existing.note and data["note"] and existing.note != data["note"]:
        data["ordinal"] = existing.ordinal
        data["id"] = uuid.uuid5(existing.id, data["note"])
        copy, _ = Highlight.objects.get_or_create(
            id=data.pop("id"), defaults={"book": book, "created_at": at, "updated_at": at, **data}
        )
        return copy
    if changed_elsewhere and existing.note and not data["note"]:
        data["note"] = existing.note
    existing.colour, existing.note = data["colour"], data["note"]
    existing.updated_at = max(at, existing.updated_at)
    existing.save()
    return existing


def delete_highlight(book, highlight_id, at) -> None:
    # An edit made after this deletion wins.
    book.highlights.filter(id=highlight_id, updated_at__lte=at).update(deleted=True, updated_at=at)


def as_markdown(book, include_colour=True) -> str:
    lines = [f"# {book.title}"]
    if book.author:
        lines.append(f"by {book.author}")
    chapters = list(book.chapters.all())
    current = None
    for item in book.highlights.filter(deleted=False).order_by("detached", "ordinal", "start_offset"):
        chapter = next((c for c in chapters if c.start <= item.ordinal <= c.end), None)
        heading = "Without a place in the text" if item.detached else (chapter.title if chapter else "")
        if heading != current:
            lines += ["", f"## {heading or 'Untitled chapter'}"]
            current = heading
        quoted = "\n".join(f"> {line}" for line in item.text.splitlines() or [""])
        lines += ["", quoted]
        if item.note:
            lines += ["", item.note]
        if include_colour:
            lines += ["", f"_{item.get_colour_display()}, {item.created_at:%d %B %Y}_"]
    return "\n".join(lines) + "\n"
