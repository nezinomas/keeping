import pytest
from django.urls import reverse

from .factories import UserFactory
from .views.utils import ANN_LOGIN, as_ann

pytestmark = pytest.mark.django_db


HTMX = {"HX-Request": "true"}
# (status, Location, HX-Redirect, whether Vary names HX-Request)
WHOLE_BROWSER_TO_LOGIN = (200, None, "/login/", True)


@pytest.mark.parametrize(
    "act, expected",
    [
        pytest.param(
            lambda client: client.get("/invite/", headers=HTMX),
            WHOLE_BROWSER_TO_LOGIN,
            id="htmx_get",
        ),
        pytest.param(
            lambda client: client.post("/invite/", headers=HTMX),
            WHOLE_BROWSER_TO_LOGIN,
            id="htmx_post",
        ),
        pytest.param(
            lambda client: client.get("/invite/"),
            (302, "/login/?next=/invite/", None, True),
            id="plain",
        ),
        pytest.param(
            lambda client: client.get("/login/", headers=HTMX),
            (200, None, None, False),
            id="login_page",
        ),
    ],
)
def test_an_ended_session_goes_to_the_login(client, act, expected):
    response = act(client)

    actual = (
        response.status_code,
        response.get("Location"),
        response.get("HX-Redirect"),
        "HX-Request" in response["Vary"].split(", "),
    )
    assert actual == expected


def _sent_to_the_login_from(page):
    """The login's address an htmx request sent on `page` is answered with."""

    def ask(client):
        response = client.get(reverse("users:invite"), headers={**HTMX, **page})
        return response.get("HX-Redirect", response.get("Location"))

    return ask


@pytest.mark.parametrize(
    "login_url, landing",
    [
        pytest.param(
            _sent_to_the_login_from(
                {"HX-Current-URL": "http://testserver/books/?sort=title&page=2"}
            ),
            "/books/?sort=title&page=2",
            id="own_page",
        ),
        pytest.param(_sent_to_the_login_from({}), "/", id="no_page_named"),
        pytest.param(
            _sent_to_the_login_from({"HX-Current-URL": "https://evil.test/books/"}),
            "/",
            id="foreign_page",
        ),
        pytest.param(
            lambda client: "/login/?next=https://evil.test/books/",
            "/",
            id="foreign_next",
        ),
    ],
)
def test_the_login_returns_to_the_page_left(client, login_url, landing):
    as_ann(UserFactory())

    response = client.post(login_url(client), ANN_LOGIN)

    assert (response.status_code, response.get("Location")) == (302, landing)
