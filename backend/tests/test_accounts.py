import io
import json
import zipfile
from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client
from django.urls import get_resolver

from apps.accounts.models import User

from .conftest import client_for, new_id, run_jobs

pytestmark = pytest.mark.django_db
AUTH = "/api/_allauth/browser/v1/auth"


def post(client, path, body):
    return client.post(path, json.dumps(body), content_type="application/json")


def test_only_invited_addresses_can_sign_up():
    good = {"email": "Reader@Example.com", "password": "correct horse battery"}
    assert post(Client(), f"{AUTH}/signup", {**good, "email": "stranger@example.com"}).status_code == 400
    assert not User.objects.exists()
    client = Client()
    assert post(client, f"{AUTH}/signup", good).status_code == 200
    assert User.objects.get().email == "reader@example.com"
    assert client.get("/api/session").json()["user"]["email"] == "reader@example.com"


def test_empty_invite_list_means_nobody(settings):
    settings.ALLOWED_EMAILS = set()
    reply = post(Client(), f"{AUTH}/signup", {"email": "reader@example.com", "password": "correct horse battery"})
    assert reply.status_code == 400


def test_sign_in_and_out(reader):
    client = Client()
    assert post(client, f"{AUTH}/login", {"email": reader.email, "password": "wrong"}).status_code == 400
    assert post(client, f"{AUTH}/login", {"email": reader.email, "password": "a long password here"}).status_code == 200
    assert client.get("/api/books").status_code == 200
    client.delete(f"{AUTH}/session")
    assert client.get("/api/books").status_code == 403


def test_google_starts_a_full_page_redirect_to_the_public_origin(settings):
    settings.SOCIALACCOUNT_PROVIDERS = {"google": {**settings.SOCIALACCOUNT_PROVIDERS["google"], "APPS": [{"client_id": "abc", "secret": "s", "key": ""}]}}
    reply = Client().post(
        "/api/_allauth/browser/v1/auth/provider/redirect",
        {"provider": "google", "callback_url": "http://localhost:5173/", "process": "login"},
        HTTP_HOST="folio-api.onrender.com",
    )
    assert reply.status_code == 302
    assert reply["Location"].startswith("https://accounts.google.com/")
    assert "redirect_uri=http%3A%2F%2Flocalhost%3A5173%2Faccounts%2Fgoogle%2Flogin%2Fcallback%2F" in reply["Location"]


def google_sign_in(settings, monkeypatch, email, verified=True):
    """The whole flow through our own URLs. Only the two calls to Google are replaced."""
    from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
    from allauth.socialaccount.providers.oauth2.client import OAuth2Client

    settings.SOCIALACCOUNT_PROVIDERS = {"google": {**settings.SOCIALACCOUNT_PROVIDERS["google"], "APPS": [{"client_id": "abc", "secret": "s", "key": ""}]}}
    monkeypatch.setattr(OAuth2Client, "get_access_token", lambda self, code, pkce_code_verifier=None, **k: {"access_token": "t"})
    monkeypatch.setattr(
        GoogleOAuth2Adapter, "complete_login",
        lambda self, request, app, token, **k: self.get_provider().sociallogin_from_response(
            request, {"sub": email, "email": email, "email_verified": verified, "name": "A Reader"}
        ),
    )  # fmt: skip
    client = Client()
    start = client.post(
        "/api/_allauth/browser/v1/auth/provider/redirect",
        {"provider": "google", "callback_url": "http://localhost:5173/", "process": "login"},
    )
    state = parse_qs(urlparse(start["Location"]).query)["state"][0]
    reply = client.get("/accounts/google/login/callback/", {"code": "c", "state": state})
    return client, reply


def test_google_signs_an_invited_reader_in(settings, monkeypatch):
    client, reply = google_sign_in(settings, monkeypatch, "reader@example.com")
    assert reply.status_code == 302 and reply["Location"] == "http://localhost:5173/"
    assert client.get("/api/session").json()["user"]["email"] == "reader@example.com"


def test_google_turns_a_stranger_away(settings, monkeypatch):
    client, reply = google_sign_in(settings, monkeypatch, "stranger@example.com")
    assert reply["Location"].startswith("http://localhost:5173/?error=signup_closed")
    assert client.get("/api/session").json()["user"] is None
    assert not User.objects.exists()


def test_google_joins_the_existing_account(settings, monkeypatch, reader, small_book):
    client, _ = google_sign_in(settings, monkeypatch, "reader@example.com")
    assert User.objects.count() == 1
    assert len(client.get("/api/books").json()) == 1


def test_unverified_google_address_cannot_take_an_account(settings, monkeypatch, reader):
    client, _ = google_sign_in(settings, monkeypatch, "reader@example.com", verified=False)
    assert client.get("/api/session").json()["user"] is None


def test_changes_need_a_csrf_token(reader):
    client = Client(enforce_csrf_checks=True)
    client.force_login(reader, backend="django.contrib.auth.backends.ModelBackend")
    assert client.patch("/api/account", "{}", content_type="application/json").status_code == 403
    client.get("/api/session")
    token = client.cookies["csrftoken"].value
    reply = client.patch("/api/account", '{"preferences": {"size": 20}}', content_type="application/json", headers={"X-CSRFToken": token})
    assert reply.status_code == 200


def test_health_check_needs_no_database(django_assert_num_queries):
    with django_assert_num_queries(0):
        assert Client().get("/healthz", HTTP_HOST="anything.internal").content == b"ok"


# One reader can never reach another's things


def patterns(resolver, prefix=""):
    for item in resolver.url_patterns:
        path = prefix + str(item.pattern)
        if hasattr(item, "url_patterns"):
            yield from patterns(item, path)
        else:
            yield path


def test_every_api_route_refuses_strangers():
    open_routes = {"api/session", "api/schema", "api/local-files/<str:token>"}
    checked = 0
    for path in patterns(get_resolver()):
        if not path.startswith("api/") or "_allauth" in path or path in open_routes:
            continue
        url = "/" + path.replace("<uuid:book_id>", new_id()).replace("<uuid:turn_id>", new_id())
        url = url.replace("<int:chapter_id>", "1").replace("<str:name>", "x")
        for method in ("get", "post", "put", "patch", "delete"):
            assert getattr(Client(), method)(url).status_code == 403, (method, url)
        checked += 1
    assert checked >= 25


def test_every_book_route_hides_other_readers_books(small_book, other_client, reader, provider):
    from apps.ask.models import Turn

    turn = Turn.objects.create(book=small_book, question="q", limit=1)
    chapter = small_book.chapters.first()
    checked = 0
    for path in patterns(get_resolver()):
        if "<uuid:book_id>" not in path:
            continue
        url = "/" + path.replace("<uuid:book_id>", str(small_book.id)).replace("<uuid:turn_id>", str(turn.id))
        url = url.replace("<int:chapter_id>", str(chapter.id)).replace("<str:name>", "i1")
        for method, body in (
            ("get", None), ("post", {"question": "x", "action": "merge", "title": "x"}),
            ("put", {"kind": "finished", "confirm": True}), ("patch", {"title": "stolen"}), ("delete", None),
        ):  # fmt: skip
            reply = getattr(other_client, method)(url, body, format="json") if body else getattr(other_client, method)(url)
            assert reply.status_code in (404, 405, 415), (method, url, reply.status_code)
        checked += 1
    assert checked == 17
    small_book.refresh_from_db()
    assert small_book.title == "A Small Book" and small_book.chapters.count() == 3


def test_lists_and_sync_stay_inside_the_account(client, other_client, small_book):
    from .test_reading import put, sync, turn

    identity = new_id()
    sync(client, put(small_book, identity, "private"))
    assert not sync(other_client, turn(small_book, 0, 1), put(small_book, identity, "stolen"))[0]["ok"]
    assert small_book.highlights.get().note == "private"
    assert other_client.get("/api/books").json() == []
    assert other_client.get("/api/words").json() == []
    found = other_client.get("/api/search?q=private").json()
    assert found["notes"] == [] and found["books"] == []


def test_highlight_id_from_another_reader_cannot_be_taken(client, other, small_book, add_book):
    from .sample_files import epub
    from .test_reading import put, sync

    identity = new_id()
    sync(client, put(small_book, identity, "private"))
    theirs = add_book(epub({"c.xhtml": "<p>Chapter 1 text</p><p>More text here</p>"}), "t.epub", owner=other)
    assert not sync(client_for(other), put(theirs, identity, "mine now"))[0]["ok"]
    assert small_book.highlights.get().note == "private"


def test_export_and_delete_account(client, reader, small_book):
    from apps.library.storage import get_storage

    from .test_reading import put, sync

    sync(client, put(small_book, new_id(), "remember"))
    data = b"".join(client.get("/api/account/export").streaming_content)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert "account.json" in names
    assert any(n.endswith("original.epub") for n in names) and any(n.endswith("notes.md") for n in names)
    folder = get_storage().path(small_book.file_key).parent
    assert client.delete("/api/account", {"email": "wrong@example.com"}, format="json").status_code == 400
    assert client.delete("/api/account", {"email": reader.email}, format="json").status_code == 204
    assert not User.objects.filter(id=reader.id).exists()
    run_jobs()
    assert not folder.exists()
