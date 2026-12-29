"""Sign up and password reset with a 6 digit code."""

import importlib
import json
import re

import pytest
from django.test import Client
from django.urls import clear_url_caches

from apps.accounts.models import User

pytestmark = pytest.mark.django_db
AUTH = "/api/_allauth/browser/v1/auth"
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def codes_on(settings):
    settings.ACCOUNT_EMAIL_VERIFICATION = "mandatory"
    settings.ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = True
    clear_url_caches()
    importlib.invalidate_caches()


def post(client, path, body=None):
    return client.post(f"{AUTH}/{path}", json.dumps(body or {}), content_type="application/json")


def last_code(mailoutbox) -> str:
    return re.search(r"^\d{6}$", mailoutbox[-1].body, re.MULTILINE).group()


def test_sign_up_needs_the_emailed_code(mailoutbox):
    client = Client()
    assert post(client, "signup", {"email": "reader@example.com", "password": PASSWORD}).status_code == 401
    assert client.get("/api/session").json()["user"] is None
    code = last_code(mailoutbox)
    wrong = "000000" if code != "000000" else "111111"
    assert post(client, "email/verify", {"key": wrong}).status_code == 400
    assert post(client, "email/verify", {"key": code}).status_code == 200
    assert client.get("/api/session").json()["user"]["email"] == "reader@example.com"


def test_a_new_code_can_be_sent(mailoutbox):
    client = Client()
    post(client, "signup", {"email": "reader@example.com", "password": PASSWORD})
    from django.core.cache import cache

    cache.clear()  # asking again within a few seconds is refused
    assert post(client, "email/verify/resend").status_code == 200
    assert len(mailoutbox) == 2
    assert post(client, "email/verify", {"key": last_code(mailoutbox)}).status_code == 200


def test_three_wrong_codes_end_the_attempt(mailoutbox):
    client = Client()
    post(client, "signup", {"email": "reader@example.com", "password": PASSWORD})
    code = last_code(mailoutbox)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(3):
        client.post(f"{AUTH}/email/verify", json.dumps({"key": wrong}), content_type="application/json")
        from django.core.cache import cache

        cache.clear()  # the rate limit is one try per 10 seconds
    assert post(client, "email/verify", {"key": code}).status_code == 409


def test_password_reset_with_a_code(reader, mailoutbox):
    client = Client()
    assert post(client, "password/request", {"email": reader.email}).status_code == 401
    body = {"key": last_code(mailoutbox), "password": "a brand new passphrase"}
    assert post(client, "password/reset", body).status_code in (200, 401)
    assert User.objects.get(id=reader.id).check_password("a brand new passphrase")


def test_reset_for_a_stranger_looks_the_same_and_sends_no_code(mailoutbox):
    client = Client()
    assert post(client, "password/request", {"email": "other@example.com"}).status_code == 401
    assert not any(re.search(r"^\d{6}$", m.body, re.MULTILINE) for m in mailoutbox)
