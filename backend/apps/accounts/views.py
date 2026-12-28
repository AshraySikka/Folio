from django.conf import settings
from django.contrib.auth import logout
from django.http import FileResponse
from django.middleware.csrf import get_token
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.errors import Problem

from .services import delete_account, export_data


class UserSerializer(serializers.Serializer):
    email = serializers.EmailField()
    preferences = serializers.DictField()
    ask_enabled = serializers.BooleanField(allow_null=True)
    has_password = serializers.SerializerMethodField()

    def get_has_password(self, user) -> bool:
        return user.has_usable_password()


class SessionSerializer(serializers.Serializer):
    app_name = serializers.CharField()
    google = serializers.BooleanField()
    password_reset = serializers.BooleanField()
    max_upload_mb = serializers.IntegerField()
    user = UserSerializer(allow_null=True)


class AccountPatch(serializers.Serializer):
    preferences = serializers.DictField(required=False)
    ask_enabled = serializers.BooleanField(required=False)


class DeleteRequest(serializers.Serializer):
    email = serializers.EmailField()


class Session(APIView):
    """First call of every visit. Sets the CSRF cookie."""

    permission_classes = [AllowAny]

    @extend_schema(responses=SessionSerializer)
    def get(self, request):
        get_token(request)
        data = {
            "app_name": settings.APP_NAME,
            "google": bool(settings.GOOGLE_CLIENT_ID),
            "password_reset": bool(settings.EMAIL_HOST),
            "max_upload_mb": settings.MAX_UPLOAD_BYTES // (1024 * 1024),
            "user": request.user if request.user.is_authenticated else None,
        }
        return Response(SessionSerializer(data).data)


class Account(APIView):
    @extend_schema(request=AccountPatch, responses=UserSerializer)
    def patch(self, request):
        data = AccountPatch(data=request.data)
        data.is_valid(raise_exception=True)
        user = request.user
        preferences = data.validated_data.get("preferences")
        if preferences is not None:
            if len(str(preferences)) > 20000:
                raise Problem("These settings are too large to save.")
            user.preferences = preferences
        if "ask_enabled" in data.validated_data:
            user.ask_enabled = data.validated_data["ask_enabled"]
        user.save(update_fields=["preferences", "ask_enabled"])
        return Response(UserSerializer(user).data)

    @extend_schema(request=DeleteRequest, responses={204: None})
    def delete(self, request):
        data = DeleteRequest(data=request.data)
        data.is_valid(raise_exception=True)
        if data.validated_data["email"].lower() != request.user.email:
            raise Problem("Type the email address of this account to confirm.")
        user = request.user
        logout(request)
        delete_account(user)
        return Response(status=204)


class AccountExport(APIView):
    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request):
        return FileResponse(export_data(request.user), as_attachment=True, filename="my-library.zip")
