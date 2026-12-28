from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

urlpatterns = [
    # Google returns to /accounts/google/login/callback/ on the public origin.
    path("accounts/", include("allauth.urls")),
    path("api/_allauth/", include("allauth.headless.urls")),
    path("api/schema", SpectacularAPIView.as_view(permission_classes=[], authentication_classes=[])),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.library.urls")),
    path("api/", include("apps.ingest.urls")),
    path("api/", include("apps.reader.urls")),
    path("api/", include("apps.annotations.urls")),
    path("api/", include("apps.ask.urls")),
]
