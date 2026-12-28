from django.conf import settings
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.library.access import get_readable_book
from config.errors import Problem

from . import answers, boundary, notes, prompts, spending
from .index import request_embedding
from .models import Turn
from .providers import ProviderError, get_provider


class SentenceSerializer(serializers.Serializer):
    text = serializers.CharField()
    refs = serializers.ListField(child=serializers.CharField())


class TurnSerializer(serializers.ModelSerializer):
    sentences = SentenceSerializer(many=True)

    class Meta:
        model = Turn
        fields = ["id", "question", "answer", "sentences", "status", "error", "created_at"]


class PlaceSerializer(serializers.Serializer):
    ordinal = serializers.IntegerField()
    label = serializers.CharField()


class AskStateSerializer(serializers.Serializer):
    configured = serializers.BooleanField()
    enabled = serializers.BooleanField(allow_null=True)
    guard_on = serializers.BooleanField()
    needs_boundary = serializers.BooleanField()
    boundary = PlaceSerializer(allow_null=True)
    furthest = PlaceSerializer(allow_null=True)
    spent_usd = serializers.FloatField()
    cap_usd = serializers.FloatField()
    turns = TurnSerializer(many=True)


class BoundaryRequest(serializers.Serializer):
    kind = serializers.ChoiceField(["page", "chapter", "finished"])
    bid = serializers.CharField(max_length=16, required=False)
    offset = serializers.IntegerField(min_value=0, required=False)
    chapter_id = serializers.IntegerField(required=False)
    confirm = serializers.BooleanField(default=False)


class QuestionRequest(serializers.Serializer):
    question = serializers.CharField(max_length=1000)


class CharacterSerializer(serializers.Serializer):
    name = serializers.CharField()
    about = serializers.CharField()


class ChapterNoteSerializer(serializers.Serializer):
    start = serializers.IntegerField()
    title = serializers.CharField(allow_blank=True)
    summary = serializers.CharField()
    characters = CharacterSerializer(many=True)


class NotesSerializer(serializers.Serializer):
    chapters = ChapterNoteSerializer(many=True)
    missing = serializers.IntegerField()
    working = serializers.BooleanField()


class TranslateRequest(serializers.Serializer):
    text = serializers.CharField(max_length=4000)
    language = serializers.CharField(max_length=40)


class TranslateResponse(serializers.Serializer):
    translation = serializers.CharField()


def state(request, book_id) -> Response:
    book = get_readable_book(request, book_id)
    answers.expire_stale(book)
    place = getattr(book, "boundary", None)
    far = boundary.furthest(book)

    def described(ordinal):
        return {"ordinal": ordinal, "label": boundary.label(book, ordinal)}

    data = {
        "configured": get_provider().can_answer,
        "enabled": request.user.ask_enabled,
        "guard_on": book.guard_on,
        "needs_boundary": boundary.needs_question(book),
        "boundary": described(place.ordinal) if place else None,
        "furthest": described(far) if far >= 0 else None,
        "spent_usd": round(spending.spent_this_month(request.user), 4),
        "cap_usd": settings.ASK_MONTHLY_CAP_USD,
        "turns": book.turns.all(),
    }
    return Response(AskStateSerializer(data).data)


class Ask(APIView):
    @extend_schema(responses=AskStateSerializer)
    def get(self, request, book_id):
        return state(request, book_id)

    @extend_schema(request=QuestionRequest, responses={202: TurnSerializer})
    def post(self, request, book_id):
        data = QuestionRequest(data=request.data)
        data.is_valid(raise_exception=True)
        turn = answers.ask(get_readable_book(request, book_id), data.validated_data["question"])
        return Response(TurnSerializer(turn).data, status=202)

    @extend_schema(responses={204: None})
    def delete(self, request, book_id):
        get_readable_book(request, book_id).turns.all().delete()
        return Response(status=204)


class TurnView(APIView):
    @extend_schema(responses=TurnSerializer)
    def get(self, request, book_id, turn_id):
        book = get_readable_book(request, book_id)
        answers.expire_stale(book)
        return Response(TurnSerializer(get_object_or_404(book.turns, id=turn_id)).data)


class BoundaryView(APIView):
    @extend_schema(request=BoundaryRequest, responses=AskStateSerializer)
    def put(self, request, book_id):
        data = BoundaryRequest(data=request.data)
        data.is_valid(raise_exception=True)
        book = get_readable_book(request, book_id)
        boundary.set_boundary(book, data.validated_data)
        request_embedding(book)
        return state(request, book_id)


class NotesView(APIView):
    @extend_schema(responses=NotesSerializer)
    def get(self, request, book_id):
        return Response(NotesSerializer(notes.existing_notes(get_readable_book(request, book_id))).data)

    @extend_schema(request=None, responses=NotesSerializer)
    def post(self, request, book_id):
        book = get_readable_book(request, book_id)
        require_ask(request.user)
        notes.start(book)
        return Response(NotesSerializer(notes.existing_notes(book)).data)


def require_ask(user) -> None:
    if not get_provider().can_answer:
        raise Problem("Ask is not set up on this server.", "not_configured", 503)
    if not user.ask_enabled:
        raise Problem("Turn on Ask first.", "needs_consent", 403)


class Translate(APIView):
    @extend_schema(request=TranslateRequest, responses=TranslateResponse)
    def post(self, request):
        data = TranslateRequest(data=request.data)
        data.is_valid(raise_exception=True)
        require_ask(request.user)
        spending.check_budget(request.user)
        text, language = data.validated_data["text"], data.validated_data["language"]
        prompt = prompts.fenced("language", language) + "\n\n" + prompts.fenced("passage", text)
        try:
            reply, spent = get_provider().complete(
                settings.CHECK_MODEL, prompts.TRANSLATE_SYSTEM, prompt, prompts.TRANSLATE_SCHEMA
            )
        except ProviderError as error:
            raise Problem("The translation could not be made. Please try again.", "provider", 502) from error
        spending.record(request.user, "translate", spent)
        return Response(reply)
