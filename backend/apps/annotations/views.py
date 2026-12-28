from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.library.access import get_readable_book
from config.errors import Problem

from .clippings import import_clippings, match_clippings
from .serializers import ClippingSerializer, ImportSummary
from .services import as_markdown


class Clippings(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(responses=ClippingSerializer(many=True))
    def get(self, request):
        match_clippings(request.user)
        rows = request.user.clippings.exclude(kind="bookmark").select_related("book")
        return Response(ClippingSerializer(rows, many=True).data)

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}},
        responses=ImportSummary,
    )
    def post(self, request):
        if "file" not in request.FILES:
            raise Problem("Choose My Clippings.txt.")
        return Response(import_clippings(request.user, request.FILES["file"].read()))

    @extend_schema(responses={204: None})
    def delete(self, request):
        """Clears the clippings list. Highlights already placed in books stay."""
        request.user.clippings.all().delete()
        return Response(status=204)


class NotesMarkdown(APIView):
    @extend_schema(responses={200: OpenApiTypes.STR})
    def get(self, request, book_id):
        book = get_readable_book(request, book_id)
        response = HttpResponse(as_markdown(book), content_type="text/markdown; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="notes.md"'
        return response
