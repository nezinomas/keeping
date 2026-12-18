import re
from datetime import date
from functools import partial

import pytest
from django.test import Client
from django.urls import reverse

from ....core.tests.utils import (
    hook,
    paper_page_parts,
    pills_a_phone_hides,
    quick_add_pills,
)
from ...tabs import DETAILED_TABS, INDEX_TABS, MONTH_TABS, SUMMARY_TABS

pytestmark = pytest.mark.django_db

YEAR, MONTH = 2002, 7
# a first record no default gives, before the year shown
FIRST_RECORD = date(2000, 1, 1)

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
PAPER_TABS = (*INDEX_TABS, *MONTH_TABS, *DETAILED_TABS, *SUMMARY_TABS)


def _row_name(tab):
    # the Summary's tab names repeat the Index's
    return f"summary_{tab.name}" if tab in SUMMARY_TABS else tab.name


def _at_year_and_month(user):
    user.year, user.month = YEAR, MONTH
    user.save()


@pytest.fixture(autouse=True)
def _viewed(request):
    if "no_main_user" not in request.keywords:
        _at_year_and_month(request.getfixturevalue("main_user"))


def _parts(content):
    return (
        paper_page_parts(content),
        {
            mark: bool(re.search(hook(mark), content))
            for mark in ("subnav", "quick-add")
        },
        "<html" in content,
        '<nav id="main-nav">' in content,
        bool(re.search(r'<script\b[^>]*src="[^"]*js/modal\.js"', content)),
    )


def _drawn_parts(pins, own_subnav, whole, quick_add=True):
    return (
        {
            "bundle": whole,
            "subnav": whole or own_subnav,
            "quick-add": whole and quick_add,
            "sticky headers": whole and pins,
            "tab panel": whole,
        },
        {"subnav": whole or own_subnav, "quick-add": whole and quick_add},
        whole,
        whole,
        whole,
    )


def _titles(content):
    return re.findall(r"<title>[^<]*</title>", content)


def _titled(page, tab, whole):
    return [f"<title>{page} | {tab.title}</title>"]


def _titled_as(page, title, whole):
    return [f"<title>{page} | {title}</title>"]


# the open Tab: on the skin's element, on any element, as a fragment's mark
def _open_tab_marks(content):
    return (
        re.findall(
            rf"<div {hook('paper-skin')} x-data=\"\{{ tab: '(\w+)' \}}\">", content
        ),
        re.findall(r"x-data=\"\{ tab: '(\w+)' \}\"", content),
        re.findall(r"<div hidden x-init=\"tab = '(\w+)'\">", content),
    )


def _marked_open(tab, whole):
    marks = ([], [], [tab.name])
    if whole:
        marks = ([tab.name], [tab.name], [])
    return marks


def _first_year_offered(content):
    # the year menu's links, newest first, end at the first record's year
    year_link = reverse("core:set_year", args=[0]).removesuffix("0/")
    return re.findall(rf'<a href="{year_link}(\d+)/">', content)[-1:]


def _legacy_hooks(content):
    return re.findall(
        rf'id="month-page"|hx-target="body"|{hook("month-grid")}|/css/main\.min\.css',
        content,
    )


@pytest.fixture(name="drawn_tabs", scope="module")
def fixture_drawn_tabs(django_db_setup, draw_once):
    with draw_once(FIRST_RECORD, year=YEAR, month=MONTH) as (_, client):
        return {
            (tab.url, asked): client.get(tab.url, headers=headers).content.decode()
            for tab in PAPER_TABS
            for asked, (headers, _) in REQUESTS.items()
        }


# each tab's page by request: its parts, its title (the year, the month or Detali), the
# marks holding it open, the first year its menu offers, no legacy hook or bundle
@pytest.mark.parametrize(
    "tab, read, expected_of",
    [
        *(
            pytest.param(
                tab, _parts, partial(_drawn_parts, False, False), id=f"parts-{tab.name}"
            )
            for tab in INDEX_TABS
        ),
        *(
            pytest.param(
                tab, _parts, partial(_drawn_parts, True, True), id=f"parts-{tab.name}"
            )
            for tab in MONTH_TABS
        ),
        # Detailed has no quick add
        *(
            pytest.param(
                tab,
                _parts,
                partial(_drawn_parts, False, False, quick_add=False),
                id=f"parts-{tab.name}",
            )
            for tab in DETAILED_TABS
        ),
        *(
            pytest.param(
                tab, _titles, partial(_titled, str(YEAR), tab), id=f"title-{tab.name}"
            )
            for tab in INDEX_TABS
        ),
        *(
            pytest.param(
                tab, _titles, partial(_titled, "Liepa", tab), id=f"title-{tab.name}"
            )
            for tab in MONTH_TABS
        ),
        *(
            pytest.param(
                tab,
                _titles,
                partial(_titled_as, "Detali", title),
                id=f"title-{tab.name}",
            )
            for tab, title in zip(
                DETAILED_TABS, ("Pajamos", "Taupymas", "Išlaidos"), strict=True
            )
        ),
        # the Summary has no quick add; a Span swap draws its row again out of band
        *(
            pytest.param(
                tab,
                _parts,
                partial(_drawn_parts, False, True, quick_add=False),
                id=f"parts-{_row_name(tab)}",
            )
            for tab in SUMMARY_TABS
        ),
        *(
            pytest.param(
                tab,
                _titles,
                partial(_titled_as, "Grafikai", title),
                id=f"title-{_row_name(tab)}",
            )
            for tab, title in zip(SUMMARY_TABS, ("Pajamos ir išlaidos",), strict=True)
        ),
        *(
            pytest.param(
                tab,
                _open_tab_marks,
                partial(_marked_open, tab),
                id=f"open-{_row_name(tab)}",
            )
            for tab in PAPER_TABS
        ),
        # the page's year menu reaches back to its user's first record
        pytest.param(
            INDEX_TABS[0],
            _first_year_offered,
            lambda whole: [str(FIRST_RECORD.year)] if whole else [],
            id=f"first-year-{INDEX_TABS[0].name}",
        ),
        *(
            pytest.param(
                tab,
                _legacy_hooks,
                lambda whole: [],
                id=f"no-legacy-hook-{_row_name(tab)}",
            )
            for tab in PAPER_TABS
        ),
    ],
)
@pytest.mark.parametrize("asked", REQUESTS)
@pytest.mark.no_main_user
def test_a_paper_tab_draws_for_each_request(drawn_tabs, tab, read, expected_of, asked):
    _, whole = REQUESTS[asked]

    assert read(drawn_tabs[tab.url, asked]) == expected_of(whole)


@pytest.mark.parametrize(
    "send, url",
    [
        *(pytest.param(Client.get, tab.url, id=_row_name(tab)) for tab in PAPER_TABS),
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
        *(
            pytest.param(url, url, id=name)
            for name, url in (
                ("overview", "/"),
                ("funds", "/bookkeeping/funds/"),
                ("balance", "/bookkeeping/balance/"),
                ("charts", "/bookkeeping/charts/"),
            )
        ),
        pytest.param("/month/", f"/month/days/{MONTH}/", id="days"),
        pytest.param("/month/plan/", f"/month/plan/{MONTH}/", id="plan"),
        pytest.param("/month/plan/3/", "/month/plan/3/", id="plan_a_month"),
        *(
            pytest.param(url, url, id=f"detailed_{name}")
            for name, url in (
                ("incomes", "/detailed/incomes/"),
                ("savings", "/detailed/savings/"),
                ("expenses", "/detailed/expenses/"),
            )
        ),
        # the root is the Tab at 5 years; each Tab reloads at its open Span
        pytest.param("/summary/", "/summary/balance/5/", id="summary"),
        pytest.param(
            "/summary/balance/all/", "/summary/balance/all/", id="summary_all_years"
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
