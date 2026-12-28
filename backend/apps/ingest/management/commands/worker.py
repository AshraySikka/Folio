from django.core.management.base import BaseCommand

from apps.ingest import supervisor


class Command(BaseCommand):
    help = "Runs jobs as a separate service. Set EMBEDDED_WORKER=false on the API first."

    def add_arguments(self, parser):
        parser.add_argument("--poll", type=float, default=10, help="Seconds between checks")
        parser.add_argument("--once", action="store_true", help="Run what is due, then exit")

    def handle(self, poll, once, **options):
        if once:
            supervisor.drain()
        else:
            supervisor.run_forever(poll_seconds=poll)
