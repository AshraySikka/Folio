from rest_framework import serializers

from .models import Book, Chapter


class ChapterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Chapter
        fields = ["id", "title", "kind", "start", "end"]


class PositionSerializer(serializers.Serializer):
    bid = serializers.CharField()
    offset = serializers.IntegerField()
    ordinal = serializers.IntegerField()
    at = serializers.DateTimeField()
    furthest = serializers.IntegerField()
    furthest_bid = serializers.CharField()


class BookSerializer(serializers.ModelSerializer):
    tags = serializers.SlugRelatedField("name", many=True, read_only=True)
    collections = serializers.SlugRelatedField("name", many=True, read_only=True)
    progress = serializers.SerializerMethodField()
    reading_state = serializers.SerializerMethodField()
    cover_version = serializers.SerializerMethodField()

    class Meta:
        model = Book
        fields = [
            "id", "title", "author", "language", "format", "status", "mode", "error", "page_count",
            "word_count", "block_count", "confidence", "warnings", "guard_on", "hide_future_titles",
            "content_version", "cover_version", "created_at", "opened_at", "finished_at", "tags",
            "collections", "progress", "reading_state", "file_size",
        ]  # fmt: skip

    def get_progress(self, book) -> float:
        state = getattr(book, "state", None)
        return state.fraction if state else 0

    def get_reading_state(self, book) -> str:
        if book.finished_at:
            return "finished"
        return "reading" if getattr(book, "state", None) else "unread"

    def get_cover_version(self, book) -> str:
        return book.cover_key.rsplit("-", 1)[-1].split(".")[0] if book.cover_key else ""


class BookDetailSerializer(BookSerializer):
    chapters = ChapterSerializer(many=True, read_only=True)
    position = serializers.SerializerMethodField()
    page_labels = serializers.DictField(child=serializers.CharField())

    class Meta(BookSerializer.Meta):
        fields = [*BookSerializer.Meta.fields, "chapters", "position", "page_labels"]

    def get_position(self, book) -> PositionSerializer(allow_null=True):
        state = getattr(book, "state", None)
        return PositionSerializer(state).data if state else None


class BookPatch(serializers.Serializer):
    title = serializers.CharField(max_length=500, required=False)
    author = serializers.CharField(max_length=500, required=False, allow_blank=True)
    mode = serializers.ChoiceField(Book.Mode.choices, required=False)
    guard_on = serializers.BooleanField(required=False)
    hide_future_titles = serializers.BooleanField(required=False)
    finished = serializers.BooleanField(required=False)
    tags = serializers.ListField(child=serializers.CharField(max_length=60), required=False, max_length=30)
    collections = serializers.ListField(child=serializers.CharField(max_length=120), required=False, max_length=30)
    accept = serializers.BooleanField(required=False)


class ChapterEdit(serializers.Serializer):
    action = serializers.ChoiceField(["rename", "merge", "split"])
    title = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    bid = serializers.CharField(max_length=16, required=False, default="")


class MarkSerializer(serializers.Serializer):
    t = serializers.CharField()
    s = serializers.IntegerField()
    e = serializers.IntegerField()
    ref = serializers.CharField(required=False)


class BlockSerializer(serializers.Serializer):
    id = serializers.CharField()
    n = serializers.IntegerField()
    t = serializers.CharField()
    x = serializers.CharField()
    m = MarkSerializer(many=True, required=False)
    p = serializers.IntegerField(required=False)
    e = serializers.DictField(required=False)


class ContentSerializer(serializers.Serializer):
    content_version = serializers.IntegerField()
    blocks = BlockSerializer(many=True)


class SearchHit(serializers.Serializer):
    bid = serializers.CharField()
    ordinal = serializers.IntegerField()
    page = serializers.IntegerField(allow_null=True)
    before = serializers.CharField()
    match = serializers.CharField()
    after = serializers.CharField()
    offset = serializers.IntegerField()


class BookSearchResult(serializers.Serializer):
    results = SearchHit(many=True)
    hidden_ahead = serializers.IntegerField()


class LibraryPassage(SearchHit):
    book_id = serializers.UUIDField()
    book_title = serializers.CharField()


class LibraryBookHit(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField()
    author = serializers.CharField()


class LibraryNoteHit(serializers.Serializer):
    id = serializers.UUIDField()
    book_id = serializers.UUIDField()
    book_title = serializers.CharField()
    text = serializers.CharField()
    note = serializers.CharField()
    bid = serializers.CharField()


class LibrarySearchResult(serializers.Serializer):
    books = LibraryBookHit(many=True)
    notes = LibraryNoteHit(many=True)
    passages = LibraryPassage(many=True)
    hidden_ahead = serializers.IntegerField()


class UrlSerializer(serializers.Serializer):
    url = serializers.CharField()
