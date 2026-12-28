from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.annotations.serializers import HighlightSerializer
from apps.library.access import get_readable_book

from .models import Bookmark, ReadingDay, VocabularyWord
from .progress import words_per_minute
from .sync import SyncRequest, SyncResult, apply_all


class BookmarkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bookmark
        fields = ["id", "bid", "offset", "ordinal", "snippet", "created_at"]


class MarksSerializer(serializers.Serializer):
    highlights = HighlightSerializer(many=True)
    bookmarks = BookmarkSerializer(many=True)


class SyncResponse(serializers.Serializer):
    results = SyncResult(many=True)


class WordSerializer(serializers.ModelSerializer):
    book_title = serializers.CharField(source="book.title", default="", read_only=True)

    class Meta:
        model = VocabularyWord
        fields = ["id", "word", "definition", "context", "box", "due_at", "created_at", "book_id", "book_title"]


class ReadingDaySerializer(serializers.ModelSerializer):
    class Meta:
        model = ReadingDay
        fields = ["date", "seconds", "words"]


class StatsSerializer(serializers.Serializer):
    words_per_minute = serializers.IntegerField(allow_null=True)
    days = ReadingDaySerializer(many=True)


class Marks(APIView):
    @extend_schema(responses=MarksSerializer)
    def get(self, request, book_id):
        book = get_readable_book(request, book_id)
        data = {"highlights": book.highlights.filter(deleted=False), "bookmarks": book.bookmarks.order_by("ordinal")}
        return Response(MarksSerializer(data).data)


class Sync(APIView):
    @extend_schema(request=SyncRequest, responses=SyncResponse)
    def post(self, request):
        data = SyncRequest(data=request.data)
        data.is_valid(raise_exception=True)
        return Response({"results": apply_all(request.user, data.validated_data["operations"])})


class Words(APIView):
    @extend_schema(responses=WordSerializer(many=True))
    def get(self, request):
        words = request.user.words.select_related("book").order_by("-created_at")
        return Response(WordSerializer(words, many=True).data)


class Stats(APIView):
    @extend_schema(responses=StatsSerializer)
    def get(self, request):
        since = timezone.now().date() - timedelta(days=30)
        days = request.user.reading_days.filter(date__gte=since).order_by("date")
        return Response(StatsSerializer({"words_per_minute": words_per_minute(request.user), "days": days}).data)
