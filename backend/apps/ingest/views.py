from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.library.access import get_book

from . import services
from .models import Job


class UploadRequest(serializers.Serializer):
    file_name = serializers.CharField(max_length=300)
    size = serializers.IntegerField()


class UploadTicket(serializers.Serializer):
    book_id = serializers.UUIDField()
    url = serializers.CharField()
    content_type = serializers.CharField()


class JobSerializer(serializers.ModelSerializer):
    class Meta:
        model = Job
        fields = ["id", "kind", "status", "stage", "detail", "progress", "error"]


class StartUpload(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "upload"

    @extend_schema(request=UploadRequest, responses=UploadTicket)
    def post(self, request):
        data = UploadRequest(data=request.data)
        data.is_valid(raise_exception=True)
        book, url, content_type = services.start_upload(request.user, **data.validated_data)
        return Response({"book_id": book.id, "url": url, "content_type": content_type}, status=201)


class FinishUpload(APIView):
    @extend_schema(request=None, responses=JobSerializer)
    def post(self, request, book_id):
        return Response(JobSerializer(services.finish_upload(get_book(request, book_id))).data)


class BookJob(APIView):
    @extend_schema(responses=JobSerializer)
    def get(self, request, book_id):
        job = get_book(request, book_id).jobs.filter(kind=Job.Kind.INGEST).order_by("-created_at").first()
        return Response(JobSerializer(job).data if job else None)


class Reprocess(APIView):
    @extend_schema(request=None, responses=JobSerializer)
    def post(self, request, book_id):
        return Response(JobSerializer(services.reprocess(get_book(request, book_id))).data)
