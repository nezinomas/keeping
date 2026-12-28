import re
from dataclasses import dataclass

import pytest
from django.test import override_settings
from django.views.generic import TemplateView
from django_htmx.middleware import HtmxDetails

from ...mixins.tabs import TabViewMixin, sorted_tab_urls

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "OPTIONS": {
            "loaders": [
                (
                    "django.template.loaders.locmem.Loader",
                    {
                        "tab.html": "tab={{ tab }} {{ tab_url }}",
                        "fragment.html": "fragment {{ content }}",
                        "page.html": (
                            "page {{ page_title }}"
                            "{% for tab, url, open in tabs %} {{ tab.name }}={{ url }}"
                            "{% endfor %} {{ content }}"
                        ),
                    },
                ),
                "django.template.loaders.app_directories.Loader",
            ]
        },
    }
]


@dataclass(frozen=True)
class Tab:
    name: str
    title: str
    template_name: str = "tab.html"
    reload_trigger: str = "reload"

    @property
    def url(self) -> str:
        return f"/{self.name}/"


INDEX = Tab("index", "Overview")
DATA = Tab("data", "Data")


class Shop(TabViewMixin, TemplateView):
    tabs = (INDEX, DATA)
    default_tab = INDEX
    app_title = "Shop"
    page_template = "page.html"


class View(Shop):
    fragment_template = "fragment.html"


class DataView(View):
    tab = DATA


def _answer(rf, view=View, **headers):
    request = rf.get("/tab/", headers=headers)
    request.htmx = HtmxDetails(request)
    return view.as_view()(request)


def _get(rf, view=View, **headers):
    return _answer(rf, view, **headers).content.decode().strip()


@pytest.fixture(autouse=True)
def _templates():
    with override_settings(TEMPLATES=TEMPLATES):
        yield


def test_a_plain_request_gets_the_page_around_the_tab(rf):
    content = _get(rf)

    assert content == "page Shop | Overview index=/index/ data=/data/ tab=index /index/"


def test_an_htmx_request_gets_the_fragment(rf):
    assert _get(rf, HX_Request="true") == "fragment tab=index /index/"


def test_an_htmx_history_restore_gets_the_whole_page(rf):
    content = _get(rf, HX_Request="true", HX_History_Restore_Request="true")

    assert content == "page Shop | Overview index=/index/ data=/data/ tab=index /index/"


@pytest.mark.parametrize(
    "headers", [{}, {"HX_Request": "true"}], ids=["page", "fragment"]
)
def test_a_tabs_answer_varies_on_the_htmx_header(rf, headers):
    assert _answer(rf, **headers).get("Vary") == "HX-Request"


@pytest.mark.parametrize(
    "view, expected",
    [(View, "tab=index /index/"), (DataView, "tab=data /data/")],
    ids=["default", "set"],
)
def test_a_view_without_a_tab_gets_the_default_one(rf, view, expected):
    assert _get(rf, view, HX_Request="true").endswith(expected)


# an order typed by hand is a value of the query, never a part of it
def test_a_sorted_tabs_reload_quotes_the_order():
    assert sorted_tab_urls(DATA, "a b&c") == {
        "sort_url": "/data/",
        "tab_url": "/data/?order=a+b%26c",
    }


class OwnTrigger(Shop):
    tab = Tab("data", "Data", reload_trigger="reloadData")


# what the core fragment draws of its Tab, each part read on its own
FRAGMENT_PARTS = {
    "title": lambda content: re.findall(r"<title>([^<]*)</title>", content),
    "reload": lambda content: re.findall(r"<div [^>]*from:body[^>]*></div>", content),
    "body": lambda content: content.rsplit("\n", 1)[-1],
}


@pytest.mark.parametrize(
    "view, part, expected",
    [
        pytest.param(Shop, "title", ["Shop | Overview"], id="core_trigger-title"),
        pytest.param(
            Shop,
            "reload",
            [
                '<div hx-get="/index/" hx-target="#tab_content" '
                'hx-trigger="reload from:body" hx-sync="#tab_content:replace" '
                'id="tab-reload" data-tab="index"></div>'
            ],
            id="core_trigger-reload",
        ),
        pytest.param(Shop, "body", "tab=index /index/", id="core_trigger-body"),
        pytest.param(OwnTrigger, "title", ["Shop | Data"], id="own_trigger-title"),
        pytest.param(
            OwnTrigger,
            "reload",
            [
                '<div hx-get="/data/" hx-target="#tab_content" '
                'hx-trigger="reloadData from:body" hx-sync="#tab_content:replace" '
                'id="tab-reload" data-tab="data"></div>'
            ],
            id="own_trigger-reload",
        ),
        pytest.param(OwnTrigger, "body", "tab=data /data/", id="own_trigger-body"),
    ],
)
def test_the_core_fragment_draws_each_part_of_its_tab(rf, view, part, expected):
    content = _get(rf, view, HX_Request="true")

    assert FRAGMENT_PARTS[part](content) == expected
