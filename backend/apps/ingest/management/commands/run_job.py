import logging
import threading

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection

from apps.ingest import handlers, queue
from apps.ingest.models import Job

log = logging.getLogger("folio.jobs")


class Command(BaseCommand):
    help = "Runs one claimed job. Started by the supervisor."

    def add_arguments(self, parser):
        parser.add_argument("job_id")

    def handle(self, job_id, **options):
        job = Job.objects.select_related("book").get(id=job_id)
        stop = threading.Event()
        threading.Thread(target=self._heartbeat, args=(job_id, stop), daemon=True).start()
        try:
            handlers.run(job)
        finally:
            stop.set()

    @staticmethod
    def _heartbeat(job_id, stop):
        while not stop.wait(settings.JOB_LEASE_SECONDS / 3):
            try:
                queue.extend_lease(job_id)
            except Exception:
                log.exception("could not extend lease")
            finally:
                connection.close()
