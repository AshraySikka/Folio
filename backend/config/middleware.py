from django.conf import settings
from django.http import HttpResponse


class HealthCheckMiddleware:
    """Answers /healthz before host checks and without the database, so Neon can sleep."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)


class CanonicalHostMiddleware:
    """Vercel forwards requests with the Render host name. The browser only ever sees the
    public origin, so every absolute URL (including the Google callback) must use that."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.META["HTTP_HOST"] = settings.PUBLIC_HOST
        request.META.pop("HTTP_X_FORWARDED_HOST", None)
        if settings.PUBLIC_IS_HTTPS:
            request.META["wsgi.url_scheme"] = "https"
            request.environ["wsgi.url_scheme"] = "https"
        return self.get_response(request)
