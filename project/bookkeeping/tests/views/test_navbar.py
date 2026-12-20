import re

import pytest
from django.template.loader import render_to_string
from django.urls import reverse

from ....core.tests.utils import (
    MONTH_NAMES,
    element,
    render_cotton,
    tab_fragment,
)
from ....counts.tests.factories import CountTypeFactory

pytestmark = pytest.mark.django_db

# an item's menu after its link: the dropdown, its button, then its links
DROPDOWN_MENU = (
    element("div", "dropdown")
    + r"[^>]*>\s*"
    + element("button", "dropdown__btn")
    + r"[^>]*></button>\s*"
    + element("div", "dropdown__menu")
    + r"[^>]*>(.*?)</div>"
)


def _active_links(client, path: str) -> list[str]:
    content = client.get(path).content.decode()

    return re.findall(element("div", "active") + r'[^>]*>\s*<a href="([^"]+)"', content)


def _nav(client, path: str) -> str:
    content = client.get(path).content.decode()

    return re.search(r'<nav id="main-nav">.*?</nav>', content, re.S).group()


@pytest.mark.parametrize(
    "path, url_name",
    [
        ("/", "bookkeeping:tab_overview"),
        ("/month/", "bookkeeping:tab_days"),
        ("/month/days/3/", "bookkeeping:tab_days"),
        ("/month/plan/", "bookkeeping:tab_days"),
        ("/detailed/", "bookkeeping:detailed"),
        ("/expenses/", "expenses:index"),
        ("/incomes/", "incomes:index"),
        ("/transactions/", "transactions:index"),
        ("/savings/", "savings:index"),
        ("/debts/", "debts:index"),
        ("/books/", "books:index"),
        ("/drinks/", "drinks:index"),
        # {counter} is the test's Counter's pk
        ("/counts/{counter}/", "counts:redirect"),
        ("/plans/", "plans:index"),
        ("/summary/", "bookkeeping:summary"),
        ("/summary/balance/10/", "bookkeeping:summary"),
        ("/summary/balance/all/", "bookkeeping:summary"),
        ("/summary/saved/5/", "bookkeeping:summary"),
        ("/summary/saved/10/", "bookkeeping:summary"),
        ("/summary/saved/all/", "bookkeeping:summary"),
        ("/summary/funds/5/", "bookkeeping:summary"),
        ("/summary/funds/10/", "bookkeeping:summary"),
        ("/summary/funds/all/", "bookkeeping:summary"),
    ],
)
def test_the_navbar_marks_each_section_on_its_page(client_logged, path, url_name):
    counter = CountTypeFactory()

    assert _active_links(client_logged, path.format(counter=counter.pk)) == [
        reverse(url_name)
    ]


def test_the_navbar_marks_the_user_menu_on_settings(client_logged, main_user):
    main_user.is_superuser = True
    main_user.username = "jonas"
    main_user.save()

    content = client_logged.get(reverse("users:settings_index")).content.decode()

    assert re.findall(
        element("div", "active") + r"[^>]*>\s*<span>\s*([^<]+?)\s*</span>", content
    ) == ["jonas"]


def test_the_navbar_menus_carry_no_flag(client_logged):
    nav = _nav(client_logged, "/")

    menus = re.findall(element("div", "dropdown") + r'[^>]*\sclass="([^"]*)"', nav)

    assert set(menus) == {"dropdown"}


@pytest.mark.parametrize(
    "item_url, tabs",
    [
        (
            "/transactions/",
            [
                (reverse("transactions:tab_transactions"), "Pervedimai"),
                (reverse("transactions:tab_sales"), "Fondų pardavimai"),
                (reverse("transactions:tab_switches"), "Fondų keitimai"),
                (reverse("transactions:tab_accounts"), "Sąskaitos"),
            ],
        ),
        (
            "/savings/",
            [
                (reverse("savings:tab_savings"), "Taupymas"),
                (reverse("savings:tab_funds"), "Fondai"),
                (reverse("savings:tab_pensions"), "II pakopa"),
                (reverse("savings:tab_pension_funds"), "II pakopos fondai"),
            ],
        ),
        (
            "/debts/",
            [
                (reverse("debts:tab_lend"), "Paskolinta"),
                (reverse("debts:tab_lend_returns"), "Grąžino"),
                (reverse("debts:tab_borrow"), "Pasiskolinta"),
                (reverse("debts:tab_borrow_returns"), "Grąžinau"),
            ],
        ),
        # the Summary's Tabs at 5 years, then each legacy page not yet moved
        (
            "/summary/",
            [
                ("/summary/balance/5/", "Pajamos ir išlaidos"),
                ("/summary/saved/5/", "Pajamos ir taupymas"),
                ("/summary/funds/5/", "Taupymas"),
                ("/summary/expenses/", "Išlaidos"),
            ],
        ),
    ],
)
def test_the_tab_menus_name_their_tabs_in_order(client_logged, item_url, tabs):
    nav = _nav(client_logged, "/")
    menus = re.findall(
        rf'<a href="{item_url}">[^<]*</a>\s*' + DROPDOWN_MENU,
        nav,
        re.S,
    )

    assert [re.findall(r'<a href="([^"]+)">([^<]+)</a>', menu) for menu in menus] == [
        tabs
    ]


@pytest.mark.parametrize(
    "path, item_url, month, expect",
    [
        pytest.param("/month/", "/", 3, "2004", id="the_selected_year"),
        pytest.param("/month/", "/month/", 3, "Kovas", id="month_on_the_month_page"),
        pytest.param("/expenses/", "/month/", 3, "Kovas", id="month_off_it"),
        pytest.param("/expenses/", "/month/", 12, "Gruodis", id="another_month"),
        # Q23.10 renamed counts' forms, not the app the navbar names
        pytest.param("/", reverse("counts:redirect"), 3, "Kiek", id="the_counts_app"),
    ],
)
def test_the_navbar_names_each_item_by_what_it_holds(
    client_logged, main_user, path, item_url, month, expect
):
    main_user.year, main_user.month = 2004, month
    main_user.save()

    nav = _nav(client_logged, path)

    assert re.findall(rf'<a href="{item_url}">\s*([^<]+?)\s*</a>', nav) == [expect]


def _month_menu(nav: str) -> str:
    return re.search(
        r'<div id="nav-month"[^>]*>\s*<a [^>]*>[^<]*</a>\s*' + DROPDOWN_MENU,
        nav,
        re.S,
    ).group(1)


def _month_list(tab: str) -> list[tuple[str, str]]:
    return [
        (f"/month/{tab}/{month}/", name)
        for month, name in enumerate(MONTH_NAMES, start=1)
    ]


def _menu_links(content: str) -> list[tuple[str, str]]:
    return re.findall(r'<a href="([^"]+)">([^<]+)</a>', _month_menu(content))


# on the Month page the list opens the open Tab, a fragment's item swapped in with it
@pytest.mark.parametrize(
    "path, fetch, read, expect",
    [
        pytest.param(
            "/expenses/",
            _nav,
            lambda nav: re.findall(r'<div\b[^>]*\bid="([^"]*)"', nav),
            ["nav-month"],
            id="only_the_month_item_carries_an_id",
        ),
        pytest.param(
            "/expenses/",
            _nav,
            _menu_links,
            _month_list("days"),
            id="the_month_list_opens_dienos",
        ),
        pytest.param(
            "/month/days/3/",
            _nav,
            _menu_links,
            _month_list("days"),
            id="the_month_list_on_dienos_opens_dienos",
        ),
        pytest.param(
            "/month/plan/3/",
            _nav,
            _menu_links,
            _month_list("plan"),
            id="the_month_list_on_planas_opens_planas",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            _menu_links,
            _month_list("plan"),
            id="the_month_list_of_a_planas_fragment_opens_planas",
        ),
        pytest.param(
            "/month/days/3/",
            tab_fragment,
            _menu_links,
            _month_list("days"),
            id="the_month_list_of_a_dienos_fragment_opens_dienos",
        ),
    ],
)
def test_the_navbar_month_item_on_each_page(client_logged, path, fetch, read, expect):
    assert read(fetch(client_logged, path)) == expect


def test_the_navbar_month_list_opens_the_url_its_page_hands_over():
    nav = render_to_string(
        "nav_month.html",
        {
            "month_names": ["Sausis", "Vasaris"],
            "month_url_name": "bookkeeping:month_plan",
            "nav_active": frozenset(),
        },
    )

    assert re.findall(r'<a href="([^"]+)">([^<]+)</a>', _month_menu(nav)) == [
        ("/month/plan/1/", "Sausis"),
        ("/month/plan/2/", "Vasaris"),
    ]


# the Month fragment's `oob` (or a page's `id`) lights no item that passes none
def test_a_navbar_item_takes_none_of_the_pages_own_values():
    content = render_cotton(
        '<c-nav-item section="month">Kovas</c-nav-item>',
        oob=True,
        id="page-id",
        nav_active=frozenset(),
    )

    assert re.search(r"<div([^>]*)>\s*<(\w+)>", content).groups() == ("", "span")


def test_the_navbar_menus_without_a_page_stay_unlinked_where_a_page_has_a_url(
    client_logged, main_user
):
    main_user.username = "ona"
    main_user.save()

    # Books' Knygų sąrašas passes its own `url` to the page's context
    nav = _nav(client_logged, reverse("books:tab_data", args=["all"]))

    assert re.findall(r"<div>\s*<span>\s*([^<]+?)\s*</span>", nav) == ["Pridėti", "ona"]


def test_the_navbar_acts_are_buttons_that_open_their_form(client_logged):
    nav = _nav(client_logged, "/")
    forms = [
        ("/counts/type/new/", "Pridėti skaitiklį"),
        ("/incomes/new/", "Pajamas"),
        ("/expenses/new/", "Išlaidas"),
        ("/transactions/new/", "Pervedimą"),
        ("/savings/new/", "Taupymą"),
        ("/debts/lend/new/", "Paskolinti"),
        ("/debts/borrow/new/", "Pasiskolinti"),
        ("/accounts/new/", "Sąskaitą"),
        ("/incomes/type/new/", "Pajamų rūšį"),
        ("/expenses/type/new/", "Išlaidų rūšį"),
        ("/expenses/name/new/", "Išlaidų pavadinimą"),
        ("/savings/type/new/", "Fondą"),
    ]

    assert re.findall(r'hx-get="([^"]+)"', nav) == [url for url, _ in forms]
    assert (
        re.findall(
            r'<button type="button" hx-get="([^"]+)" hx-target="#mainModal">'
            r"([^<]+)</button>",
            nav,
        )
        == forms
    )
