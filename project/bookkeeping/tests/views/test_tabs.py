import re

import pytest
from django.test import Client
from django.urls import reverse

from ....core.tests.utils import (
    hook,
    paper_page_parts,
    pills_a_phone_hides,
    quick_add_pills,
)
from ...tabs import DETAILED_TABS, INDEX_TABS, MONTH_TABS

pytestmark = pytest.mark.django_db

YEAR, MONTH = 2002, 7

TAG = re.compile(r"<\w+\b[^>]*>")
# a whole page answers a plain request and a history restore; an htmx swap a fragment
REQUESTS = {
    "page": ({}, True),
    "fragment": ({"HX-Request": "true"}, False),
    "history-restore": (
        {"HX-Request": "true", "HX-History-Restore-Request": "true"},
        True,
    ),
}
EACH_REQUEST = pytest.mark.parametrize(
    "headers", [headers for headers, _ in REQUESTS.values()], ids=REQUESTS.keys()
)
PAPER_TABS = (*INDEX_TABS, *MONTH_TABS)


@pytest.fixture(autouse=True)
def _viewed(main_user):
    main_user.year, main_user.month = YEAR, MONTH
    main_user.save()


# the page each tab heads: the viewed year on the Index, the shown month on Month
@pytest.mark.parametrize(
    "tab, page",
    [
        *(pytest.param(tab, str(YEAR), id=tab.name) for tab in INDEX_TABS),
        *(pytest.param(tab, "Liepa", id=tab.name) for tab in MONTH_TABS),
    ],
)
@EACH_REQUEST
def test_a_tab_titles_its_page(client_logged, tab, page, headers):
    content = client_logged.get(tab.url, headers=headers).content.decode()

    assert f"<title>{page} | {tab.title}</title>" in content


# Month's day table pins its head; its fragment draws the Month steps' row again
@pytest.mark.parametrize(
    "tab, pins, own_subnav",
    [
        *(pytest.param(tab, False, False, id=tab.name) for tab in INDEX_TABS),
        *(pytest.param(tab, True, True, id=tab.name) for tab in MONTH_TABS),
    ],
)
@pytest.mark.parametrize("headers, whole", REQUESTS.values(), ids=REQUESTS.keys())
def test_a_tab_is_the_whole_paper_page_but_for_an_htmx_swap(
    client_logged, tab, pins, own_subnav, headers, whole
):
    content = client_logged.get(tab.url, headers=headers).content.decode()

    assert (
        paper_page_parts(content),
        '<nav id="main-nav">' in content,
        bool(re.search(r'<script\b[^>]*src="[^"]*js/modal\.js"', content)),
    ) == (
        {
            "bundle": whole,
            "subnav": whole or own_subnav,
            "quick-add": whole,
            "sticky headers": whole and pins,
            "tab panel": whole,
        },
        whole,
        whole,
    )


@pytest.mark.parametrize("tab", [pytest.param(tab, id=tab.name) for tab in PAPER_TABS])
@EACH_REQUEST
def test_a_tab_draws_no_legacy_page_hook(client_logged, tab, headers):
    content = client_logged.get(tab.url, headers=headers).content.decode()

    assert (
        re.findall(rf'id="month-page"|hx-target="body"|{hook("month-grid")}', content)
        == []
    )


@pytest.mark.parametrize(
    "send, url",
    [
        *(
            pytest.param(Client.get, tab.url, id=tab.name)
            for tab in (*INDEX_TABS, *MONTH_TABS, *DETAILED_TABS)
        ),
        pytest.param(Client.get, reverse("bookkeeping:detailed"), id="detailed"),
        pytest.param(
            Client.get,
            reverse("bookkeeping:summary_savings_and_incomes"),
            id="summary_savings_and_incomes",
        ),
        pytest.param(
            Client.post,
            reverse("bookkeeping:regenerate_balances"),
            id="regenerate_balances",
        ),
    ],
)
def test_a_bookkeeping_url_sends_the_anonymous_to_the_login(client, send, url):
    response = send(client, url)

    assert (response.status_code, response.headers.get("Location")) == (
        302,
        f"{reverse('users:login')}?next={url}",
    )


@pytest.mark.parametrize(
    "path, url",
    [
        *(pytest.param(tab.url, tab.url, id=tab.name) for tab in INDEX_TABS),
        pytest.param(MONTH_TABS["days"].url, f"/month/days/{MONTH}/", id="days"),
        pytest.param(MONTH_TABS["plan"].url, f"/month/plan/{MONTH}/", id="plan"),
        pytest.param("/month/plan/3/", "/month/plan/3/", id="plan_a_month"),
        *(
            pytest.param(tab.url, tab.url, id=f"detailed_{tab.name}")
            for tab in DETAILED_TABS
        ),
    ],
)
def test_a_tab_reloads_what_it_shows_on_reload_alone(client_logged, path, url):
    # the whole page: no listener outside the tab reloads on a save either
    content = client_logged.get(path).content.decode()

    tags = (
        dict(re.findall(r"""([\w-]+)=["']([^"']*)["']""", tag))
        for tag in TAG.findall(content)
    )
    listeners = [
        (tag.get("hx-get", ""), tag.get("hx-target", ""), tag["hx-trigger"])
        for tag in tags
        if "from:body" in tag.get("hx-trigger", "")
    ]

    assert listeners == [(url, "#tab_content", "reload from:body")]


def pill(name, label, tab="", args=()):
    return ("button", tab, f'hx-get="{reverse(name, args=args)}"', label)


def link(name, label):
    return ("a", "", f'href="{reverse(name)}"', label)


@pytest.mark.parametrize(
    "url, pills, hidden",
    [
        pytest.param(
            INDEX_TABS["overview"].url,
            [
                pill(
                    "bookkeeping:accounts_worth_new",
                    "Sąskaitų faktas",
                    "overview",
                ),
                pill("bookkeeping:savings_worth_new", "Fondų faktas", "funds"),
                pill("bookkeeping:pensions_worth_new", "Pensijų faktas", "funds"),
            ],
            [],
            id="index",
        ),
        pytest.param(
            MONTH_TABS["days"].url,
            [
                pill("expenses:new", "Išlaidos"),
                link("expenses:import", "Importuoti čekį"),
                pill("incomes:new", "Pajamos"),
                pill("savings:new", "Taupymas"),
                pill("transactions:new", "Pervedimai"),
                pill("drinks:new", "Gertynės", args=["index"]),
            ],
            [
                ("button", "Pajamos"),
                ("button", "Taupymas"),
                ("button", "Pervedimai"),
                ("button", "Gertynės"),
            ],
            id="month",
        ),
    ],
)
def test_a_page_offers_its_quick_add_pills_in_order_with_their_marks(
    client_logged, url, pills, hidden
):
    content = client_logged.get(url).content.decode()

    assert (quick_add_pills(content), pills_a_phone_hides(content)) == (
        pills,
        hidden,
    )
