import pytest
from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from ...models import User
from .utils import SIGNUP

pytestmark = pytest.mark.django_db


@override_settings(ENV={"CAN_SIGN_UP": True})
@pytest.mark.parametrize(
    "cookies, accept, lang",
    [
        pytest.param({}, "lt", "lt", id="accept_lt"),
        pytest.param({}, "en", "en", id="accept_en"),
        pytest.param(
            {settings.LANGUAGE_COOKIE_NAME: "en"}, "lt", "en", id="cookie_en_over_lt"
        ),
        pytest.param(
            {settings.LANGUAGE_COOKIE_NAME: "lt"}, "en", "lt", id="cookie_lt_over_en"
        ),
    ],
)
def test_signup_takes_the_language_its_request_reads(client, cookies, accept, lang):
    client.cookies.load(cookies)

    response = client.post(reverse("users:signup"), SIGNUP, HTTP_ACCEPT_LANGUAGE=accept)
    follow = client.get(response["Location"])

    assert (
        User.objects.get(username="john").journal.lang,
        response.cookies[settings.LANGUAGE_COOKIE_NAME].value,
        follow["Content-Language"],
    ) == (lang, lang, lang)
