"""The only ways views fetch reader data. Everything starts from the signed in user."""
from django.http import Http404

from .models import Book, Collection, Tag


def get_book(request, book_id) -> Book:
    try:
        return Book.objects.get(id=book_id, owner=request.user)
    except Book.DoesNotExist as error:
        raise Http404 from error


def get_readable_book(request, book_id) -> Book:
    book = get_book(request, book_id)
    if book.content_version == 0:
        raise Http404
    return book


def owned(model: type[Collection] | type[Tag], user, ids) -> list:
    return list(model.objects.filter(owner=user, id__in=ids))
