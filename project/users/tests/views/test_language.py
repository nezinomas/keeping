import re

import pytest
from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from ....config.settings import production
from ....journals.tests.helpers import set_journal_lang
from .utils import SIGNUP, year_cover

pytestmark = pytest.mark.django_db

COOKIE_FLAGS = ("max-age", "secure", "httponly", "samesite", "path", "domain")
HARDENED = {
    "LANGUAGE_COOKIE_AGE": 123,
    "LANGUAGE_COOKIE_SECURE": True,
    "LANGUAGE_COOKIE_HTTPONLY": True,
    "LANGUAGE_COOKIE_SAMESITE": "Strict",
    "LANGUAGE_COOKIE_DOMAIN": "example.com",
}


def _language_cookie(response):
    return response.cookies[settings.LANGUAGE_COOKIE_NAME]


def _flags(cookie):
    return {flag: cookie[flag] for flag in COOKIE_FLAGS}


DEFAULT_FLAGS = {
    "max-age": 365 * 24 * 60 * 60,
    "secure": "",
    "httponly": "",
    "samesite": "",
    "path": "/",
    "domain": "",
}
HARDENED_FLAGS = {
    "max-age": 123,
    "secure": True,
    "httponly": True,
    "samesite": "Strict",
    "path": "/",
    "domain": "example.com",
}


def _save_settings(client, lang):
    url = reverse("users:tab_journal")
    return client.post(url, {"lang": lang, "title": "xxx"})


def _log_in(client, user):
    return client.post(
        reverse("users:login"), {"username": user.username, "password": "123"}
    )


def _sign_up(client, user):
    return client.post(reverse("users:signup"), SIGNUP)


def _save_settings_of(client, user):
    client.force_login(user)
    return _save_settings(client, "lt")


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "act", [_log_in, _sign_up, _save_settings_of], ids=["login", "signup", "settings"]
)
@pytest.mark.parametrize(
    "cookie_settings, flags",
    [
        pytest.param({}, DEFAULT_FLAGS, id="default"),
        pytest.param(HARDENED, HARDENED_FLAGS, id="hardened"),
    ],
)
def test_a_language_cookie_carries_the_configured_flags(
    main_user, client, act, cookie_settings, flags
):
    with override_settings(**cookie_settings):
        response = act(client, main_user)

    assert _flags(_language_cookie(response)) == flags


def test_production_hardens_the_language_cookie():
    hardened = {
        name: getattr(production, name)
        for name in (
            "LANGUAGE_COOKIE_SECURE",
            "LANGUAGE_COOKIE_HTTPONLY",
            "LANGUAGE_COOKIE_SAMESITE",
        )
    }

    assert hardened == {
        "LANGUAGE_COOKIE_SECURE": True,
        "LANGUAGE_COOKIE_HTTPONLY": True,
        "LANGUAGE_COOKIE_SAMESITE": "Strict",
    }


def _lang_label(text):
    return rf'<label\b[^>]*\sfor="id_lang"[^>]*>\s*{text}<'


@pytest.mark.parametrize(
    "journal_lang, accept, label",
    [
        pytest.param("lt", "en", "Svetainės kalba", id="lt_over_en"),
        pytest.param("en", "lt", "Journal language", id="en_over_lt"),
        pytest.param("lt", "de", "Svetainės kalba", id="lt_over_de"),
        pytest.param("en", "de", "Journal language", id="en_over_de"),
    ],
)
def test_journal_language_beats_accept_language(
    main_user, client_logged, journal_lang, accept, label
):
    set_journal_lang(main_user, journal_lang)

    response = client_logged.get(
        reverse("users:settings_index"), HTTP_ACCEPT_LANGUAGE=accept
    )
    content = response.content.decode()

    assert response["Content-Language"] == journal_lang
    assert f'<html lang="{journal_lang}">' in content
    assert len(re.findall(_lang_label(label), content)) == 1


def _keep_the_cookie(client):
    pass


def _drop_the_cookie(client):
    del client.cookies[settings.LANGUAGE_COOKIE_NAME]


@pytest.mark.parametrize(
    "after_save", [_keep_the_cookie, _drop_the_cookie], ids=["kept", "dropped"]
)
@pytest.mark.parametrize("old, new", [("en", "lt"), ("lt", "en")])
def test_saved_language_applies_to_the_next_request(
    main_user, client_logged, old, new, after_save
):
    set_journal_lang(main_user, old)
    _save_settings(client_logged, new)
    after_save(client_logged)

    response = client_logged.get(reverse("bookkeeping:tab_overview"))

    assert response["Content-Language"] == new


@pytest.mark.parametrize(
    "cookie, accept, months",
    [("en", "lt", ["January", "December"]), ("lt", "en", ["Sausis", "Gruodis"])],
)
def test_anonymous_request_follows_the_cookie(client, cookie, accept, months):
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = cookie

    response = client.get(reverse("users:login"), HTTP_ACCEPT_LANGUAGE=accept)
    _, _, caption = year_cover(response.content.decode())

    assert (response["Content-Language"], caption[::2]) == (cookie, months)
