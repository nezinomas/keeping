"""No `django_db` on the module: a query of a page drawn without it raises."""

import re

import pytest
from django.template.loader import render_to_string
from django.test import Client
from django.urls import reverse
from django.utils import translation

from .utils import refused_form


def test_the_server_error_page_stands_alone():
    content = render_to_string("500.html")

    assert (
        re.findall(r'<main id="(error-page)"', content),
        re.findall(r'<nav id="(main-nav)"', content),
        content.count("<script"),
    ) == (["error-page"], [], 0)


def test_an_error_page_speaks_the_active_language():
    with translation.override("en"):
        content = render_to_string("404.html")

    assert (
        re.findall(r'<html lang="([^"]*)">', content),
        re.findall(r"<title>([^<]*)</title>", content),
    ) == (["en"], ["Not found"])


@pytest.mark.parametrize(
    "with_token, expect",
    [
        pytest.param(False, (403, True), id="without_token"),
        pytest.param(True, (200, False), id="with_token"),
    ],
)
@pytest.mark.django_db
def test_a_failed_csrf_check_shows_its_page(with_token, expect):
    client = Client(enforce_csrf_checks=True)
    login = reverse("users:login")
    client.get(login)
    form = {"username": "nobody", "password": "123"}
    if with_token:
        form["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value

    response = client.post(login, form)

    shown = "Jaučiu sutrikimą formoje" in response.content.decode()
    assert (response.status_code, shown) == expect


@pytest.mark.django_db
def test_the_csrf_page_tells_nothing_of_the_request():
    response = refused_form()

    # drawn with no request at all, it is the same page
    assert (response.status_code, response.content.decode()) == (
        403,
        render_to_string("403_csrf.html"),
    )
