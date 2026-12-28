from rest_framework import serializers

from .models import Clipping, Highlight


class HighlightSerializer(serializers.ModelSerializer):
    class Meta:
        model = Highlight
        fields = [
            "id", "start_bid", "start_offset", "end_bid", "end_offset", "ordinal", "text", "colour",
            "note", "source", "detached", "created_at", "updated_at",
        ]  # fmt: skip


class ClippingSerializer(serializers.ModelSerializer):
    book_title = serializers.CharField(source="book.title", default="", read_only=True)
    placed = serializers.SerializerMethodField()

    class Meta:
        model = Clipping
        fields = ["id", "book_id", "book_title", "title", "author", "kind", "location", "added", "text", "placed"]

    def get_placed(self, clipping) -> bool:
        return clipping.highlight_id is not None


class ImportSummary(serializers.Serializer):
    read = serializers.IntegerField()
    new = serializers.IntegerField()
    placed = serializers.IntegerField()
    unmatched = serializers.IntegerField()
