import re
from datetime import date
from html.parser import HTMLParser

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ....core.tests.utils import (
    MAIN_NAV,
    MONTH_NAMES,
    element,
    hook,
    ids_drawn_twice,
    named_groups,
    popover_menus,
    render_cotton,
    tab_fragment,
)
from ....counts.tests.factories import CountTypeFactory

pytestmark = pytest.mark.django_db

# a name that opens its menu, as its item has no page
NAME_BUTTON = r"<button\b[^>]*>\s*([^<]+?)\s*</button>"


def _active_items(client, path: str) -> list[str]:
    """Each lit item and section link: its url, or the name an item with no page shows."""
    return [
        item or name or section
        for item, name, section in re.findall(
            element("div", "active")
            + rf'[^>]*>\s*(?:<a href="([^"]+)"|{NAME_BUTTON})'
            + r'|<a href="([^"]+)" '
            + hook("active"),
            _nav(client, path),
        )
    ]


def _page(client, path: str) -> str:
    return client.get(path).content.decode()


def _nav(client, path: str) -> str:
    return MAIN_NAV.search(_page(client, path))[0]


def _section(path, url_name):
    return pytest.param(path, {}, [reverse(url_name)], id=path)


def _section_of_more(path, url_name):
    # its item in the bar, then its link in the menu
    return pytest.param(path, {}, [reverse(url_name)] * 2, id=path)


class _Names(HTMLParser):
    """Each tier's (name, url), "" where the name is no link, its menus left out."""

    def __init__(self):
        super().__init__()
        self.open, self.tiers = [], []

    def handle_starttag(self, tag, attrs):
        self.open.append(dict(attrs))
        if "nav-tier" in self.open[-1].get("class", "").split():
            self.tiers.append([])

    def handle_endtag(self, tag):
        self.open.pop()

    def handle_data(self, data):
        if data.strip() and not any("popover" in attrs for attrs in self.open):
            self.tiers[-1].append((data.strip(), self.open[-1].get("href", "")))


def _names_by_tier(nav: str) -> list[list[tuple[str, str]]]:
    names = _Names()
    names.feed(nav)
    return names.tiers


# a section in *Daugiau*: its url and name, then its Tabs' links
SECTION = re.compile(r'<div>\s*<a href="([^"]+)"[^>]*>([^<]+)</a>(.*?)</div>', re.S)


def _more(nav: str) -> list[tuple[str, str, str]]:
    return SECTION.findall(nav[re.search(element("div", "nav-more"), nav).start() :])


def _sections_of_more(nav: str) -> list[tuple[str, str]]:
    return [(name, url) for url, name, _ in _more(nav)]


@pytest.mark.parametrize(
    "read, expect",
    [
        pytest.param(
            _names_by_tier,
            [
                [("2004", "/"), ("Kovas", "/month/")],
                [
                    ("Išlaidos", "/expenses/"),
                    ("Pajamos", "/incomes/"),
                    ("Pervedimai", "/transactions/"),
                    ("Gėrimai", "/drinks/"),
                    ("Kiek", "/counts/"),
                    ("Knygos", "/books/"),
                ],
                [
                    ("Detali", "/detailed/"),
                    ("Taupymas", "/savings/"),
                    ("Skolos", "/debts/"),
                    ("Planai", "/plans/"),
                    ("Grafikai", "/summary/"),
                    ("Daugiau", ""),
                ],
                [("ona", "")],
            ],
            id="names_by_tier",
        ),
        pytest.param(
            _sections_of_more,
            [
                ("Detali", "/detailed/"),
                ("Taupymas", "/savings/"),
                ("Skolos", "/debts/"),
                ("Planai", "/plans/"),
                ("Grafikai", "/summary/"),
            ],
            id="sections_of_daugiau",
        ),
    ],
)
def test_the_main_menu_holds_its_items_in_their_tiers(
    client_logged, main_user, read, expect
):
    main_user.year, main_user.month, main_user.username = 2004, 3, "ona"
    main_user.save()

    assert read(_nav(client_logged, "/")) == expect


OFTEN = [
    ("/expenses/", "Išlaidos"),
    ("/incomes/", "Pajamos"),
    ("/transactions/", "Pervedimai"),
    ("/drinks/", "Gėrimai"),
    ("/counts/", "Kiek"),
    ("/books/", "Knygos"),
]
SOMETIMES = [
    ("/detailed/", "Detali"),
    ("/savings/", "Taupymas"),
    ("/debts/", "Skolos"),
    ("/plans/", "Planai"),
    ("/summary/", "Grafikai"),
]


def _phone_menu(content: str) -> str:
    # the popover's own end: the page's next part is its loader
    return "".join(
        re.findall(
            r'<div id="phone-menu".*?(?=<div [^>]*id="indicator")', content, re.S
        )
    )


def _phone_menu_groups(content: str) -> list[tuple[bool, str, list[tuple[str, str]]]]:
    """(whether its heading names it, the heading, its (url, name) links) of each."""
    row = rf'<a {hook("phone-menu__row")} href="([^"]+)"[^>]*>([^<]+)</a>'
    return [
        (named, name, re.findall(row, rows))
        for named, name, rows in named_groups(
            _phone_menu(content), "phone-menu__group", "phone-menu__heading"
        )
    ]


def _phone_menu_foot(content: str) -> list[tuple[str, str, str]]:
    """(tag, url or "", text) of each part of the sheet's foot, in order."""
    _, _, foot = _phone_menu(content).partition("phone-menu__foot")
    return re.findall(
        r'<(span|a|button)\b(?:[^>]*href="([^"]+)")?[^>]*>([^<]*)</\1>', foot
    )


@pytest.mark.parametrize(
    "is_superuser, settings",
    [
        pytest.param(True, [("/settings/", "Nustatymai")], id="superuser"),
        pytest.param(False, [], id="plain_user"),
    ],
)
def test_the_phone_menu_lists_every_section_then_the_user(
    client_logged, main_user, is_superuser, settings
):
    main_user.is_superuser, main_user.username = is_superuser, "ona<b>"
    main_user.save()

    content = _page(client_logged, "/")

    assert (_phone_menu_groups(content), _phone_menu_foot(content)) == (
        [(True, "Dažnai", OFTEN), (True, "Kartais", SOMETIMES + settings)],
        [
            ("span", "", "ona&lt;b&gt;"),
            ("a", reverse("users:password_change"), "Keisti slaptažodį"),
            ("button", "", "Išsiregistruoti"),
        ],
    )


# a column of *Daugiau*: whether it is drawn hidden, then its links
COLUMN = re.compile(r"<div( hidden)?>\s*(<a .*?)</div>", re.S)


def _columns(nav: str) -> list[tuple[bool, list[str]]]:
    """(hidden, its name and its links' names) of each column of *Daugiau*."""
    menu = nav[re.search(element("div", "nav-more"), nav).start() :]
    return [
        (bool(hidden), re.findall(r"<a [^>]*>([^<]*)</a>", links))
        for hidden, links in COLUMN.findall(menu)
    ]


TRANSACTIONS = [
    "Pervedimai",
    "Pervedimai",
    "Fondų pardavimai",
    "Fondų keitimai",
    "Sąskaitos",
]
SAVINGS = ["Taupymas", "Taupymas", "Fondai", "II pakopa", "II pakopos fondai"]
DEBTS = ["Skolos", "Paskolinta", "Grąžino", "Pasiskolinta", "Grąžinau"]
CHARTS = [
    "Grafikai",
    "Pajamos ir išlaidos",
    "Pajamos ir taupymas",
    "Taupymas",
    "Išlaidos",
]


# *Knygos* moved to the second group and *Taupymas* to the first, each group in the
# app's order; a key the app no longer has is no section
@pytest.mark.parametrize(
    "read, expect",
    [
        pytest.param(
            lambda page: [
                [name for name, _ in tier]
                for tier in _names_by_tier(MAIN_NAV.search(page)[0])
            ],
            [
                ["2004", "Kovas"],
                ["Išlaidos", "Pajamos", "Pervedimai", "Gėrimai", "Kiek", "Taupymas"],
                ["Knygos", "Detali", "Skolos", "Planai", "Grafikai", "Daugiau"],
                ["ona"],
            ],
            id="the_bar",
        ),
        pytest.param(
            lambda page: _columns(MAIN_NAV.search(page)[0]),
            [
                (True, ["Išlaidos"]),
                (True, ["Pajamos"]),
                (True, TRANSACTIONS),
                (True, ["Gėrimai"]),
                (True, ["Kiek", "Tea"]),
                (True, SAVINGS),
                (False, ["Knygos"]),
                (False, ["Detali"]),
                (False, DEBTS),
                (False, ["Planai"]),
                (False, CHARTS),
            ],
            id="daugiau",
        ),
        pytest.param(
            _phone_menu_groups,
            [
                (True, "Dažnai", [*OFTEN[:5], SOMETIMES[1]]),
                (True, "Kartais", [OFTEN[5], SOMETIMES[0], *SOMETIMES[2:]]),
            ],
            id="the_phones_sheet",
        ),
    ],
)
def test_the_main_menu_follows_the_users_groups(client_logged, main_user, read, expect):
    main_user.year, main_user.month, main_user.username = 2004, 3, "ona"
    main_user.is_superuser = False
    main_user.menu_sometimes = ["charts", "gone", "plans", "debts", "detailed", "books"]
    main_user.save()
    CountTypeFactory(title="Tea", user=main_user)

    assert read(_page(client_logged, "/")) == expect


ALL = OFTEN + SOMETIMES
ALL_KEYS = [
    "expenses",
    "incomes",
    "transactions",
    "drinks",
    "counts",
    "books",
    "detailed",
    "savings",
    "debts",
    "plans",
    "charts",
]
SETTINGS = [("/settings/", "Nustatymai")]


@pytest.mark.parametrize(
    "sometimes, is_superuser, sheet",
    [
        pytest.param([], False, [(True, "Dažnai", ALL)], id="all_often"),
        pytest.param(
            [],
            True,
            [(True, "Dažnai", ALL), (True, "Kartais", SETTINGS)],
            id="all_often_with_the_settings",
        ),
        pytest.param(ALL_KEYS, False, [(True, "Kartais", ALL)], id="all_sometimes"),
    ],
)
def test_a_group_left_empty_is_not_drawn(
    client_logged, main_user, sometimes, is_superuser, sheet
):
    main_user.year, main_user.month, main_user.username = 2004, 3, "ona"
    main_user.is_superuser, main_user.menu_sometimes = is_superuser, sometimes
    main_user.save()

    page = _page(client_logged, "/")

    # a tier draws the divider before it, so one tier is one divider
    assert (_names_by_tier(MAIN_NAV.search(page)[0]), _phone_menu_groups(page)) == (
        [
            [("2004", "/"), ("Kovas", "/month/")],
            [*((name, url) for url, name in ALL), ("Daugiau", "")],
            [("ona", "")],
        ],
        sheet,
    )


def test_the_menus_queries_do_not_grow_with_the_sections_moved(
    client_logged, main_user
):
    counts = []
    for moved in (2, 6):
        main_user.menu_sometimes = ALL_KEYS[:moved]
        main_user.save()
        with CaptureQueriesContext(connection) as queries:
            tiers = _names_by_tier(_nav(client_logged, "/"))
        # the group's own sections and *Daugiau*
        counts.append((len(tiers[2]) - 1, len(queries)))

    (two, few), (six, many) = counts
    assert (two, six, many) == (2, 6, few)


@pytest.mark.parametrize(
    "path, marked",
    [
        pytest.param("/expenses/", [("/expenses/", "page")], id="opened_often"),
        pytest.param("/savings/", [("/savings/", "page")], id="opened_sometimes"),
        pytest.param("/settings/", [("/settings/", "page")], id="the_settings"),
        pytest.param("/", [], id="the_index"),
    ],
)
def test_the_phone_menu_marks_the_open_section(client_logged, main_user, path, marked):
    main_user.is_superuser = True
    main_user.save()

    menu = _phone_menu(_page(client_logged, path))

    assert re.findall(r'href="([^"]+)" aria-current="([^"]*)"', menu) == marked


@pytest.mark.parametrize(
    "path, user, expected",
    [
        _section("/", "bookkeeping:tab_overview"),
        _section("/month/", "bookkeeping:tab_days"),
        _section("/month/days/3/", "bookkeeping:tab_days"),
        _section("/month/plan/", "bookkeeping:tab_days"),
        _section_of_more("/detailed/", "bookkeeping:detailed"),
        _section_of_more("/expenses/", "expenses:index"),
        _section_of_more("/incomes/", "incomes:index"),
        _section_of_more("/transactions/", "transactions:index"),
        _section_of_more("/savings/", "savings:index"),
        _section_of_more("/debts/", "debts:index"),
        _section_of_more("/books/", "books:index"),
        _section_of_more("/drinks/", "drinks:index"),
        # {counter} is the test's Counter's pk
        _section_of_more("/counts/{counter}/", "counts:redirect"),
        _section_of_more("/plans/", "plans:index"),
        *(
            _section_of_more(path, "bookkeeping:summary")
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
        pytest.param(
            "/books/",
            {"menu_sometimes": ["books"]},
            [reverse("books:index")] * 2,
            id="a_moved_section",
        ),
        # Settings lights the user menu, which has no link: its name
        pytest.param(
            reverse("users:settings_index"),
            {"is_superuser": True, "username": "jonas"},
            ["jonas"],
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

    assert _active_items(client_logged, path.format(counter=counter.pk)) == expected


# each menu in the bar's order, with the name its button goes by
MENUS = [
    ("menu-bookkeeping", "2004"),
    ("menu-month", "Kovas"),
    ("menu-expenses", "Išlaidos"),
    ("menu-transactions", "Pervedimai"),
    ("menu-counts", "Kiek"),
    ("menu-books", "Knygos"),
    ("menu-savings", "Taupymas"),
    ("menu-debts", "Skolos"),
    ("menu-charts", "Grafikai"),
    ("menu-more", "Daugiau"),
    ("menu-settings", "ona"),
]


@pytest.mark.parametrize(
    "counters, menus",
    [
        pytest.param(["Tea"], MENUS, id="a_counter"),
        pytest.param(
            [], [menu for menu in MENUS if menu[1] != "Kiek"], id="no_counter"
        ),
    ],
)
def test_each_menu_is_a_popover_its_own_button_opens(
    client_logged, main_user, counters, menus
):
    main_user.year, main_user.month, main_user.username = 2004, 3, "ona"
    main_user.save()
    for title in counters:
        CountTypeFactory(title=title, user=main_user)

    assert popover_menus(_nav(client_logged, "/")) == {
        "buttons": menus,
        "menus": [menu for menu, _ in menus],
    }


def _links(content: str) -> list[tuple[str, str]]:
    return re.findall(r'<a href="([^"]*)">([^<]*)</a>', content)


def _menu(nav: str, section: str) -> str:
    """What the menu of `section` holds, one with no box inside."""
    return re.search(rf'id="menu-{section}" popover>(.*?)</div>', nav, re.S)[1]


@pytest.mark.parametrize(
    # drawn in the bar, in *Daugiau* or in both places
    "item_url, places, tabs",
    [
        (
            "/transactions/",
            1,
            [
                (reverse("transactions:tab_transactions"), "Pervedimai"),
                (reverse("transactions:tab_sales"), "Fondų pardavimai"),
                (reverse("transactions:tab_switches"), "Fondų keitimai"),
                (reverse("transactions:tab_accounts"), "Sąskaitos"),
            ],
        ),
        (
            "/savings/",
            2,
            [
                (reverse("savings:tab_savings"), "Taupymas"),
                (reverse("savings:tab_funds"), "Fondai"),
                (reverse("savings:tab_pensions"), "II pakopa"),
                (reverse("savings:tab_pension_funds"), "II pakopos fondai"),
            ],
        ),
        (
            "/debts/",
            2,
            [
                (reverse("debts:tab_lend"), "Paskolinta"),
                (reverse("debts:tab_lend_returns"), "Grąžino"),
                (reverse("debts:tab_borrow"), "Pasiskolinta"),
                (reverse("debts:tab_borrow_returns"), "Grąžinau"),
            ],
        ),
        # no Tabs: each month's records, then the year's
        (
            "/expenses/",
            1,
            [
                *(
                    (f"/expenses/data/{month}/", name)
                    for month, name in enumerate(MONTH_NAMES, start=1)
                ),
                ("/expenses/data/all/", "Visi įrašai"),
            ],
        ),
        # a section with one page, listed in *Daugiau* alone
        ("/detailed/", 1, []),
        ("/plans/", 1, []),
        (
            "settings",
            1,
            [
                (reverse("users:password_change"), "Keisti slaptažodį"),
                (reverse("users:settings_index"), "Nustatymai"),
            ],
        ),
        # the Summary's Tabs at 5 years
        (
            "/summary/",
            2,
            [
                ("/summary/balance/5/", "Pajamos ir išlaidos"),
                ("/summary/saved/5/", "Pajamos ir taupymas"),
                ("/summary/funds/5/", "Taupymas"),
                ("/summary/expenses/5/", "Išlaidos"),
            ],
        ),
    ],
)
def test_the_tab_menus_name_their_tabs_in_order(client_logged, item_url, places, tabs):
    nav = _nav(client_logged, "/")
    in_more = {url: links for url, _, links in _more(nav)}
    in_the_bar = {
        "/expenses/": "expenses",
        "/transactions/": "transactions",
        "/savings/": "savings",
        "/debts/": "debts",
        "/summary/": "charts",
        "settings": "settings",
    }
    drawn = [in_more[item_url]] if item_url in in_more else []
    drawn += [_menu(nav, in_the_bar[item_url])] if item_url in in_the_bar else []

    assert [_links(menu) for menu in drawn] == [tabs] * places


@pytest.mark.parametrize(
    "path, item_url, month, expect",
    [
        pytest.param("/month/", "/", 3, ["2004"], id="the_selected_year"),
        pytest.param("/month/", "/month/", 3, ["Kovas"], id="month_on_the_month_page"),
        pytest.param("/expenses/", "/month/", 3, ["Kovas"], id="month_off_it"),
        pytest.param("/expenses/", "/month/", 12, ["Gruodis"], id="another_month"),
        # Q23.10 renamed counts' forms, not the app the navbar names, in the bar and
        # in *Daugiau*
        pytest.param(
            "/", reverse("counts:redirect"), 3, ["Kiek"] * 2, id="the_counts_app"
        ),
    ],
)
def test_the_navbar_names_each_item_by_what_it_holds(
    client_logged, main_user, path, item_url, month, expect
):
    main_user.year, main_user.month = 2004, month
    main_user.save()

    nav = _nav(client_logged, path)

    assert re.findall(rf'<a href="{item_url}">\s*([^<]+?)\s*</a>', nav) == expect


@time_machine.travel("2006-01-01")
def test_the_year_menu_lists_each_year_newest_first_marking_the_selected(
    client_logged, main_user
):
    main_user.year = 2004
    main_user.save()
    main_user.journal.first_record = date(2003, 5, 6)
    main_user.journal.save()

    grid = re.search(
        element("div", "year-grid") + r"[^>]*>(.*?)</div>",
        _nav(client_logged, "/"),
        re.S,
    )[1]

    assert re.findall(r'<a href="([^"]+)"([^>]*)>([^<]*)</a>', grid) == [
        ("/year/2007/", "", "2007"),
        ("/year/2006/", "", "2006"),
        ("/year/2005/", "", "2005"),
        ("/year/2004/", ' aria-current="true"', "2004"),
        ("/year/2003/", "", "2003"),
    ]


def _month_list(tab: str) -> list[tuple[str, str]]:
    return [
        (f"/month/{tab}/{month}/", name)
        for month, name in enumerate(MONTH_NAMES, start=1)
    ]


def _menu_links(content: str) -> list[tuple[str, str]]:
    return _links(_menu(content, "month"))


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
        # the navbar's one id outside a menu
        pytest.param(
            "/expenses/",
            _nav,
            lambda nav: re.findall(
                r'<div\b(?![^>]*\spopover)[^>]*\sid="([^"]*)"([^>]*)', nav
            ),
            [("nav-month", "")],
            id="only_the_month_item_carries_an_id",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            lambda fragment: re.findall(
                r'\sid="(nav-month|menu-[^"]*)" (hx-swap-oob="true"|popover)', fragment
            ),
            [("nav-month", 'hx-swap-oob="true"'), ("menu-month", "popover")],
            id="a_month_fragment_swaps_its_item_and_menu",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            lambda fragment: re.findall(
                element("div", "active")
                + r' id="nav-month"[^>]*>\s*<a href="([^"]*)">\s*([^<]*?)\s*</a>',
                fragment,
            ),
            [("/month/", "Kovas")],
            id="a_month_fragment_lights_its_item",
        ),
        pytest.param("/month/", _page, ids_drawn_twice, [], id="no_id_twice"),
    ],
)
def test_the_navbar_month_item_on_each_page(client_logged, path, fetch, read, expect):
    assert read(fetch(client_logged, path)) == expect


def test_a_section_with_no_url_raises():
    with pytest.raises(ValueError, match="the template value url is empty"):
        render_cotton(
            '<c-nav-section section="plans">Planai</c-nav-section>',
            nav_active=frozenset(),
        )


# the Month fragment's `oob` (or a page's `id`) lights no item that passes none
def test_a_navbar_item_takes_none_of_the_pages_own_values():
    content = render_cotton(
        '<c-nav-item section="month">Kovas</c-nav-item>',
        oob=True,
        id="page-id",
        nav_active=frozenset(),
    )

    assert re.search(r"<div([^>]*)>\s*<(\w+)", content).groups() == ("", "button")


def test_the_navbar_menus_without_a_page_stay_unlinked_where_a_page_has_a_url(
    client_logged, main_user
):
    main_user.username = "ona"
    main_user.save()

    # Books' Knygų sąrašas passes its own `url` to the page's context
    nav = _nav(client_logged, reverse("books:tab_data", args=["all"]))

    assert re.findall(rf"<div>\s*{NAME_BUTTON}", nav) == ["Daugiau", "ona"]
