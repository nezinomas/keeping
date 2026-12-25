import re
from datetime import UTC, date, datetime
from html.parser import HTMLParser

import pytest
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import select_year, split_class, tab_fragment
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingFactory
from .. import factories
from ..helper import (
    FUNDS_SENTENCE,
    FUNDS_TAB,
    MATCHES,
    QUIET,
    REFRESH_URL,
    cell_texts,
    check_line_places,
    check_line_swaps,
    check_lines,
    quiet_build,
    tab_table,
    words,
)

pytestmark = pytest.mark.django_db

OVERVIEW = "bookkeeping:tab_overview"


def test_accounts_table_draws_each_column_under_a_left_title(client_logged, main_user):
    year = 2000
    select_year(main_user, year)
    account = AccountFactory(title="Kasa")
    IncomeFactory(account=account, date=date(year - 1, 1, 1), price=100000)
    IncomeFactory(account=account, date=date(year, 1, 1), price=50000)
    ExpenseFactory(account=account, date=date(year, 1, 1), price=20000)
    factories.AccountWorthFactory(
        account=account, date=datetime(year, 1, 1, tzinfo=UTC), price=125000
    )

    table = tab_table(client_logged, OVERVIEW, "accounts")
    first_cells = re.findall(r"<tr\b[^>]*>\s*<t[hd]([^>]*)>", table)

    assert (first_cells, cell_texts(table)) == (
        [""] * 3,
        [
            [
                "Sąskaita",
                f"{year} pradžioje",
                "Pajamos",
                "Išlaidos",
                "Balansas",
                "Turiu",
                "Delta",
            ],
            [
                "Kasa",
                "1.000,00",
                "500,00",
                "200,00",
                "1.300,00",
                "1.250,00",
                "-50,00",
            ],
            ["Viso", "1.000,00", "500,00", "200,00", "1.300,00", "1.250,00", "-50,00"],
        ],
    )


# a body row's or the Total's last two cells, Have and Delta:
# (data-sign, data-cell, the check mark drawn, the text)
WORTH_CELL = re.compile(r"<td([^>]*)>(.*?)</td>", re.S)
# the check mark's name, read by a screen reader
CHECK_MARK = re.compile(
    r'<i\b(?=[^>]*\bclass="[^"]*\bbi-check-lg\b)(?=[^>]*\brole="img")'
    r'[^>]*\baria-label="([^"]*)"'
)


def _attr(attrs, name):
    found = re.search(rf'{name}="(\w*)"', attrs)
    return found.group(1) if found else "none"


def _worth_cells(table):
    body = table.split("</thead>")[1]
    return [
        [
            (
                _attr(attrs, "data-sign"),
                _attr(attrs, "data-cell"),
                next(iter(CHECK_MARK.findall(inner)), "none"),
                words(inner),
            )
            for attrs, inner in WORTH_CELL.findall(row)[-2:]
        ]
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, re.S)
    ]


HAVE = ("none", "", "none", "10,00")
MATCH = ("gain", "none", "Sutampa", "")
NOT_COUNTED = [("none", "empty", "none", NOTHING), ("none", "empty", "none", NOTHING)]
# a worth of 15,00 and of 5,00 against the 10,00 taken in
OVER = [("none", "", "none", "15,00"), ("gain", "none", "none", "5,00")]
UNDER = [("none", "", "none", "5,00"), ("loss", "none", "none", "-5,00")]
# an account whose worth was never checked
NO_WORTH = ()


# each account takes 10,00 in; its worths are its Have, NO_WORTH leaves it never counted
@pytest.mark.parametrize(
    "worths, cells",
    [
        pytest.param([(1500,)], [OVER] * 2, id="gain"),
        pytest.param([(500,)], [UNDER] * 2, id="loss"),
        pytest.param([(1000,)], [[HAVE, MATCH]] * 2, id="match"),
        pytest.param([NO_WORTH], [NOT_COUNTED] * 2, id="not_counted"),
        # the Total reads the counted row alone, the other's -10,00 neither a mismatch
        # nor a part of its sum
        pytest.param(
            [(1000,), NO_WORTH],
            [[HAVE, MATCH], NOT_COUNTED, [HAVE, MATCH]],
            id="one_counted",
        ),
        pytest.param(
            [(1500,), NO_WORTH], [OVER, NOT_COUNTED, OVER], id="one_counted_over"
        ),
        # +5,00 and -5,00: the rows disagree, so the Total's 0 is drawn, in ink
        pytest.param(
            [(1500,), (500,)],
            [
                OVER,
                UNDER,
                [("none", "", "none", "20,00"), ("none", "none", "none", "0")],
            ],
            id="cancels",
        ),
    ],
)
def test_have_and_delta_read_the_worth_check_on_the_row_and_the_total(
    main_user, client_logged, worths, cells
):
    select_year(main_user, 1999)
    with quiet_build(main_user):
        for number, prices in enumerate(worths, start=1):
            account = AccountFactory(title=f"Account{number}")
            IncomeFactory(account=account, price=1000, date=date(1999, 1, 1))
            for price in prices:
                factories.AccountWorthFactory(
                    account=account,
                    price=price,
                    date=datetime(1999, 1, 1, tzinfo=UTC),
                )

    table = tab_table(client_logged, OVERVIEW, "accounts")

    assert _worth_cells(table) == cells


# each balance Tab's route and seed; Fondai's Check line shows with no fund too
SEEDED_TABS = {
    "accounts": (OVERVIEW, factories.AccountWorthFactory),
    "funds": (FUNDS_TAB, lambda: (SavingFactory(), PensionFactory())),
    "empty-funds": (FUNDS_TAB, lambda: None),
}


class _RefreshPosters(HTMLParser):
    """(tag, its hx- and data-hx- attributes' names, sorted, valued or not) of each
    element posting the refresh, however its attributes are quoted."""

    def __init__(self):
        super().__init__()
        self.posters = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if REFRESH_URL in (values.get("hx-post"), values.get("data-hx-post")):
            names = [name for name, _ in attrs if name.startswith(("hx-", "data-hx-"))]
            self.posters.append((tag, sorted(names)))


def _refresh_posters(content):
    parser = _RefreshPosters()
    parser.feed(content)
    return parser.posters


def _line(sentence, tab):
    return [(QUIET, sentence, f"refresh-{tab}", REFRESH_URL, "Perskaičiuoti likučius")]


def _swap(tab):
    line = f"check-line-{tab}"
    return [(line, f"#{line}", "outerHTML", "#indicator")]


# an hx- or data-hx- attribute added to or dropped from the posting button, or a
# second element posting the refresh, fails
ONE_POSTER = [
    (
        "button",
        ["hx-headers", "hx-indicator", "hx-post", "hx-swap", "hx-target", "hx-vals"],
    )
]


@pytest.mark.parametrize(
    "name, read, expected",
    [
        pytest.param(
            "accounts", check_lines, _line(MATCHES, "accounts"), id="accounts-line"
        ),
        pytest.param(
            "funds", check_lines, _line(FUNDS_SENTENCE, "savings"), id="funds-line"
        ),
        pytest.param(
            "empty-funds",
            check_lines,
            _line(FUNDS_SENTENCE, "savings"),
            id="empty-funds-line",
        ),
        # the place: the Panel around the line, the Panels before it; Fondai's line
        # stands after both Panels, outside any
        pytest.param(
            "accounts", check_line_places, [("accounts", [])], id="accounts-place"
        ),
        pytest.param(
            "funds",
            check_line_places,
            [("", ["savings", "pensions"])],
            id="funds-place",
        ),
        pytest.param(
            "empty-funds", check_line_places, [("", [])], id="empty-funds-place"
        ),
        pytest.param(
            "accounts", check_line_swaps, _swap("accounts"), id="accounts-swap"
        ),
        pytest.param("funds", check_line_swaps, _swap("savings"), id="funds-swap"),
        pytest.param(
            "empty-funds", check_line_swaps, _swap("savings"), id="empty-funds-swap"
        ),
        pytest.param("accounts", _refresh_posters, ONE_POSTER, id="accounts-poster"),
        pytest.param("funds", _refresh_posters, ONE_POSTER, id="funds-poster"),
        pytest.param(
            "empty-funds", _refresh_posters, ONE_POSTER, id="empty-funds-poster"
        ),
    ],
)
def test_each_balance_tab_draws_its_check_line(
    main_user, client_logged, name, read, expected
):
    select_year(main_user, 1999)
    url_name, seed = SEEDED_TABS[name]
    with quiet_build(main_user):
        seed()

    assert read(tab_fragment(client_logged, reverse(url_name))) == expected


def _a_worth_of_each_kind():
    factories.AccountWorthFactory()
    SavingFactory()
    PensionFactory()


# a table's first header cell names its column, the Funds tables' name cell is blank
# over Fondas / Pensijų fondas
@pytest.mark.parametrize(
    "url_name, panel, hooks, text",
    [
        pytest.param(OVERVIEW, "accounts", (), "Sąskaita", id="accounts"),
        pytest.param(FUNDS_TAB, "savings", ("funds-table__name",), "", id="funds"),
        pytest.param(FUNDS_TAB, "pensions", ("funds-table__name",), "", id="pensions"),
    ],
)
def test_a_balance_table_s_first_head_cell_names_its_column_or_stays_blank(
    main_user, client_logged, url_name, panel, hooks, text
):
    with quiet_build(main_user):
        _a_worth_of_each_kind()
    table = tab_table(client_logged, url_name, panel)
    attrs, head = re.search(r"<th\b([^>]*)>(.*?)</th>", table, re.S).groups()

    assert (split_class(attrs, "funds-table__name")[0], head.strip()) == (hooks, text)


# the refresh left the table heads: no head cell and no Panel title holds a button
@pytest.mark.parametrize("url_name", [OVERVIEW, FUNDS_TAB], ids=["accounts", "funds"])
def test_no_balance_tab_head_cell_or_panel_title_holds_a_button(
    main_user, client_logged, url_name
):
    with quiet_build(main_user):
        _a_worth_of_each_kind()
    content = tab_fragment(client_logged, reverse(url_name))

    assert (
        re.findall(r"<(?:th|h2)\b[^>]*>(?:(?!</(?:th|h2)>).)*?<button\b", content, re.S)
        == []
    )
