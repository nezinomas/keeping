import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ..models import Expense
from .factories import ExpenseFactory, ExpenseTypeFactory

pytestmark = pytest.mark.django_db

OWN = "1/1/1999.01_own.jpg"
BY_NGINX = "/protected-media/"

either_sender = pytest.mark.parametrize(
    "prefix", ["", BY_NGINX], ids=["by_django", "by_nginx"]
)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def _store(name):
    default_storage.save(name, ContentFile(b"own"))


def _attach(name, **kwargs):
    # past upload_to, which would rename it
    expense = ExpenseFactory(**kwargs)
    Expense.objects.filter(pk=expense.pk).update(attachment=name)


def test_an_attachment_opens_for_its_journal(client_logged):
    _store(OWN)
    _attach(OWN)

    response = client_logged.get(f"/media/{OWN}")

    assert (response["Content-Type"], b"".join(response)) == ("image/jpeg", b"own")


def _another_journals(journal):
    _store(OWN)
    _attach(
        OWN,
        expense_type=ExpenseTypeFactory(title="Foreign", journal=journal),
        account=AccountFactory(title="Foreign", journal=journal),
    )


def _no_expense_names_it(_):
    _store(OWN)
    _attach("1/1/1999.01_else.jpg")


def _gone_from_disk(_):
    _attach(OWN)


@either_sender
@pytest.mark.parametrize(
    "seed", [_another_journals, _no_expense_names_it, _gone_from_disk]
)
def test_an_attachment_not_to_be_had_is_not_found(
    client_logged, second_user, settings, seed, prefix
):
    settings.MEDIA_ACCEL_PREFIX = prefix
    seed(second_user.journal)

    assert client_logged.get(f"/media/{OWN}").status_code == 404


def test_anonymous_is_sent_to_login_for_an_attachment(client):
    _store(OWN)
    _attach(OWN)

    response = client.get(f"/media/{OWN}")

    assert (response.status_code, response["Location"]) == (
        302,
        f"{reverse('users:login')}?next=/media/{OWN}",
    )


@pytest.mark.parametrize(
    "name, location, content_type",
    [
        pytest.param(
            OWN, "/protected-media/1/1/1999.01_own.jpg", "image/jpeg", id="image"
        ),
        # a header holds no "Č": nginx unescapes the address it is handed
        pytest.param(
            "1/1/1999.01_Čekis.pdf",
            "/protected-media/1/1/1999.01_%C4%8Cekis.pdf",
            "application/pdf",
            id="lithuanian_name",
        ),
        # Django's own default, text/html, would open as a page
        pytest.param(
            "1/1/1999.01_own.zzz",
            "/protected-media/1/1/1999.01_own.zzz",
            "application/octet-stream",
            id="unknown_type",
        ),
    ],
)
def test_production_hands_the_attachment_to_nginx(
    client_logged, settings, name, location, content_type
):
    settings.MEDIA_ACCEL_PREFIX = BY_NGINX
    _store(name)
    _attach(name)

    response = client_logged.get(f"/media/{name}")

    assert (
        response.get("X-Accel-Redirect"),
        response["Content-Type"],
        response.content,
    ) == (location, content_type, b"")


# a copy the browser kept would open after a logout, with nobody asked
@either_sender
def test_the_browser_asks_again_for_an_attachment(client_logged, settings, prefix):
    settings.MEDIA_ACCEL_PREFIX = prefix
    _store(OWN)
    _attach(OWN)

    response = client_logged.get(f"/media/{OWN}")

    assert response.get("Cache-Control") == "private, no-cache"


@pytest.mark.parametrize(
    "who, url, https_only, cache",
    [
        pytest.param("client", f"/media/{OWN}", False, "private", id="sent_to_login"),
        pytest.param("client", f"/media/{OWN}", True, "private", id="sent_to_https"),
        pytest.param(
            "client_logged", "/media/no.jpg", False, "private", id="not_found"
        ),
        pytest.param(
            "client",
            "/login/",
            False,
            "max-age=0, no-cache, no-store, must-revalidate, private",
            id="a_views_own_word_stays",
        ),
    ],
)
def test_no_answer_is_for_a_cdn_to_keep(request, settings, who, url, https_only, cache):
    settings.SECURE_SSL_REDIRECT = https_only

    response = request.getfixturevalue(who).get(url)

    assert response.get("Cache-Control") == cache
