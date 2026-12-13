import re
from datetime import date, datetime
from functools import partial

import pytest
import pytz
from django.db import transaction
from django.test import Client
from django.urls import reverse

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import (
    flat_figure_cells,
    hook,
    select_year,
    tab_fragment,
)
from ....incomes.tests.factories import IncomeFactory
from ....pensions.tests.factories import (
    PensionFactory,
    PensionTypeFactory,
)
from ....savings.models import SavingType
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ....transactions.tests.factories import SavingChangeFactory
from ....users.tests.factories import UserFactory
from ..factories import PensionWorthFactory
from ..helper import (
    FUNDS_TAB,
    KINDS,
    PANEL_TITLE,
    cell,
    cell_attrs,
    cell_texts,
    closed_fund_with_a_sell,
    fund_with_a_sell,
    funds_table,
    panel_table,
    quiet_build,
    row_cells,
    row_tags,
    row_titles,
    signed_cells,
    stale_fund,
    switch_a_into_b,
    tab_cards,
    total_cells,
    total_tags,
    view_queries,
)
from ..signals.helpers import buy, sell, worth

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _the_year(main_user):
    # the selected year: the heads and Closes below are read for 1999
    select_year(main_user, 1999)


def _fondai(client):
    return flat_figure_cells(tab_fragment(client, reverse(FUNDS_TAB)))


@pytest.mark.parametrize(
    "panel, rows",
    [
        pytest.param("savings", ["FFF"], id="funds"),
        # the funds of kind Pensijos first, then the II pillar's Pension funds
        pytest.param("pensions", ["PPP", "Pensija A"], id="pensions"),
    ],
)
def test_each_table_lists_its_own_funds(client_logged, main_user, panel, rows):
    with quiet_build(main_user):
        SavingFactory(saving_type=SavingTypeFactory(title="FFF", type="funds"))
        SavingFactory(saving_type=SavingTypeFactory(title="PPP", type="pensions"))
        PensionFactory(pension_type=PensionTypeFactory(title="Pensija A"))

    assert row_titles(funds_table(client_logged, panel)) == rows


INCOME = (1999, 10000)
# 20,49 saved in one fund: its share 20,5 % of INCOME
A_FUND_OF_20 = [(2049, 0, "account", "funds")]


# every Fund kind's invested price, not the II pillar, in whole euros, its share of the
# incomes the note; no incomes: no note; no Savings: the empty Card
SHARES = {
    "0": (INCOME, [], ("&mdash;", "", "empty")),
    "0-of-small-incomes": ((1999, 10), [], ("&mdash;", "", "empty")),
    "5": (INCOME, [(500, 0, "account", "funds")], ("5", "5,0%", "neutral")),
    "20": (INCOME, A_FUND_OF_20, ("20", "20,5%", "neutral")),
    "over-the-incomes": (
        (1999, 10),
        [(20, 0, "account", "funds")],
        ("0", "200,0%", "neutral"),
    ),
    **{
        source: (INCOME, [(2000, 500, source, "funds")], ("20", "20,0%", "neutral"))
        for source in SavingType.FeeSource.values
    },
    "every-fund-kind": (
        (1999, 1000000),
        [
            (123456, 0, "account", "funds"),
            (500, 0, "account", "shares"),
            (500, 0, "account", "pensions"),
        ],
        ("1.245", "12,4%", "neutral"),
    ),
    "no-incomes": ((2000, 10000), A_FUND_OF_20, ("20", "", "neutral")),
    # neither Savings nor incomes: the empty Card carries no note (Q274)
    "neither": ((2000, 10000), [], ("&mdash;", "", "empty")),
}


def _drawn_alone(django_db_blocker, seed):
    """The Fondai tab of a user holding only what `seed` saves, its rows rolled back:
    `main_user` and `client_logged` are function-scoped."""
    with django_db_blocker.unblock(), transaction.atomic():
        user = UserFactory()
        user.journal.first_record = date(1999, 1, 1)
        user.journal.save()
        select_year(user, 1999)
        with quiet_build(user):
            seed()
        client = Client()
        client.force_login(user)
        content = _fondai(client)
        transaction.set_rollback(True)
    return content


def _share_seed(income, savings):
    """`income` (year, price) and each of `savings` saved."""
    year, price = income
    IncomeFactory(date=date(year, 1, 1), price=price)
    PensionFactory(date=date(1999, 1, 1), price=7000, fee=0)
    # another year's Savings count in neither the share nor its note
    buy(SavingTypeFactory(title="Earlier"), 9800, when=date(1998, 1, 1))
    buy(SavingTypeFactory(title="Later"), 9900, when=date(2000, 1, 1))
    for saved, fee, fee_source, kind in savings:
        SavingFactory(
            price=saved,
            fee=fee,
            saving_type=SavingTypeFactory(
                title=f"Fund {kind}", fee_source=fee_source, type=kind
            ),
        )


@pytest.fixture(name="share_tabs", scope="module")
def fixture_share_tabs(django_db_setup, django_db_blocker):
    return {
        case: _drawn_alone(django_db_blocker, partial(_share_seed, income, savings))
        for case, (income, savings, _) in SHARES.items()
    }


def _share_card(content):
    return tab_cards(content)[:1]


def _alerts(content):
    return re.findall(hook("alert"), content)


# each Fondai tab of SHARES: its Saved share Card, and no alert drawn
@pytest.mark.parametrize(
    "case, read, expected",
    [
        *(
            pytest.param(
                case,
                _share_card,
                [("Pajamų dalis pervedama taupymui", *card)],
                id=f"card-{case}",
            )
            for case, (_, _, card) in SHARES.items()
        ),
        *(pytest.param(case, _alerts, [], id=f"alerts-{case}") for case in SHARES),
    ],
)
def test_a_saved_share_case_s_fondai_tab_draws(share_tabs, case, read, expected):
    assert read(share_tabs[case]) == expected


def _fund(bought, worth_price):
    """A seed: a fund bought for `bought` and worth `worth_price` at the year end."""

    def seed():
        fund = SavingTypeFactory(title="Fund")
        buy(fund, bought)
        worth(fund, worth_price)

    return seed


# 300,60 of profit, 30,06 %
_gaining_fund = _fund(100000, 130060)


def _gaining_pension():
    """Bought 600,00, worth 700,00: 100,00 of profit, 16,67 %."""
    pension = PensionTypeFactory(title="Pension")
    PensionFactory(pension_type=pension, price=60000, fee=0)
    PensionWorthFactory(pension_type=pension, price=70000)


FUND_PROFIT = ("Fondų pelnas", "301", "30,1%", "neutral")
PENSION_PROFIT = ("Pensijų pelnas", "100", "16,7%", "neutral")
NO_FUND_PROFIT = ("Fondų pelnas", "&mdash;", "", "empty")
NO_PENSION_PROFIT = ("Pensijų pelnas", "&mdash;", "", "empty")


PROFITS = {
    "both": (
        [_gaining_fund, _gaining_pension],
        [FUND_PROFIT, PENSION_PROFIT],
        ["Fondai", "Pensijos"],
    ),
    "no-pensions": ([_gaining_fund], [FUND_PROFIT, NO_PENSION_PROFIT], ["Fondai"]),
    "no-funds": ([_gaining_pension], [NO_FUND_PROFIT, PENSION_PROFIT], ["Pensijos"]),
    "neither": ([], [NO_FUND_PROFIT, NO_PENSION_PROFIT], []),
    # a table with rows but no profit draws its Card empty too (Q45)
    "zero-profit": (
        [_fund(100000, 100000), _gaining_pension],
        [NO_FUND_PROFIT, PENSION_PROFIT],
        ["Fondai", "Pensijos"],
    ),
    "loss": (
        [_fund(100000, 70000)],
        [("Fondų pelnas", "-300", "-30,0%", "neutral"), NO_PENSION_PROFIT],
        ["Fondai"],
    ),
    # under 0,50 either way the figure keeps its cents, never a "0", and its note
    # its one decimal, "0,0%" too (Q47, Q66); from 0,50 whole euros
    **{
        case: (
            [_fund(bought, worth_price)],
            [("Fondų pelnas", *figure_note, "neutral"), NO_PENSION_PROFIT],
            ["Fondai"],
        )
        for case, bought, worth_price, figure_note in (
            ("cents", 1000, 1030, ("0,30", "3,0%")),
            ("cents-loss", 1000, 970, ("-0,30", "-3,0%")),
            ("cents-of-a-big-fund", 100000, 100030, ("0,30", "0,0%")),
            ("under-half-a-euro", 10000, 10049, ("0,49", "0,5%")),
            ("under-half-a-euro-loss", 10000, 9951, ("-0,49", "-0,5%")),
            ("half-a-euro", 10000, 10050, ("1", "0,5%")),
            ("half-a-euro-loss", 10000, 9950, ("-1", "-0,5%")),
        )
    },
}


def _seeded(seeds):
    for seed in seeds:
        seed()


@pytest.fixture(name="profit_tabs", scope="module")
def fixture_profit_tabs(django_db_setup, django_db_blocker):
    return {
        case: _drawn_alone(django_db_blocker, partial(_seeded, seeds))
        for case, (seeds, _, _) in PROFITS.items()
    }


def _profit_cards(content):
    return tab_cards(content)[1:]


def _tables(content):
    return re.findall(PANEL_TITLE, content)


# each Fondai tab of PROFITS: its profit Cards, and a table for each kind holding a
# fund
@pytest.mark.parametrize(
    "case, read, expected",
    [
        *(
            pytest.param(case, _profit_cards, cards, id=f"cards-{case}")
            for case, (_, cards, _) in PROFITS.items()
        ),
        *(
            pytest.param(case, _tables, tables, id=f"tables-{case}")
            for case, (_, _, tables) in PROFITS.items()
        ),
    ],
)
def test_a_profit_case_s_fondai_tab_draws(profit_tabs, case, read, expected):
    assert read(profit_tabs[case]) == expected


def _a_checked_fund():
    fund = SavingTypeFactory(title="Fondas A")
    buy(fund, 500)
    worth(fund, 5, month=1, day=3)
    worth(fund, 2, month=1, day=1, year=1111)


def _a_checked_pension():
    fund = PensionTypeFactory(title="Pensija A")
    PensionFactory(pension_type=fund)
    PensionWorthFactory(pension_type=fund, date=datetime(1999, 1, 3, tzinfo=pytz.utc))
    PensionWorthFactory(pension_type=fund, date=datetime(1111, 1, 1, tzinfo=pytz.utc))


@pytest.mark.parametrize(
    "panel, seed, row",
    [
        pytest.param("savings", _a_checked_fund, "Fondas A", id="funds"),
        pytest.param("pensions", _a_checked_pension, "Pensija A", id="pensions"),
    ],
)
def test_table_dates_the_latest_check(client_logged, main_user, panel, seed, row):
    with quiet_build(main_user):
        seed()

    assert row_cells(funds_table(client_logged, panel), row)[8] == "1999-01-03"


def _bought_and_sold(kind):
    return fund_with_a_sell("Fund", 100000, 60000, kind=kind)


def _bought(kind):
    buy(SavingTypeFactory(title="Fund", type=kind), 100000)


COST = ("1.000,00", "")
CLOSED_EMPTY = [False, True, True, False, False]
OPEN_EMPTY = [False, True, True, True, True]
NO_PROFIT = [COST, *[(NOTHING, "")] * 4]


@pytest.mark.parametrize(
    "seed, panel, cells",
    [
        pytest.param(
            partial(closed_fund_with_a_sell, "Fund", 100000, 60000, 1999, kind="funds"),
            "savings",
            (
                [
                    COST,
                    (NOTHING, ""),
                    (NOTHING, ""),
                    ("-400,00", "loss"),
                    ("-40,0%", "loss"),
                ],
                CLOSED_EMPTY,
            ),
            id="closed-funds",
        ),
        pytest.param(
            partial(
                closed_fund_with_a_sell,
                "Fund",
                2596753,
                3459722,
                1999,
                fee=20000,
                kind="pensions",
            ),
            "pensions",
            (
                [
                    ("25.967,53", ""),
                    (NOTHING, ""),
                    (NOTHING, ""),
                    ("8.429,69", "gain"),
                    ("32,5%", "gain"),
                ],
                CLOSED_EMPTY,
            ),
            id="closed-pensions",
        ),
        *(
            pytest.param(
                partial(seed, kind),
                panel,
                (NO_PROFIT, OPEN_EMPTY),
                id=f"{case}-{kind}",
            )
            for case, seed in (("open-sold", _bought_and_sold), ("open", _bought))
            for panel, kind in KINDS
        ),
    ],
)
def test_a_fund_drawn_without_a_worth_reads_its_profit_only_once_closed(
    client_logged, main_user, seed, panel, cells
):
    with quiet_build(main_user):
        seed()

    tags = row_tags(funds_table(client_logged, panel), "Fund")
    # its cost, then its date, its worth, its profit and the profit's percent
    picked = [tags[4], *tags[8:]]

    assert (
        signed_cells(picked),
        ['data-cell="empty"' in rest for (_hooks, rest), _text in picked],
    ) == cells


def _shape(table):
    """The attributes of each row, then of its cells: per header row, the row, the foot
    row."""
    head = re.search(r"<thead>(.*?)</thead>", table, re.S).group(1)
    body = re.search(r"<tbody>(.*?)</tbody>", table, re.S).group(1)
    foot = re.search(r"<tfoot>(.*?)</tfoot>", table, re.S).group(1)
    return {
        "head": [
            [cell_attrs(row_attrs)]
            + [cell_attrs(attrs) for attrs in re.findall(r"<th([^>]*)>", row)]
            for row_attrs, row in re.findall(r"<tr([^>]*)>(.*?)</tr>", head, re.S)
        ],
        "row": [cell_attrs(attrs) for attrs in re.findall(r"<td([^>]*)>", body)],
        "foot": [
            cell_attrs(attrs)
            for attrs in re.findall(r"<tr([^>]*)>", foot)
            + re.findall(r"<td([^>]*)>", foot)
        ],
    }


START = "main__group-start"
NAME = cell("funds-table__name")
# the three header rows: 13 columns under their groups, the label row its own hook
HEAD = [
    [
        cell(),
        cell("funds-table__name", rest=' rowspan="2"'),
        cell(START, rest=' rowspan="2" colspan="2"'),
        cell(START, rest=' colspan="2"'),
        cell(START, rest=' colspan="4"'),
        cell(START, rest=' rowspan="2" colspan="2"'),
        cell(START, rest=' colspan="2" rowspan="2"'),
    ],
    [cell(), *[cell(START, rest=' colspan="2"')] * 2, cell(rest=' colspan="2"')],
    [
        cell("funds-table__labels"),
        NAME,
        *[cell(START), cell()] * 3,
        cell(),
        cell(),
        *[cell(START), cell()] * 2,
    ],
]

EMPTY = cell("main__figure", rest=' data-cell="empty"')
SHOWN = cell("main__figure", rest=' data-cell=""')
GAIN = cell("main__figure", rest=' data-sign="gain" data-cell=""')
EMPTY_START = cell("main__figure", START, rest=' data-cell="empty"')
SHOWN_START = cell("main__figure", START, rest=' data-cell=""')
GAIN_START = cell("main__figure", START, rest=' data-sign="gain" data-cell=""')
LOSS_START = cell("main__figure", START, rest=' data-sign="loss" data-cell=""')
DATE_START = cell("main__date", START)


def _bought_sold_and_worth():
    """Bought 1 200,00 for 3,00 of fees, 300,00 sold for 4,00, worth 1 200,00."""
    fund = SavingTypeFactory(title="Fund")
    buy(fund, 100000, fee=100, when=date(1998, 1, 1))
    buy(fund, 20000, fee=200)
    sell(fund, 30000, fee=400)
    worth(fund, 120000)


PAID = ["1.000,00", "1,00", "200,00", "2,00", "1.200,00", "3,00", "300,00", "4,00"]
PROFIT = ["1.200,00", "297,00", "24,8%"]
PENSION_PAID = [NOTHING, NOTHING, "6,60", NOTHING, "6,60", NOTHING, NOTHING, NOTHING]


# each table's heads, its row and its total; the name column headed by what it lists
@pytest.mark.parametrize(
    "panel, seed, name, rows",
    [
        pytest.param(
            "savings",
            _bought_sold_and_worth,
            "Fondas",
            [["Fund", *PAID, "1999-12-31", *PROFIT], ["Viso", *PAID, *PROFIT]],
            id="funds",
        ),
        pytest.param(
            "pensions",
            lambda: PensionFactory(
                price=660, fee=0, pension_type=PensionTypeFactory(title="Pensija A")
            ),
            "Pensijų fondas",
            [
                ["Pensija A", *PENSION_PAID, *[NOTHING] * 4],
                # no row shows a profit: the total's percent is blank
                ["Viso", *PENSION_PAID, NOTHING, NOTHING, ""],
            ],
            id="pensions",
        ),
    ],
)
def test_funds_and_pensions_tables_draw_each_column(
    client_logged, main_user, panel, seed, name, rows
):
    with quiet_build(main_user):
        seed()

    assert cell_texts(funds_table(client_logged, panel)) == [
        [
            "",
            "1999 pradžioje",
            "1999",
            "Viso",
            "Rinkos vertė",
            "Pelnas/Nuostolis",
        ],
        ["Pervesta", "Pervesta", "Parduota"],
        [name, *["Suma", "Mokesčiai"] * 4, "Data", "Suma", "Suma", "%"],
        *rows,
    ]


# the profit in two decimals and its percent in one (Q44.1), row and total, signed; a
# percent that reads 0 (an even fund, one rounding to 0, no cost) the empty mark
@pytest.mark.parametrize(
    "bought, worth_of, profit",
    [
        pytest.param(100000, 101500, [(GAIN_START, "15,00"), (GAIN, "1,5%")], id="1.5"),
        pytest.param(
            1000000, 1000400, [(GAIN_START, "4,00"), (EMPTY, NOTHING)], id="0.04"
        ),
        pytest.param(
            1000000, 999960, [(LOSS_START, "-0,40"), (EMPTY, NOTHING)], id="rounded"
        ),
        pytest.param(
            0, 50000, [(GAIN_START, "500,00"), (EMPTY, NOTHING)], id="no-cost"
        ),
        pytest.param(
            100000, 100000, [(EMPTY_START, NOTHING), (EMPTY, NOTHING)], id="even"
        ),
    ],
)
def test_a_profit_and_its_percent_read_signed_shown_or_empty(
    client_logged, main_user, bought, worth_of, profit
):
    with quiet_build(main_user):
        _fund(bought, worth_of)()

    table = funds_table(client_logged)

    assert {
        "row": row_tags(table, "Fund")[-2:],
        "total": total_tags(table)[-2:],
    } == dict.fromkeys(("row", "total"), profit)


def test_funds_tables_cells_carry_their_attributes(client_logged, main_user):
    # bought in the year, each fund worth more than it cost; the pension has no worth;
    # two funds, so a state drawn on the first row only fails
    with quiet_build(main_user):
        for title in ("Fund A", "Fund B"):
            fund = SavingTypeFactory(title=title)
            buy(fund, 100000)
            worth(fund, 130000)
        PensionFactory(price=60000, fee=0)

    content = _fondai(client_logged)
    shapes = [_shape(panel_table(content, panel)) for panel in ("savings", "pensions")]

    # start, its fee; the year, its fee; the total in, its fee, sold, its fee
    paid = [EMPTY_START, EMPTY, SHOWN_START, EMPTY, SHOWN_START, EMPTY, EMPTY, EMPTY]
    assert shapes == [
        {
            "head": HEAD,
            "row": [NAME, *paid, DATE_START, SHOWN, GAIN_START, GAIN] * 2,
            "foot": [
                cell("main__total"),
                NAME,
                *paid,
                cell("main__figure", START, rest=' colspan="2" data-cell=""'),
                GAIN_START,
                GAIN,
            ],
        },
        {
            "head": HEAD,
            "row": [
                NAME,
                *paid,
                cell("main__date", START, rest=' data-cell="empty"'),
                EMPTY,
                EMPTY_START,
                EMPTY,
            ],
            "foot": [
                cell("main__total"),
                NAME,
                *paid,
                cell("main__figure", START, rest=' colspan="2" data-cell="empty"'),
                EMPTY_START,
                EMPTY,
            ],
        },
    ]


def _funds_closed_every_other(i, kind):
    if i % 2:
        closed_fund_with_a_sell(f"Fund {i}", 100000, 60000, 1999, kind=kind)
    else:
        fund_with_a_sell(f"Fund {i}", 100000, 60000, kind=kind)
    PensionFactory(pension_type=PensionTypeFactory(title=f"P {i}"))


def _switches(i, kind):
    a = fund_with_a_sell(f"A {i}", 100000, 60000, kind=kind)
    b = SavingTypeFactory(title=f"B {i}", type=kind)
    SavingChangeFactory(
        from_account=a, to_account=b, price=1000, fee=0, date=date(1999, 7, 1)
    )


def _a_stale_fund(i, kind):
    stale_fund(f"Fund {i}", kind)


# 2 items against 4: a switch makes two funds, so its counts are of 4 and 8
@pytest.mark.parametrize(
    "build, counts",
    [
        pytest.param(_funds_closed_every_other, (2, 4), id="closed"),
        pytest.param(_switches, (4, 8), id="switches"),
        pytest.param(_a_stale_fund, (2, 4), id="stale"),
    ],
)
@pytest.mark.parametrize("kind", ["funds", "pensions"])
def test_funds_tab_queries_do_not_grow(client_logged, main_user, build, counts, kind):
    queries = [
        view_queries(client_logged, main_user, FUNDS_TAB, lambda i: build(i, kind), n)
        for n in counts
    ]

    assert queries[0] == queries[1]


def _source_closed_before_the_year():
    """B's total keeps the base A switched into it before A closed: 100,00 on 1 300,00."""
    a = SavingTypeFactory(title="A", closed=1998)
    b = SavingTypeFactory(title="B")
    buy(a, 100000, when=date(1998, 1, 1))
    SavingChangeFactory(
        from_account=a, to_account=b, price=130000, fee=0, date=date(1998, 6, 1)
    )
    worth(b, 140000)


def _switched_through_a_closed_fund():
    a = SavingTypeFactory(title="A")
    b = SavingTypeFactory(title="B", closed=1998)
    c = SavingTypeFactory(title="C")
    buy(a, 100000, when=date(1998, 1, 1))
    for source, target in ((a, b), (b, c)):
        SavingChangeFactory(
            from_account=source,
            to_account=target,
            price=50000,
            fee=0,
            date=date(1998, 6, 1),
        )
    worth(a, 50000)
    worth(c, 60000)


def _gain_passed_on_by_a_closed_fund():
    a = SavingTypeFactory(title="A", closed=1998)
    b = SavingTypeFactory(title="B")
    c = SavingTypeFactory(title="C")
    buy(c, 100000, when=date(1998, 1, 1))
    for source, target, price in ((c, a, 40000), (a, b, 50000)):
        SavingChangeFactory(
            from_account=source,
            to_account=target,
            price=price,
            fee=0,
            date=date(1998, 6, 1),
        )
    worth(c, 70000)
    worth(b, 55000)


def _one_fund_shown_one_not(kind):
    """A worth 1 100,00 on 1 000,00; B bought for 500,00, 100,00 sold, never worth."""
    a = SavingTypeFactory(title="A", type=kind)
    b = SavingTypeFactory(title="B", type=kind)
    buy(a, 100000)
    worth(a, 110000)
    buy(b, 50000)
    sell(b, 10000)


def _pension_beside_a_funds_switch():
    switch_a_into_b(a_zeroed=True)
    PensionFactory(price=100000, fee=0)
    PensionWorthFactory(price=130000)


@pytest.mark.parametrize(
    "seed, panel, total",
    [
        *(
            pytest.param(
                partial(switch_a_into_b, kind=kind, **switch),
                panel,
                total,
                id=f"{year}-{kind}",
            )
            for panel, kind in (
                ("savings", "funds"),
                ("pensions", "pensions"),
                ("savings", "shares"),
            )
            for year, switch, total in (
                ("1999", {"a_zeroed": True}, ("2.300,00", "100,00", "7,7%")),
                # a switch in the year after the check counts nothing in 1999
                (
                    "2000",
                    {"checked": date(1999, 12, 31), "on": date(2000, 6, 1)},
                    ("1.000,00", "300,00", "30,0%"),
                ),
            )
        ),
        pytest.param(
            _switched_through_a_closed_fund,
            "savings",
            ("1.500,00", "100,00", "10,0%"),
            id="through-closed",
        ),
        pytest.param(
            _gain_passed_on_by_a_closed_fund,
            "savings",
            ("1.500,00", "150,00", "15,0%"),
            id="gain-passed-on",
        ),
        pytest.param(
            _source_closed_before_the_year,
            "savings",
            ("1.300,00", "100,00", "7,7%"),
            id="closed-source",
        ),
        # a switch between funds counts nothing in the Pensijos table
        pytest.param(
            _pension_beside_a_funds_switch,
            "pensions",
            ("1.000,00", "300,00", "30,0%"),
            id="pensions-beside-a-funds-switch",
        ),
        # A switched out after its worth: the worth is stale, and B's base keeps it
        pytest.param(
            switch_a_into_b,
            "savings",
            ("2.300,00", "100,00", "7,7%"),
            id="1999-funds-stale",
        ),
        # every row's money in, the profit only of the row that shows one
        *(
            pytest.param(
                partial(_one_fund_shown_one_not, kind),
                panel,
                ("1.500,00", "100,00", "10,0%"),
                id=f"shown-{kind}",
            )
            for panel, kind in KINDS
        ),
    ],
)
def test_the_total_counts_the_money_in_once(
    client_logged, main_user, seed, panel, total
):
    with quiet_build(main_user):
        seed()

    cells = total_cells(funds_table(client_logged, panel))

    # the total in, then the profit and its percent on that base
    assert (cells[5], *cells[-2:]) == total
