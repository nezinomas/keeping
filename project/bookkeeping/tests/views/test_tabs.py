import re

import pytest
from django.urls import reverse

from ....core.tests.utils import paper_page_parts, tab_fragment
from ...tabs import INDEX_TABS, MONTH_TABS

pytestmark = pytest.mark.django_db

# the page each tab heads: the viewed year on the Index, the shown month on Month
TABS = [
    *(pytest.param(tab, "1999", id=tab.name) for tab in INDEX_TABS),
    *(pytest.param(tab, "Gruodis", id=tab.name) for tab in MONTH_TABS),
]
TAG = re.compile(r"<\w+\b[^>]*>")


@pytest.mark.parametrize("tab, page", TABS)
@pytest.mark.parametrize(
    "headers, whole",
    [
        ({}, True),
        ({"HX-Request": "true"}, False),
        ({"HX-Request": "true", "HX-History-Restore-Request": "true"}, True),
    ],
    ids=["page", "fragment", "history-restore"],
)
def test_a_tab_is_the_whole_paper_page_but_for_an_htmx_swap(
    client_logged, tab, page, headers, whole
):
    content = client_logged.get(tab.url, headers=headers).content.decode()

    assert f"<title>{page} | {tab.title}</title>" in content
    assert paper_page_parts(content) == {
        "bundle": whole,
        "subnav": whole,
        "quick-add": whole,
        "sticky headers": False,
        "tab panel": whole,
    }
    assert ('<nav id="main-nav">' in content) is whole
    assert bool(re.search(r'<script\b[^>]*src="[^"]*js/modal\.js"', content)) is whole
    assert re.findall(r'id="month-page"|hx-target="body"|month-grid', content) == []


@pytest.mark.parametrize("tab", [*INDEX_TABS, *MONTH_TABS], ids=lambda tab: tab.name)
def test_a_tab_sends_the_anonymous_to_the_login(client, tab):
    response = client.get(tab.url)

    assert response.url == f"{reverse('users:login')}?next={tab.url}"


@pytest.mark.parametrize(
    "tab, url",
    [
        *(pytest.param(tab, tab.url, id=tab.name) for tab in INDEX_TABS),
        pytest.param(MONTH_TABS["days"], "/month/days/12/", id="days"),
        pytest.param(MONTH_TABS["plan"], "/month/plan/", id="plan"),
    ],
)
def test_a_tab_reloads_what_it_shows_on_reload_alone(client_logged, tab, url):
    content = tab_fragment(client_logged, tab.url)

    tags = (
        dict(re.findall(r"""([\w-]+)=["']([^"']*)["']""", tag))
        for tag in TAG.findall(content)
    )
    listeners = [
        (tag.get("hx-get", ""), tag["hx-trigger"])
        for tag in tags
        if "from:body" in tag.get("hx-trigger", "")
    ]

    assert listeners == [(url, "reload from:body")]
