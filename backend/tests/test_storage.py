"""Runs the real S3 code against moto's S3 server, including signed links used by a browser."""
import httpx
import pytest
from moto.server import ThreadedMotoServer

from apps.library.storage import MissingFile, S3Storage


@pytest.fixture
def s3(settings):
    server = ThreadedMotoServer(port=0)
    server.start()
    host, port = server.get_host_and_port()
    settings.S3_BUCKET, settings.S3_ENDPOINT = f"folio-{port}", f"http://{host}:{port}"
    settings.S3_ACCESS_KEY, settings.S3_SECRET_KEY, settings.S3_REGION = "a", "b", "us-east-2"
    storage = S3Storage()
    storage.client.create_bucket(Bucket=storage.bucket, CreateBucketConfiguration={"LocationConstraint": "us-east-2"})
    yield storage
    server.stop()


def test_browser_upload_and_download(s3, tmp_path):
    url = s3.upload_url("users/1/a.pdf", "application/pdf", 5)
    assert f"/{s3.bucket}/users/1/a.pdf?" in url  # path style
    assert "checksum" not in url.lower()
    assert "content-length" in url.lower()  # the size is part of the signature
    assert httpx.put(url, content=b"hello", headers={"Content-Type": "application/pdf"}).status_code == 200
    assert s3.size("users/1/a.pdf") == 5
    assert httpx.get(s3.download_url("users/1/a.pdf")).content == b"hello"
    s3.fetch("users/1/a.pdf", tmp_path / "x")
    assert (tmp_path / "x").read_bytes() == b"hello"


def test_delete_prefix_leaves_neighbours(s3):
    s3.write("users/1/books/a/one", b"1", "text/plain")
    s3.write("users/1/books/a/two", b"2", "text/plain")
    s3.write("users/1/books/ab/three", b"3", "text/plain")
    s3.delete_prefix("users/1/books/a/")
    with pytest.raises(MissingFile):
        s3.size("users/1/books/a/one")
    assert s3.read("users/1/books/ab/three") == b"3"




def test_setup_command_allows_the_site_to_upload(s3, settings, capsys):
    from django.core.management import call_command

    from apps.library.storage import get_storage

    get_storage.cache_clear()
    settings.PUBLIC_ORIGIN = "https://folio.example"
    call_command("setup_storage")
    assert "ready" in capsys.readouterr().out
    rule = s3.client.get_bucket_cors(Bucket=s3.bucket)["CORSRules"][0]
    assert "https://folio.example" in rule["AllowedOrigins"] and "PUT" in rule["AllowedMethods"]
