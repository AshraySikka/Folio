import re

from django.core import signing
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ingest.services import delete_book
from config.errors import Problem

from . import search, services
from .access import get_book, get_readable_book
from .epub_export import export_epub
from .models import Book, Collection, Tag
from .serializers import (
    BookDetailSerializer,
    BookPatch,
    BookSearchResult,
    BookSerializer,
    ChapterEdit,
    ContentSerializer,
    LibrarySearchResult,
    UrlSerializer,
)
from .storage import LocalStorage, MissingFile, content_type_for, get_storage


def detail(request, book_id) -> Response:
    book = Book.objects.select_related("state").prefetch_related("chapters", "tags", "collections")
    return Response(BookDetailSerializer(book.get(id=book_id, owner=request.user)).data)


class Books(APIView):
    @extend_schema(responses=BookSerializer(many=True))
    def get(self, request):
        books = (
            Book.objects.filter(owner=request.user)
            .exclude(status=Book.Status.UPLOADING)
            .select_related("state")
            .prefetch_related("tags", "collections")
            .order_by(F("opened_at").desc(nulls_last=True), "-created_at")
        )
        return Response(BookSerializer(books, many=True).data)


class BookView(APIView):
    @extend_schema(responses=BookDetailSerializer)
    def get(self, request, book_id):
        get_book(request, book_id)
        return detail(request, book_id)

    @extend_schema(request=BookPatch, responses=BookDetailSerializer)
    def patch(self, request, book_id):
        book = get_book(request, book_id)
        data = BookPatch(data=request.data)
        data.is_valid(raise_exception=True)
        changes = data.validated_data
        if changes.get("mode") == Book.Mode.ORIGINAL and book.format != "pdf":
            raise Problem("Original pages are only available for PDF files.")
        for name in ("title", "author", "mode", "guard_on", "hide_future_titles"):
            if name in changes:
                setattr(book, name, changes[name])
        if "finished" in changes:
            book.finished_at = timezone.now() if changes["finished"] else None
        book.save()
        if "tags" in changes:
            services.set_labels(book, request.user, Tag, changes["tags"])
        if "collections" in changes:
            services.set_labels(book, request.user, Collection, changes["collections"])
        if changes.get("accept"):
            services.accept_review(book)
        return detail(request, book_id)

    @extend_schema(responses={204: None})
    def delete(self, request, book_id):
        delete_book(get_book(request, book_id))
        return Response(status=204)


class ChapterView(APIView):
    @extend_schema(request=ChapterEdit, responses=BookDetailSerializer)
    def post(self, request, book_id, chapter_id):
        book = get_readable_book(request, book_id)
        data = ChapterEdit(data=request.data)
        data.is_valid(raise_exception=True)
        edit = data.validated_data
        if edit["action"] == "rename":
            services.rename_chapter(book, chapter_id, edit["title"])
        elif edit["action"] == "merge":
            services.merge_chapter(book, chapter_id)
        else:
            services.split_chapter(book, chapter_id, edit["bid"], edit["title"])
        return detail(request, book_id)


class Content(APIView):
    """The text of a range of blocks, or of the whole book for offline reading."""

    @extend_schema(
        parameters=[OpenApiParameter("start", int), OpenApiParameter("end", int)], responses=ContentSerializer
    )
    def get(self, request, book_id):
        book = get_readable_book(request, book_id)
        blocks = book.blocks.all()
        try:
            if "start" in request.query_params:
                blocks = blocks.filter(ordinal__gte=int(request.query_params["start"]))
            if "end" in request.query_params:
                blocks = blocks.filter(ordinal__lte=int(request.query_params["end"]))
        except ValueError as error:
            raise Problem("start and end must be numbers.") from error
        return Response(
            {
                "content_version": book.content_version,
                "blocks": [services.block_payload(b) for b in blocks.defer("book").iterator()],
            }
        )


def picture(data: bytes, key: str) -> HttpResponse:
    response = HttpResponse(data, content_type=content_type_for(key))
    response["Cache-Control"] = "private, max-age=31536000, immutable"
    response["Content-Security-Policy"] = "default-src 'none'"
    return response


class Cover(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, book_id):
        book = get_book(request, book_id)
        try:
            return picture(get_storage().read(book.cover_key), book.cover_key)
        except (MissingFile, IsADirectoryError) as error:
            raise Http404 from error

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}},
        responses=BookDetailSerializer,
    )
    def post(self, request, book_id):
        book = get_readable_book(request, book_id)
        if "file" not in request.FILES:
            raise Problem("Choose a picture.")
        services.set_cover(book, request.FILES["file"])
        return detail(request, book_id)


class Figure(APIView):
    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, book_id, name):
        asset = get_book(request, book_id).assets.filter(name=name).first()
        if asset is None:
            raise Http404
        try:
            return picture(get_storage().read(asset.key), asset.key)
        except MissingFile as error:
            raise Http404 from error


class OriginalFile(APIView):
    @extend_schema(responses=UrlSerializer)
    def get(self, request, book_id):
        return Response({"url": get_storage().download_url(get_book(request, book_id).file_key)})


class ExportEpub(APIView):
    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, book_id):
        book = get_readable_book(request, book_id)
        name = re.sub(r"[^\w\s-]", "", book.title).strip()[:80] or "book"
        return FileResponse(
            export_epub(book), as_attachment=True, filename=f"{name}.epub", content_type="application/epub+zip"
        )


QUERY = OpenApiParameter("q", str, required=True)


def query_text(request) -> str:
    query = request.query_params.get("q", "").strip()[:200]
    if len(query) < 2:
        raise Problem("Type at least two letters.")
    return query


class BookSearch(APIView):
    @extend_schema(parameters=[QUERY, OpenApiParameter("ahead", bool)], responses=BookSearchResult)
    def get(self, request, book_id):
        ahead = request.query_params.get("ahead") in ("1", "true")
        return Response(search.search_book(get_readable_book(request, book_id), query_text(request), ahead))


class LibrarySearch(APIView):
    @extend_schema(parameters=[QUERY], responses=LibrarySearchResult)
    def get(self, request):
        return Response(search.search_library(request.user, query_text(request)))


@csrf_exempt
def local_file(request, token):
    """Development stand in for signed storage links. The signature is the permission."""
    storage = get_storage()
    if not isinstance(storage, LocalStorage):
        raise Http404
    try:
        ticket = signing.loads(token, salt=storage.salt, max_age=3600)
    except signing.BadSignature as error:
        raise Http404 from error
    if request.method == "PUT" and "put" in ticket:
        if int(request.headers.get("Content-Length") or 0) != ticket["size"]:
            return HttpResponse(status=400)
        path = storage.path(ticket["put"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            while chunk := request.read(1024 * 1024):
                handle.write(chunk)
        return HttpResponse(status=200)
    if request.method == "GET" and "get" in ticket:
        path = storage.path(ticket["get"])
        if not path.exists():
            raise Http404
        return FileResponse(path.open("rb"), content_type=content_type_for(ticket["get"]))
    return HttpResponse(status=405)
