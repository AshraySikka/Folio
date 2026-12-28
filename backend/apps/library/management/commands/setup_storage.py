from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.library.storage import S3Storage, get_storage

PROBE = "setup-check.txt"


class Command(BaseCommand):
    help = "Lets the browser upload straight to the bucket, then checks that files can be written and read."

    def handle(self, **options):
        storage = get_storage()
        if not isinstance(storage, S3Storage):
            self.stdout.write("Using the local folder. Nothing to set up.")
            return
        origins = sorted({settings.PUBLIC_ORIGIN, "http://localhost:5173"})
        try:
            storage.client.put_bucket_cors(
                Bucket=storage.bucket,
                CORSConfiguration={
                    "CORSRules": [
                        {
                            "AllowedOrigins": origins,
                            "AllowedMethods": ["GET", "PUT", "HEAD"],
                            "AllowedHeaders": ["*"],
                            "ExposeHeaders": ["Content-Length", "Content-Range", "Accept-Ranges", "ETag"],
                            "MaxAgeSeconds": 3600,
                        }
                    ]
                },
            )
            storage.write(PROBE, b"ok", "text/plain")
            if storage.read(PROBE) != b"ok":
                raise CommandError("The bucket returned something other than what was written.")
            storage.client.delete_object(Bucket=storage.bucket, Key=PROBE)
        except CommandError:
            raise
        except Exception as error:
            raise CommandError(f"The bucket is not ready: {error}") from error
        self.stdout.write(f"Bucket {storage.bucket} is ready for {', '.join(origins)}.")
