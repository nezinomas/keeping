import pytest
from django.http import HttpResponse
from django.test import override_settings
from django.urls import include, path
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib import utils


@pytest.mark.parametrize(
    "fallback, expect",
    [
        pytest.param({}, "/", id="the_root"),
        pytest.param({"fallback": "/dashboard"}, "/dashboard", id="the_given_one"),
    ],
)
def test_get_safe_redirect_without_url_returns_the_fallback(rf, fallback, expect):
    assert utils.get_safe_redirect(rf.get("/"), None, **fallback) == expect


def _view(request):
    return HttpResponse()


urlpatterns = [
    path("", _view),
    path("settings/year", _view),
    path(
        "v0/app/",
        include(
            (
                [
                    path("update/<int:pk>/", _view, name="update"),
                    path("delete/<int:pk>/", _view, name="delete"),
                ],
                "app",
            )
        ),
    ),
]


@override_settings(ALLOWED_HOSTS=["mysite.com"], ROOT_URLCONF=__name__)
@pytest.mark.parametrize(
    "url, expect",
    [
        pytest.param("https://evil.com/settings/year", "/", id="unsafe_host"),
        pytest.param("https://mysite.com/fake-page", "/", id="a_path_no_url_has"),
        pytest.param("https://mysite.com/settings/year", "/settings/year", id="safe"),
    ],
)
def test_get_safe_redirect(rf, url, expect):
    request = rf.get("/", HTTP_HOST="mysite.com")

    assert utils.get_safe_redirect(request, url) == expect


@override_settings(ROOT_URLCONF=__name__)
@pytest.mark.parametrize(
    "rows, pk_key, expected",
    [
        pytest.param(
            [{"id": 1, "title": "Coffee"}, {"id": 99, "title": "Laptop"}],
            "id",
            [
                ("/v0/app/update/1/", "/v0/app/delete/1/"),
                ("/v0/app/update/99/", "/v0/app/delete/99/"),
            ],
            id="id",
        ),
        pytest.param(
            [{"custom_pk": 42}],
            "custom_pk",
            [("/v0/app/update/42/", "/v0/app/delete/42/")],
            id="custom_pk",
        ),
    ],
)
def test_add_fast_urls_fills_only_the_pk_of_each_url(rows, pk_key, expected):
    # the urls are reversed with a pk of 0: the 0 of "v0" stays
    actual = utils.add_fast_urls(
        rows, update="app:update", delete="app:delete", pk_key=pk_key
    )

    assert [(row["url_update"], row["url_delete"]) for row in actual] == expected


@override_settings(ROOT_URLCONF=__name__)
def test_add_fast_urls_raises_on_a_row_without_the_pk():
    with pytest.raises(KeyError, match="id"):
        utils.add_fast_urls(
            [{"title": "no id"}], update="app:update", delete="app:delete"
        )


def test_http_htmx_response_trigger_detail_is_an_object():
    """htmx 4 throws on a null event detail - the header must carry {}."""
    response = utils.http_htmx_response("reload")

    assert response.headers["HX-Trigger"] == '{"reload": {}}'


def test_http_htmx_response_without_trigger():
    response = utils.http_htmx_response()

    assert (response.status_code, response.content) == (204, b"")
    assert "HX-Trigger" not in response.headers


@st.composite
def values_and_ints(draw):
    """An int or its text, read as itself; anything else, read as 0."""
    if draw(st.booleans()):
        number = draw(st.integers())
        return draw(st.sampled_from([number, str(number)])), number

    not_an_int = st.none() | st.text(alphabet="12-x.,").filter(
        lambda text: not text.lstrip("-").isdigit()
    )
    return draw(not_an_int), 0


@given(values_and_ints())
@example(("7", 7))
@example((7, 7))
@example(("-3", -3))
@example((None, 0))
@example(("", 0))
@example(("abc", 0))
@example(("1.5", 0))
def test_int_or_zero(case):
    value, number = case

    assert utils.int_or_zero(value) == number
