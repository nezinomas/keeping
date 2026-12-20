import re

import pytest
from django.urls import reverse

from ....core.tests.utils import (
    MONTH_NAMES,
    element,
    render_cotton,
    tab_fragment,
)
from ....counts.tests.factories import CountTypeFactory

pytestmark = pytest.mark.django_db

# the menus the navbar draws: the year, the month, Expenses, Transactions, Savings,
# Debts, Books, Counter, Charts, Add and the user
DROPDOWNS = 11

# an item's menu after its link: the dropdown, its button, then its links
DROPDOWN_MENU = (
    element("div", "dropdown")
    + r"[^>]*>\s*"
    + element("button", "dropdown__btn")
    + r"[^>]*></button>\s*"
    + element("div", "dropdown__menu")
    + r"[^>]*>(.*?)</div>"
)


def _active_items(client, path: str) -> list[str]:
    """Each active item: its link's url, or the name a menu with no link shows."""
    content = client.get(path).content.decode()

    return [
        url or name
        for url, name in re.findall(
            element("div", "active")
            + r'[^>]*>\s*(?:<a href="([^"]+)"|<span>\s*([^<]+?)\s*</span>)',
            content,
        )
    ]


def _nav(client, path: str) -> str:
    content = client.get(path).content.decode()

    return re.search(r'<nav id="main-nav">.*?</nav>', content, re.S).group()


def _section(path, url_name):
    return pytest.param(path, {}, reverse(url_name), id=path)


@pytest.mark.parametrize(
    "path, user, expected",
    [
        _section("/", "bookkeeping:tab_overview"),
        _section("/month/", "bookkeeping:tab_days"),
        _section("/month/days/3/", "bookkeeping:tab_days"),
        _section("/month/plan/", "bookkeeping:tab_days"),
        _section("/detailed/", "bookkeeping:detailed"),
        _section("/expenses/", "expenses:index"),
        _section("/incomes/", "incomes:index"),
        _section("/transactions/", "transactions:index"),
        _section("/savings/", "savings:index"),
        _section("/debts/", "debts:index"),
        _section("/books/", "books:index"),
        _section("/drinks/", "drinks:index"),
        # {counter} is the test's Counter's pk
        _section("/counts/{counter}/", "counts:redirect"),
        _section("/plans/", "plans:index"),
        *(
            _section(path, "bookkeeping:summary")
            for path in (
                "/summary/",
                "/summary/balance/10/",
                "/summary/balance/all/",
                "/summary/saved/5/",
                "/summary/saved/10/",
                "/summary/saved/all/",
                "/summary/funds/5/",
                "/summary/funds/10/",
                "/summary/funds/all/",
                "/summary/expenses/5/",
                "/summary/expenses/10/",
                "/summary/expenses/all/",
            )
        ),
        # Settings lights the user menu, which has no link: its name
        pytest.param(
            reverse("users:settings_index"),
            {"is_superuser": True, "username": "jonas"},
            "jonas",
            id="settings",
        ),
    ],
)
def test_the_navbar_marks_each_section_on_its_page(
    client_logged, main_user, path, user, expected
):
    counter = CountTypeFactory()
    vars(main_user).update(user)
    main_user.save()

    assert _active_items(client_logged, path.format(counter=counter.pk)) == [expected]


# a navbar item carries only its hooks: each menu the bare `dropdown`, and the Month
# item alone an id
@pytest.mark.parametrize(
    "path, read, expect",
    [
        pytest.param(
            "/",
            lambda nav: [
                classes.split()
                for classes in re.findall(
                    element("div", "dropdown") + r'[^>]*\sclass="([^"]*)"', nav
                )
            ],
            [["dropdown"]] * DROPDOWNS,
            id="menus_carry_no_flag",
        ),
        pytest.param(
            "/expenses/",
            lambda nav: re.findall(r'<div\b[^>]*\bid="([^"]*)"', nav),
            ["nav-month"],
            id="only_the_month_item_carries_an_id",
        ),
    ],
)
def test_a_navbar_item_carries_its_hooks_alone(client_logged, path, read, expect):
    assert read(_nav(client_logged, path)) == expect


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
        # the Summary's Tabs at 5 years
        (
            "/summary/",
            [
                ("/summary/balance/5/", "Pajamos ir išlaidos"),
                ("/summary/saved/5/", "Pajamos ir taupymas"),
                ("/summary/funds/5/", "Taupymas"),
                ("/summary/expenses/5/", "Išlaidos"),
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

    # every element of the navbar that sends a request, then each act's form and label
    assert (
        re.findall(r'<(\w+)\b[^>]*\shx-get="([^"]+)"', nav),
        re.findall(
            r'<button type="button" hx-get="([^"]+)" hx-target="#mainModal">'
            r"([^<]+)</button>",
            nav,
        ),
    ) == ([("button", url) for url, _ in forms], forms)
