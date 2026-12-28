import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

from apps.ingest import supervisor  # noqa: E402  (needs the app registry)

supervisor.start_if_embedded()
