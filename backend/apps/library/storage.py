"""One small interface over Neon Object Storage, with a local folder for development."""
import mimetypes
import shutil
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from django.conf import settings
from django.core import signing

UPLOAD_SECONDS = 60 * 60
DOWNLOAD_SECONDS = 60 * 60


class MissingFile(Exception):
    pass


class S3Storage:
    def __init__(self):
        self.bucket = settings.S3_BUCKET
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT or None,
            region_name=settings.S3_REGION,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                # Newer SDKs add a checksum to signed uploads that a browser cannot send.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                retries={"max_attempts": 4, "mode": "standard"},
            ),
        )

    def upload_url(self, key: str, content_type: str, size: int) -> str:
        return self.client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": size,
            },
            ExpiresIn=UPLOAD_SECONDS,
        )

    def download_url(self, key: str) -> str:
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=DOWNLOAD_SECONDS
        )

    def size(self, key: str) -> int:
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"]
        except ClientError as error:
            raise MissingFile(key) from error

    def write(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def read(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except ClientError as error:
            raise MissingFile(key) from error

    def fetch(self, key: str, target: Path) -> None:
        try:
            self.client.download_file(self.bucket, key, str(target))
        except ClientError as error:
            raise MissingFile(key) from error

    def delete_prefix(self, prefix: str) -> None:
        pages = self.client.get_paginator("list_objects_v2")
        for page in pages.paginate(Bucket=self.bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                self.client.delete_object(Bucket=self.bucket, Key=item["Key"])


class LocalStorage:
    """Same behaviour on disk. Links are signed and served by apps.library.views.local_file."""

    salt = "local-file"

    def __init__(self):
        self.root = settings.LOCAL_STORAGE_DIR

    def path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise MissingFile(key)
        return path

    def _url(self, payload: dict) -> str:
        return f"{settings.PUBLIC_ORIGIN}/api/local-files/{signing.dumps(payload, salt=self.salt)}"

    def upload_url(self, key: str, content_type: str, size: int) -> str:
        return self._url({"put": key, "size": size})

    def download_url(self, key: str) -> str:
        return self._url({"get": key})

    def size(self, key: str) -> int:
        try:
            return self.path(key).stat().st_size
        except FileNotFoundError as error:
            raise MissingFile(key) from error

    def write(self, key: str, data: bytes, content_type: str) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        try:
            return self.path(key).read_bytes()
        except FileNotFoundError as error:
            raise MissingFile(key) from error

    def fetch(self, key: str, target: Path) -> None:
        try:
            shutil.copyfile(self.path(key), target)
        except FileNotFoundError as error:
            raise MissingFile(key) from error

    def delete_prefix(self, prefix: str) -> None:
        shutil.rmtree(self.path(prefix), ignore_errors=True)


@lru_cache
def get_storage() -> S3Storage | LocalStorage:
    return S3Storage() if settings.S3_BUCKET else LocalStorage()


def content_type_for(key: str) -> str:
    return mimetypes.guess_type(key)[0] or "application/octet-stream"


def book_prefix(book) -> str:
    return f"users/{book.owner_id}/books/{book.id}/"
