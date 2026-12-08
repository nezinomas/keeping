import re
from datetime import UTC, date, datetime

import pytest
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import element, hook, hooks_of, tab_fragment
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingFactory
from .. import factories
from ..helper import FUNDS_TAB, cell_texts, quiet_build, tab_table, table_titled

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

    table = tab_table(client_logged, OVERVIEW, "Sąskaitos")
    first_cells = re.findall(r"<tr\b[^>]*>\s*<t[hd]([^>]*)>", table)

    assert (first_cells, cell_texts(table)) == (
        [""] * 3,
        [
            [
                "Sąskaitos",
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
                " ".join(re.sub(r"<[^>]+>", " ", inner).split()),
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

    table = tab_table(client_logged, OVERVIEW, "Sąskaitos")

    assert _worth_cells(table) == cells


def test_every_table_refreshes_every_balance(client_logged):
    factories.AccountWorthFactory()
    SavingFactory()
    PensionFactory()
    url = reverse("bookkeeping:regenerate_balances")
    overview, funds = (
        tab_fragment(client_logged, reverse(url_name))
        for url_name in (OVERVIEW, FUNDS_TAB)
    )

    # the icon opens the title's header cell; a funds table's carries its name width.
    # Its own id per table: the tab's reload gives the focus back to that id
    icons = [
        re.findall(
            r'<th(?: class="([^"]*)")?[^>]*>\s*'
            + element("span", "tip", "right")
            + r'[^>]* data-tip="([^"]*)">\s*<(\w+) type="(\w+)" id="([^"]*)"'
            + rf' {hook("refresh-icon")} hx-(\w+)="([^"]*)"[^>]*\baria-label="\2">'
            + r"\s*"
            + element("i", "bi-arrow-repeat")
            + r"[^>]*>",
            table_titled(content, title),
        )
        for content, title in (
            (overview, "Sąskaitos"),
            (funds, "Fondai"),
            (funds, "Pensijos"),
        )
    ]

    tip = "Bus atnaujinti visų metų balansai."
    assert [
        [(hooks_of(head, "funds-table__name"), *rest) for head, *rest in found]
        for found in icons
    ] == [
        [(hooks, tip, "button", "button", f"refresh-{kind}", "post", url)]
        for hooks, kind in (
            ((), "accounts"),
            (("funds-table__name",), "savings"),
            (("funds-table__name",), "pensions"),
        )
    ]
