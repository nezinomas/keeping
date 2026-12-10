import re
from datetime import UTC, date, datetime

import pytest
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import split_class, tab_fragment
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingFactory
from .. import factories
from ..helper import (
    FUNDS_TAB,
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
    main_user.year = year
    main_user.save()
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


# each account takes 10,00 in; a worth is its Have, none leaves it never counted
@pytest.mark.parametrize(
    "worths, cells",
    [
        pytest.param([1500], [OVER] * 2, id="gain"),
        pytest.param([500], [UNDER] * 2, id="loss"),
        pytest.param([1000], [[HAVE, MATCH]] * 2, id="match"),
        pytest.param([None], [NOT_COUNTED] * 2, id="not_counted"),
        # the Total reads the counted row alone, the other's -10,00 neither a mismatch
        # nor a part of its sum
        pytest.param(
            [1000, None], [[HAVE, MATCH], NOT_COUNTED, [HAVE, MATCH]], id="one_counted"
        ),
        pytest.param([1500, None], [OVER, NOT_COUNTED, OVER], id="one_counted_over"),
        # +5,00 and -5,00: the rows disagree, so the Total's 0 is drawn, in ink
        pytest.param(
            [1500, 500],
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
    with quiet_build(main_user):
        for number, worth in enumerate(worths, start=1):
            account = AccountFactory(title=f"Account{number}")
            IncomeFactory(account=account, price=1000)
            if worth is not None:
                factories.AccountWorthFactory(account=account, price=worth)

    table = tab_table(client_logged, OVERVIEW, "accounts")

    assert _worth_cells(table) == cells


FUNDS_SENTENCE = (
    "Likučiai atnaujinami patys, kai išsaugote įrašą. "
    "Spauskite, jei skaičiai atrodo neteisingi."
)


# the Tab's one refresh button, in its quiet Check line: on Apžvalga inside the
# Sąskaitos Panel, on Fondai after both Panels, outside any, drawn with no fund too;
# the button swaps its own line, the loading overlay shown meanwhile
@pytest.mark.parametrize(
    "url_name, seed, sentence, tab, place",
    [
        pytest.param(
            OVERVIEW,
            factories.AccountWorthFactory,
            "✓ Sutampa su metų pinigų srautu.",
            "accounts",
            ("accounts", []),
            id="accounts",
        ),
        pytest.param(
            FUNDS_TAB,
            lambda: (SavingFactory(), PensionFactory()),
            FUNDS_SENTENCE,
            "savings",
            ("", ["savings", "pensions"]),
            id="funds",
        ),
        pytest.param(
            FUNDS_TAB,
            lambda: None,
            FUNDS_SENTENCE,
            "savings",
            ("", []),
            id="empty-funds",
        ),
    ],
)
def test_each_balance_tab_s_check_line_holds_its_refresh_swapping_it_under_the_overlay(
    client_logged, url_name, seed, sentence, tab, place
):
    seed()
    content = tab_fragment(client_logged, reverse(url_name))
    url = reverse("bookkeeping:regenerate_balances")

    assert (
        check_lines(content),
        check_line_places(content),
        check_line_swaps(content),
        re.findall(rf'<(\w+)\b[^>]*\shx-post="{url}"', content),
    ) == (
        [
            (
                ("check-line--quiet",),
                sentence,
                f"refresh-{tab}",
                url,
                "Perskaičiuoti likučius",
            )
        ],
        [place],
        [(f"check-line-{tab}", f"#check-line-{tab}", "outerHTML", "#indicator")],
        ["button"],
    )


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
    client_logged, url_name, panel, hooks, text
):
    factories.AccountWorthFactory()
    SavingFactory()
    PensionFactory()
    table = tab_table(client_logged, url_name, panel)
    attrs, head = re.search(r"<th\b([^>]*)>(.*?)</th>", table, re.S).groups()

    assert (split_class(attrs, "funds-table__name")[0], head.strip()) == (hooks, text)


# the refresh left the table heads: no head cell and no Panel title holds a button
@pytest.mark.parametrize("url_name", [OVERVIEW, FUNDS_TAB], ids=["accounts", "funds"])
def test_no_balance_tab_head_cell_or_panel_title_holds_a_button(
    client_logged, url_name
):
    factories.AccountWorthFactory()
    SavingFactory()
    PensionFactory()
    content = tab_fragment(client_logged, reverse(url_name))

    assert (
        re.findall(r"<(?:th|h2)\b[^>]*>(?:(?!</(?:th|h2)>).)*?<button\b", content, re.S)
        == []
    )
