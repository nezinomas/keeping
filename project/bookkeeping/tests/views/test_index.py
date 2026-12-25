import re
from datetime import date

import pytest
import time_machine

from ....accounts.models import AccountBalance
from ....accounts.tests.factories import AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import (
    MONTH_NAMES,
    count_queries,
    flat_figure_cells,
    hook,
    hooks_of,
    select_year,
    split_class,
    tab_fragment,
)
from ....debts.tests.factories import (
    BorrowFactory,
    BorrowReturnFactory,
    LendFactory,
    LendReturnFactory,
)
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.models import Income
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....pensions.tests.factories import PensionFactory, PensionTypeFactory
from ....plans.tests.factories import IncomePlanFactory
from ....savings.models import SavingType
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ...tabs import INDEX_TABS
from ...views import TabBalance, TabCharts, TabOverview
from ..factories import AccountWorthFactory, PensionWorthFactory
from ..helper import (
    BOXED_TABLE,
    FIGURE,
    FUNDS_SENTENCE,
    GROUP_FIGURE,
    MATCHES,
    PANEL_TITLE,
    QUIET,
    REFRESH_URL,
    cell,
    cell_attrs,
    cell_texts,
    check_lines,
    panel_of,
    panel_table,
    panels_titled,
    quiet_build,
    quiet_syncs,
    rendered_on,
    row_cells,
    script_json,
    tab_cards,
    total_cells,
)
from ..signals.helpers import buy, sell, worth, worth_date

pytestmark = pytest.mark.django_db

# a Cash-flow check cell's attributes after its figure hook
CASH_FLOW_CELL = rf'<td{FIGURE}([^>]*data-check="[^"]*")>'


# an attribute's name, then its value double-, single- or unquoted, or none
ATTRIBUTE = re.compile(
    r"""([^\s"'=<>/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?"""
)


def _attributes(attrs):
    """An element's attributes by name, a valueless one's value "": their order is
    not behaviour."""
    return {
        name: double or single or bare
        for name, double, single, bare in ATTRIBUTE.findall(attrs)
    }


def _figure_cell(**attrs):
    """A figure cell's opening tag holding `attrs` (data_cell for data-cell) and no
    other attribute beside its class, in any order."""
    names = [name.replace("_", "-") for name in attrs]
    held = "".join(
        rf'(?=[^>]*\s{name}="{value}")' for name, value in zip(names, attrs.values())
    )
    return rf"<td{FIGURE}{held}(?![^>]*\s(?!(?:{'|'.join(names)})=)[\w-]+=)[^>]*>"


def _add_items(first, last, year):
    """A row of each kind the tabs read but a Fund switch, each of its own owner; the
    entries in a month of their own, the worths at the year's end."""
    for i in range(first, last):
        on = date(year, i + 1, 1)
        income_type = IncomeTypeFactory(title=f"Type {i}")
        account = AccountFactory(title=f"Account {i}")
        IncomeFactory(date=on, income_type=income_type, account=account)
        IncomePlanFactory(year=year, month=i + 1, income_type=income_type)
        AccountWorthFactory(account=account, date=worth_date(year=year))
        ExpenseFactory(date=on, expense_type=ExpenseTypeFactory(title=f"Type {i}"))
        for kind in SavingType.Types.values:
            fund = SavingTypeFactory(title=f"Type {kind} {i}", type=kind)
            buy(fund, 150, fee=5, when=on)
            sell(fund, 50, when=on)
            worth(fund, 90, year=year)
        pension = PensionTypeFactory(title=f"Type {i}")
        PensionFactory(date=on, pension_type=pension)
        PensionWorthFactory(pension_type=pension, date=worth_date(year=year))
        BorrowReturnFactory(date=on, debt=BorrowFactory(date=on, name=f"Name {i}"))
        LendReturnFactory(date=on, debt=LendFactory(date=on, name=f"Name {i}"))


# Balansas' cap holds its one read of the accounts, the Cash-flow check's other side
QUERY_CAPS = {"overview": 30, "funds": 11, "balance": 16, "charts": 8}


def _queries_after(client, user, first, last):
    """The queries each tab runs once rows `first` to `last` are added."""
    with quiet_build(user):
        _add_items(first, last, user.year)
    return {
        tab.name: count_queries(lambda url=tab.url: client.get(url))
        for tab in INDEX_TABS
    }


# built once: no tab's GET writes what the next tab reads
@pytest.fixture(name="tab_queries", scope="module")
def fixture_tab_queries(django_db_setup, draw_once):
    # the items in the year the tabs draw: the six months before the day, which
    # Be pajamų reads
    with (
        time_machine.travel("1999-07-15", tick=False),
        draw_once(date(1999, 1, 1), year=1999) as (user, client),
    ):
        return _queries_after(client, user, 0, 2), _queries_after(client, user, 2, 6)


# six items cost the queries two do, at most the tab's cap
@pytest.mark.parametrize("tab", INDEX_TABS, ids=lambda tab: tab.name)
def test_an_index_tabs_query_count_is_bounded(tab_queries, tab):
    two, six = (queries[tab.name] for queries in tab_queries)

    assert (six, six <= QUERY_CAPS[tab.name]) == (two, True)


def test_overview_reads_the_accounts_balances_for_no_card_or_table_of_its_own(
    client_logged,
):
    reads = count_queries(
        lambda: client_logged.get(INDEX_TABS["overview"].url),
        containing='FROM "accounts_accountbalance"',
    )

    # the Year strip's and the forecast's start, the Account balances table; the wealth
    # Cards and Be pajamų take its total
    assert reads == 3


def _seed_the_tabs_year(user):
    with quiet_build(user):
        cash = AccountFactory(title="Cash")
        january = date(1999, 1, 1)
        BorrowFactory(date=january, price=7000, account=cash)
        LendFactory(date=january, price=9000, account=cash)
        fund = SavingTypeFactory(title="Fund A")
        SavingFactory(date=january, price=150, saving_type=fund, account=cash)
        PensionFactory(
            date=january, price=100, pension_type=PensionTypeFactory(title="Pension A")
        )
        ExpenseFactory(date=january, price=100, account=cash)
        IncomeFactory(date=january, price=600, account=cash)
        # the next year's money and fund differ: a figure read for the wrong year shows
        IncomeFactory(date=date(2000, 1, 1), price=5000, account=cash)
        worth(fund, 500, year=2000)


@pytest.fixture(name="tab_contents", scope="module")
def fixture_tab_contents(django_db_setup, draw_once):
    # the year every tab reads, and the titles and heads below name
    with draw_once(date(1999, 1, 1), year=1999) as (user, client):
        _seed_the_tabs_year(user)
        return {
            tab.name: flat_figure_cells(tab_fragment(client, tab.url))
            for tab in INDEX_TABS
        }


CARD = (
    rf"<div {hook('trend-card__label')}>{{label}}</div>\s*"
    rf"<div {hook('trend-card__value')}[^>]*><span {hook('trend-card__figure')}[^>]*>"
    r"{figure}<"
)
EMPTY_CARD = (
    rf"<div {hook('trend-card__label')}>{{label}}</div>\s*"
    rf"<div (?={hook('trend-card__value')})(?={hook('trend-card__value--empty')})"
    r'class="[^"]*">'
)
FIGURES = {
    "accounts": r"<span[^>]*>Cash</span>",
    "accounts_total": _figure_cell(data_cell="", data_check="match"),
    # start, end and balance of the year: 6,00 - 1,00 - 1,50 + 70,00 - 90,00; in its own
    # Panel, as a finished year's Forecast draws the same three
    "year_strip": (
        r"1999 metai</h2>(?:(?!</section>)[\s\S])*?"
        rf'<tr>\s*<td{FIGURE} data-cell="empty">{NOTHING}</td>\s*'
        rf'<td{FIGURE} data-cell="">-16,50</td>\s*'
        rf'<td{FIGURE} (?=[^>]*data-cell="")(?=[^>]*data-sign="loss")[^>]*>-16,50</td>'
    ),
    "no_incomes": rf'<td>Pinigai, €</td>\s*<td{FIGURE} data-cell="">-16,50</td>',
    "money": CARD.format(label="Pinigai", figure="-17"),
    "wealth": CARD.format(label="Turtas", figure="-17"),
    # 6,00 in and 1,00 out over the twelve months of a year that is over
    "average_incomes": CARD.format(label="Vidutinės pajamos", figure="1"),
    "average_expenses": CARD.format(label="Vidutinės išlaidos", figure="0"),
    # its rows: test_overview_draws_the_debts_it_holds
    "debts": rf"<h2 {hook('panel__title')}>Skolos</h2>",
    # 1,50 of savings, in whole euros, over 6,00 of incomes, the 25,0% its note
    "saved_share": (
        CARD.format(label="Pajamų dalis pervedama taupymui", figure="2")
        + rf"[^\n]*\s*<div {hook('trend-card__note')}>25,0%</div>"
    ),
    # no fund has a worth in 1999, so no profit
    "fund_profit": EMPTY_CARD.format(label="Fondų pelnas"),
    "pension_profit": EMPTY_CARD.format(label="Pensijų pelnas"),
    # nothing before the year, then the year's transfer
    "funds": (
        rf"<td[^>]*>Fund A</td>\s*<td[^>]*>{NOTHING}</td>\s*<td[^>]*>{NOTHING}</td>\s*"
        rf'<td{GROUP_FIGURE} data-cell="">1,50</td>'
    ),
    "pensions": (
        rf"<td[^>]*>Pension A</td>\s*<td[^>]*>{NOTHING}</td>\s*<td[^>]*>{NOTHING}</td>\s*"
        rf'<td{GROUP_FIGURE} data-cell="">1,00</td>'
    ),
    "year_heads": r"<th>1999</th>",
    # January's balance, after its incomes and expenses; the total row holds it too
    "month_balance": (
        r"<td>Sausis</td>(?:\s*<td[^>]*>[^<]*</td>){2}\s*"
        + _figure_cell(data_sign="gain", data_cell="")
        + "5,00</td>"
    ),
    "year_end": _figure_cell(data_sign=r"\w+", data_cell="", data_check="match"),
    # January's expense in its type's column; the month balance's January reads 6,00
    "expenses_by_type": rf'<td>Sausis</td>\s*<td{FIGURE} data-cell="">1,00</td>',
}


def _lend(**dated):
    LendReturnFactory(debt=LendFactory(price=9000, **dated), price=3000, **dated)


def _lend_all_back():
    LendReturnFactory(debt=LendFactory(price=9000), price=9000)


def _borrow(**dated):
    BorrowReturnFactory(debt=BorrowFactory(price=7000, **dated), price=2000, **dated)


DEBTS_HEAD = ("", "Suma", "Grąžinta", "Liko")
GRID_COLUMN = rf"<div {hook('overview-grid__column')}>"
TWO_COLUMN_GRID = rf"<div {hook('overview-grid--two')}>"
LENT = ("Paskolinta", "90,00", "30,00", "60,00")
BORROWED = ("Pasiskolinta", "70,00", "20,00", "50,00")
ROWS = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S)


def _balance_table(content):
    """The Month balance table."""
    return panel_table(content, "table-balance")


def _no_incomes_months(content):
    """How many months the No-incomes panel says the money lasts."""
    return cell_texts(*panels_titled(content, "Be pajamų"))[2][1]


def _expenses_by_type_average(content):
    """The Expenses-by-type table's average of every type."""
    return _expenses_by_type_average_row(content)[-1]


def _expenses_by_type_average_row(content):
    """The Expenses-by-type table's average row: its label, each type's, all types'."""
    return cell_texts(panels_titled(content, "Išlaidų statistika")[0])[-2]


def _debts_tables(content):
    """Each Skolos Panel's header row, then its rows, (title, Suma, Grąžinta, Liko)."""
    return [
        [tuple(row) for row in cell_texts(panel)]
        for panel in panels_titled(content, "Skolos")
    ]


def _overview_with(client, user, debts):
    with quiet_build(user):
        for debt in debts:
            debt()
    return tab_fragment(client, INDEX_TABS["overview"].url)


def _grid_columns(content):
    """The Overview grid's columns, then its two-column hooks."""
    return (
        len(re.findall(GRID_COLUMN, content)),
        len(re.findall(TWO_COLUMN_GRID, content)),
    )


DEBTS = {
    # a closed debt is not in the Debts table
    "both": [_borrow, _lend, lambda: BorrowFactory(price=99900, closed=True)],
    "lend-only": [_lend],
    "lend-all-back": [_lend_all_back],
    "none": [],
}


# a Skolos row per kind of debt; the debts column only with a debt
@pytest.mark.parametrize(
    "debts, read, expected",
    [
        pytest.param(
            "both", _debts_tables, [[DEBTS_HEAD, LENT, BORROWED]], id="both-rows"
        ),
        pytest.param("lend-only", _debts_tables, [[DEBTS_HEAD, LENT]], id="lend-rows"),
        pytest.param(
            "lend-all-back",
            _debts_tables,
            [[DEBTS_HEAD, ("Paskolinta", "90,00", "90,00", NOTHING)]],
            id="lend-all-back-rows",
        ),
        pytest.param("none", _debts_tables, [], id="none-rows"),
        pytest.param("both", _grid_columns, (3, 0), id="both-column"),
        pytest.param("lend-only", _grid_columns, (3, 0), id="lend-column"),
        pytest.param("none", _grid_columns, (2, 1), id="none-column"),
    ],
)
def test_overview_draws_the_debts_it_holds(
    client_logged, main_user, debts, read, expected
):
    content = _overview_with(client_logged, main_user, DEBTS[debts])

    assert read(content) == expected


def test_overview_draws_each_year_table_in_a_panel_of_its_own(client_logged, main_user):
    select_year(main_user, 2002)

    content = tab_fragment(client_logged, INDEX_TABS["overview"].url)
    panels = [
        (
            title,
            # a fold or a fetch would mark the Panel's section, title or body
            re.findall(
                r"(?<![\w:.-])(x-[\w.:-]+|hx-[\w:-]+|@[\w.:-]+|:[\w.-]+|id)=", section
            ),
            cell_texts(section),
        )
        for section, title in re.findall(
            rf"(<section\b[^>]*>\s*<h2 {hook('panel__title')}>(.*?)</h2>.*?</section>)",
            content,
            re.S,
        )
        if "2002 metai" in title or "Prognozė" in title
    ]
    heads = ["2002 pradžioje", "2002 pabaigoje", "Balansas"]

    # an empty journal: three empty marks under each title; the forecast comes with the
    # tab, unfolded; their skin: test_index_tables_wear_only_the_skins_classes
    assert panels == [
        ("2002 metai", [], [heads, [NOTHING] * 3]),
        ("Prognozė", [], [heads, [NOTHING] * 3]),
    ]


LEGACY_CLASSES = (
    "left-thick-border",
    "right-thick-border",
    "long-price-col",
    "no-right-border",
    "text-nowrap",
    "no-hover",
    "year-expenses",
    "no-categories",
    "right-thin-border",
    "left-thin-border",
    "title-col",
    "funds-title-col-min-width",
)


def _table_hooks(content):
    return [
        hooks_of(classes, "main", "striped", "hover")
        for classes in re.findall(BOXED_TABLE, content)
    ]


def _non_figures(content):
    """The cells past the name that hold no word, or any that reads as a figure (the
    Year strip's first cell is a figure), without a figure's hook; a word is a label."""
    return [
        cell_attrs(cell)
        for row in ROWS.findall(content)
        for at, (cell, text) in enumerate(re.findall(r"<td([^>]*)>([^<]*)", row))
        if "main__figure" not in cell_attrs(cell)[0]
        and (at and not re.search(r"[^\W\d_]", text) or re.fullmatch(r"[-\d.,]+", text))
    ]


PAPER_TABLE = ("hover", "main", "striped")


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda content: re.findall(PANEL_TITLE, content),
            {
                "overview": ["Sąskaitos", "1999 metai", "Prognozė"]
                + ["Be pajamų", "Skolos"],
                "funds": ["Fondai", "Pensijos"],
                "balance": ["Balansas", "Išlaidų statistika"],
            },
            id="panels",
        ),
        pytest.param(
            _table_hooks,
            {
                "overview": [PAPER_TABLE] * 5,
                "funds": [PAPER_TABLE] * 2,
                "balance": [PAPER_TABLE] * 2,
            },
            id="paper-tables",
        ),
        # Balansas: each table's average and total rows
        pytest.param(
            lambda content: len(re.findall(rf"<tr {hook('main__total')}>", content)),
            {"overview": 1, "funds": 2, "balance": 4},
            id="total-rows",
        ),
        # Fund A and the pension: no worth, so no check date
        pytest.param(
            _non_figures,
            {
                "overview": [],
                "funds": [
                    cell("main__date", "main__group-start", rest=' data-cell="empty"')
                ]
                * 2,
                "balance": [],
            },
            id="non-figure-cells",
        ),
        pytest.param(
            lambda content: re.findall(
                rf'class="[^"]*\b({"|".join(LEGACY_CLASSES)})\b', content
            ),
            {"overview": [], "funds": [], "balance": []},
            id="legacy-classes",
        ),
    ],
)
def test_index_tables_wear_only_the_skins_classes(tab_contents, read, expected):
    assert {tab: read(tab_contents[tab]) for tab in expected} == expected


def test_expenses_by_type_head_cuts_a_long_type_with_its_tip_in_full(
    client_logged, main_user
):
    select_year(main_user, 1999)
    for title in ("Maistas", "Laisvalaikis"):
        expense_type = ExpenseTypeFactory(title=title)
        ExpenseFactory(
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(parent=expense_type),
            date=date(1999, 1, 1),
        )

    content = tab_fragment(client_logged, INDEX_TABS["balance"].url)
    head = [
        (hooks, _attributes(rest), text)
        for panel in panels_titled(content, "Išlaidų statistika")
        for attrs, text in re.findall(
            r"<th><span\b([^>]*)>([^<]*)</span></th>", panel.partition("</thead>")[0]
        )
        for hooks, rest in [split_class(attrs, "tip", "bottom")]
    ]

    # cut to eight with its ellipsis, a short one whole; the tooltip reads it in
    # full (Q57); its attributes in any order
    assert head == [
        (
            ("bottom", "tip"),
            {
                "tabindex": "0",
                "data-tip": title,
                "aria-description": title,
            },
            shown,
        )
        for title, shown in (("Laisvalaikis", "Laisval…"), ("Maistas", "Maistas"))
    ]


def _seed_food_and_rent():
    food, rent = (ExpenseTypeFactory(title=title) for title in ("Food", "Rent"))
    for expense_type, price, month in (
        (food, 20000, 1),
        (rent, 40000, 1),
        (rent, 70000, 2),
        (rent, 90000, 3),
    ):
        ExpenseFactory(
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(parent=expense_type),
            price=price,
            date=date(1999, month, 1),
        )


def _label(text):
    return ((), {}, text)


def _figure(text, state=""):
    return (("main__figure",), {"data-cell": state}, text)


_NONE = _figure(NOTHING, "empty")


@pytest.mark.parametrize(
    "seed, expect",
    [
        # Food, Rent, then the total; February's clock draws March, counted in Viso
        pytest.param(
            _seed_food_and_rent,
            (
                [
                    [
                        _label(MONTH_NAMES[0]),
                        _figure("200,00"),
                        _figure("400,00"),
                        _figure("600,00"),
                    ],
                    [
                        _label(MONTH_NAMES[1]),
                        _NONE,
                        _figure("700,00"),
                        _figure("700,00"),
                    ],
                    [
                        _label(MONTH_NAMES[2]),
                        _NONE,
                        _figure("900,00"),
                        _figure("900,00"),
                    ],
                    *(
                        [_label(month), _NONE, _NONE, _NONE]
                        for month in MONTH_NAMES[3:]
                    ),
                ],
                _label("Vidurkis"),
                [_figure("")[:2]] * 3,
                [
                    _label("Viso"),
                    _figure("200,00"),
                    _figure("2.000,00"),
                    _figure("2.200,00"),
                ],
            ),
            id="food-and-rent",
        ),
        # a user with no expense types: each Total cell draws the empty mark (Q05.3)
        pytest.param(
            lambda: None,
            (
                [[_label(month), _NONE] for month in MONTH_NAMES],
                _label("Vidurkis"),
                [_NONE[:2]],
                [_label("Viso"), _NONE],
            ),
            id="no-expense-types",
        ),
    ],
)
def test_expenses_by_type_table_draws_each_cell(client_logged, main_user, seed, expect):
    select_year(main_user, 1999)
    with quiet_build(main_user):
        seed()

    with time_machine.travel("1999-02-15", tick=False):
        content = flat_figure_cells(
            tab_fragment(client_logged, INDEX_TABS["balance"].url)
        )
    (panel,) = panels_titled(content, "Išlaidų statistika")
    rows = [
        [
            (hooks, _attributes(rest), text)
            for attrs, text in re.findall(r"<td\b([^>]*)>([^<]*)</td>", row)
            for hooks, rest in [split_class(attrs, "main__figure")]
        ]
        for row in ROWS.findall(panel.partition("</thead>")[2])
    ]

    # the average's figures are another test's:
    # test_an_index_tab_averages_over_the_months_its_views_today_reached
    *months, (average_label, *average), total = rows
    assert (months, average_label, [cell[:2] for cell in average], total) == expect


def _accounts_and_debts(content):
    return (panel_table(content, "accounts"), *panels_titled(content, "Skolos"))


def _states(table):
    """Each row's figure cells, "text:state", the rows holding none left out."""
    rows = [
        [
            f"{text}:{state}"
            for attrs, text in re.findall(rf"<td{FIGURE}([^>]*)>([^<]*)</td>", row)
            for state in re.findall(r'data-cell="(\w*)"', attrs) or ["no state"]
        ]
        for row in ROWS.findall(table)
    ]
    return [row for row in rows if row]


ZERO = f"{NOTHING}:empty"


# a zero is "empty", every other figure ""
@pytest.mark.parametrize(
    "tab, tables, rows",
    [
        # Cash, never counted, then the total; what is lent, what is borrowed
        pytest.param(
            "overview",
            _accounts_and_debts,
            [
                [
                    [ZERO, "76,00:", "92,50:", "-16,50:", ZERO, ZERO],
                    [ZERO, "76,00:", "92,50:", "-16,50:", ZERO, ZERO],
                ],
                [["90,00:", ZERO, "90,00:"], ["70,00:", ZERO, "70,00:"]],
            ],
            id="overview",
        ),
        # January, the months after it, the average, its Balance blank, and the total
        pytest.param(
            "balance",
            lambda content: re.findall(r"<table\b.*?</table>", content, re.S),
            [
                [
                    ["6,00:", "1,00:", "5,00:", "1,50:", ZERO]
                    + ["70,00:", ZERO, "90,00:", ZERO, "-16,50:"],
                    *[[*[ZERO] * 9, "-16,50:"]] * 11,
                    ["0,50:", "0,08:", ":empty", "0,13:", ZERO]
                    + ["5,83:", ZERO, "7,50:", ZERO],
                    ["6,00:", "1,00:", "5,00:", "1,50:", ZERO]
                    + ["70,00:", ZERO, "90,00:", ZERO, "-16,50:"],
                ],
                [["1,00:"] * 2, *[[ZERO] * 2] * 11, ["0,08:"] * 2, ["1,00:"] * 2],
            ],
            id="balance",
        ),
    ],
)
def test_index_tables_money_cells_carry_their_cell_state(
    tab_contents, tab, tables, rows
):
    assert [_states(table) for table in tables(tab_contents[tab])] == rows


def test_each_index_figure_is_drawn_on_exactly_one_tab(tab_contents):
    found = {
        name: {
            tab: count
            for tab, content in tab_contents.items()
            if (count := len(re.findall(figure, content)))
        }
        for name, figure in FIGURES.items()
    }

    assert found == {
        "accounts": {"overview": 1},
        "accounts_total": {"overview": 1},
        "year_strip": {"overview": 1},
        "no_incomes": {"overview": 1},
        "money": {"overview": 1},
        "wealth": {"overview": 1},
        "average_incomes": {"overview": 1},
        "average_expenses": {"overview": 1},
        "debts": {"overview": 1},
        "saved_share": {"funds": 1},
        "fund_profit": {"funds": 1},
        "pension_profit": {"funds": 1},
        "funds": {"funds": 1},
        "pensions": {"funds": 1},
        "year_heads": {"balance": 2},
        "month_balance": {"balance": 1},
        "year_end": {"balance": 1},
        "expenses_by_type": {"balance": 1},
    }


@pytest.mark.parametrize("tab", INDEX_TABS, ids=lambda tab: tab.name)
def test_no_index_tab_draws_a_fetching_button(tab_contents, client_logged, tab):
    drawn = {
        "every Panel": tab_contents[tab.name],
        "a journal with no rows": tab_fragment(client_logged, tab.url),
    }

    assert {
        case: re.findall(r"<button\b[^>]*\bhx-get=[^>]*>", content)
        for case, content in drawn.items()
    } == {"every Panel": [], "a journal with no rows": []}


def test_only_the_charts_tab_draws_each_chart_with_its_data(tab_contents):
    # the id stays on the chart's own box, where its redraw looks it up
    charts = {
        tab: found
        for tab, content in tab_contents.items()
        if (
            found := re.findall(PANEL_TITLE + r'<div id="([^"]*)"></div>', content)
            + re.findall(r'<script id="([\w-]+-data)"', content)
        )
    }

    assert charts == {
        "charts": [
            ("Išlaidos pagal rūšis", "chart-expenses-container"),
            ("Balansas per mėnesį", "chart-balance-container"),
            ("Pajamos ir išlaidos", "chart-incomes-expenses-container"),
            "chart-expenses-data",
            "month-charts-data",
        ]
    }


@time_machine.travel("1999-02-15")
def test_view_index_draws_the_sum_spent_in_the_expenses_chart_data(
    client_logged, main_user
):
    select_year(main_user, 1999)
    ExpenseFactory(date=date(1999, 1, 1), price=100)

    content = tab_fragment(client_logged, INDEX_TABS["charts"].url)

    assert [point["y"] for point in script_json(content, "chart-expenses-data")] == [
        100
    ]


# 600,00 spent in January: 150 a month over four, 100 over the last six, 50 over a
# year that is over; the accounts' -600,00 at 100 a month reads -6,0 months
@pytest.mark.parametrize(
    ("view_class", "read", "today", "later", "average"),
    [
        (
            TabOverview,
            lambda content: tab_cards(content)[3][1],
            date(1999, 4, 10),
            (),
            "150",
        ),
        (TabOverview, _no_incomes_months, date(1999, 4, 10), (), "-6,0"),
        # 5 August: the six are February to July, July's 900,00 alone; -1.500,00 at 150
        (
            TabOverview,
            _no_incomes_months,
            date(1999, 8, 5),
            (date(1999, 7, 1),),
            "-10,0",
        ),
        (
            TabCharts,
            lambda content: script_json(content, "month-charts-data")[
                "expenses_average"
            ],
            date(1999, 4, 10),
            (),
            15000,
        ),
        (
            TabBalance,
            lambda content: cell_texts(_balance_table(content))[-2][2],
            date(1999, 4, 10),
            (),
            "150,00",
        ),
        (TabBalance, _expenses_by_type_average, date(2000, 6, 1), (), "50,00"),
        # another type's 900,00 in March is drawn, after today's February: in no
        # average, its own or the row's
        (
            TabBalance,
            _expenses_by_type_average_row,
            date(1999, 2, 15),
            (date(1999, 3, 1),),
            ["Vidurkis", "300,00", NOTHING, "300,00"],
        ),
    ],
    ids=[
        "card-of-4-months",
        "no-incomes-of-the-last-6",
        "no-incomes-of-the-6-before-todays-month",
        "chart-of-4-months",
        "balance-of-4-months",
        "expenses-by-type-of-a-year-over",
        "expenses-by-type-before-a-later-month",
    ],
)
def test_an_index_tab_averages_over_the_months_its_views_today_reached(
    rf, main_user, view_class, read, today, later, average
):
    select_year(main_user, 1999)
    ExpenseFactory(price=60000, date=date(1999, 1, 6))
    for day in later:
        ExpenseFactory(
            price=90000, date=day, expense_type=ExpenseTypeFactory(title="Transportas")
        )
    assert read(rendered_on(rf, main_user, view_class, today)) == average


def _accounts_hold_more():
    AccountBalance.objects.filter(year=1999).update(balance=99900)


def _accounts_hold_less():
    AccountBalance.objects.filter(year=1999).update(balance=70000)


def _the_year_earns_more():
    Income.objects.filter(date__year=1999).update(price=1500000)


REFRESHED_MATCHES = "✓ Likučiai perskaičiuoti. Sutampa su metų pinigų srautu."
# the Check line's look by the state: quiet on a match, the framed note on a mismatch
LOOKS = {"match": QUIET, "mismatch": ("check-line--mismatch",)}


@pytest.mark.parametrize(
    "skews, figures, state, sentence",
    [
        # 1.000,00 in, 200,00 saved
        pytest.param([], ("800,00", "800,00"), "match", MATCHES, id="match"),
        # the accounts hold more than the year's cash flow: the difference is positive
        pytest.param(
            [_accounts_hold_more],
            ("800,00", "999,00"),
            "mismatch",
            "! Nesutampa su metų pinigų srautu (800,00): skirtumas 199,00.",
            id="mismatch",
        ),
        # a cash flow and a difference of thousands: each figure's separator;
        # the accounts hold less: the difference is negative
        pytest.param(
            [_the_year_earns_more],
            ("14.800,00", "800,00"),
            "mismatch",
            "! Nesutampa su metų pinigų srautu (14.800,00): skirtumas -14.000,00.",
            id="mismatch-thousands",
        ),
    ],
)
def test_view_index_cash_flow_check_draws_its_state_wherever_it_shows(
    client_logged, main_user, skews, figures, state, sentence
):
    select_year(main_user, 1999)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 1, 1), price=100000)
        # the next year's accounts hold more, so a check reading them is never equal
        IncomeFactory(date=date(2000, 1, 1), price=5000)
        buy(
            SavingTypeFactory(title="Fund"),
            20000,
            fee=300,
            when=date(1999, 1, 1),
        )
    for skew in skews:
        skew()

    balance = flat_figure_cells(tab_fragment(client_logged, INDEX_TABS["balance"].url))
    overview = flat_figure_cells(
        tab_fragment(client_logged, INDEX_TABS["overview"].url)
    )
    year_end = total_cells(_balance_table(balance))[-1]
    accounts_balance = total_cells(panel_table(overview, "accounts"))[4]

    # the year's end and the accounts' balance, each foot cell as the tab's reload
    # draws it, then Apžvalga's Check line: its sentence and the button it holds
    assert (
        (year_end, accounts_balance),
        [
            _attributes(attrs)
            for attrs in re.findall(CASH_FLOW_CELL, balance + overview)
        ],
        [line[:3] for line in check_lines(overview)],
    ) == (
        figures,
        [
            {"data-sign": "gain", "data-cell": "", "data-check": state},
            {"data-cell": "", "data-check": state},
        ],
        [(LOOKS[state], sentence, "refresh-accounts")],
    )


def test_no_incomes_money_reads_the_account_balances_not_the_years_cash_flow(
    client_logged, main_user
):
    select_year(main_user, 1999)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 1, 1), price=100000)
    # the year's cash flow ends at 1.000,00 while the accounts hold 999,00
    _accounts_hold_more()

    overview = flat_figure_cells(
        tab_fragment(client_logged, INDEX_TABS["overview"].url)
    )

    assert row_cells(overview, "Pinigai, €") == ["999,00", "999,00"]


def _entries_of_1999_alone():
    """Cash ends 1999 at 430,00 and holds 410,00; beside it an account closed in the
    last year with rows, two funds and a Pension fund."""
    on = date(1999, 1, 1)
    cash = AccountFactory(title="Cash")
    IncomeFactory(date=on, price=100000, account=cash)
    ExpenseFactory(date=on, price=3000, account=cash)
    AccountWorthFactory(account=cash, price=41000, date=worth_date())
    IncomeFactory(
        date=on, price=7000, account=AccountFactory(title="Shut", closed=2000)
    )
    for kind, price, now in (("funds", 50000, 60000), ("pensions", 4000, 4500)):
        fund = SavingTypeFactory(title=kind, type=kind)
        SavingFactory(date=on, price=price, fee=0, saving_type=fund, account=cash)
        worth(fund, now)
    pension = PensionTypeFactory(title="Pension")
    PensionFactory(date=on, price=20000, pension_type=pension)
    PensionWorthFactory(pension_type=pension, price=23000, date=worth_date())


@pytest.mark.parametrize(
    "year, today",
    [
        pytest.param(2001, date(2000, 1, 2), id="coming"),
        pytest.param(2002, date(2002, 1, 2), id="after_two"),
    ],
)
def test_overview_after_quiet_years_starts_from_the_money(rf, main_user, year, today):
    with quiet_build(main_user):
        _entries_of_1999_alone()
    select_year(main_user, year)

    content = flat_figure_cells(rendered_on(rf, main_user, TabOverview, today))

    accounts = ["430,00", NOTHING, NOTHING, "430,00", "410,00", "-20,00"]
    ends = [["430,00", "430,00", NOTHING]]
    assert {
        "strip": cell_texts(*panels_titled(content, f"{year} metai"))[1:],
        "forecast": cell_texts(*panels_titled(content, "Prognozė"))[1:],
        "accounts": cell_texts(*panels_titled(content, "Sąskaitos"))[1:],
        "no incomes": row_cells(content, "Pinigai, €"),
        "cards": [card[:2] for card in tab_cards(content)[:2]],
        "check": check_lines(content)[0][:2],
    } == {
        "strip": ends,
        "forecast": ends,
        "accounts": [["Cash", *accounts], ["Viso", *accounts]],
        "no incomes": ["1.030,00", "1.075,00"],
        # the funds' 600,00 and 45,00 with the accounts, then the Pension's 230,00
        "cards": [("Pinigai", "1.075"), ("Turtas", "1.305")],
        "check": (QUIET, MATCHES),
    }


def test_balance_after_a_quiet_year_starts_from_the_money(rf, main_user):
    with quiet_build(main_user):
        _entries_of_1999_alone()
    select_year(main_user, 2001)

    content = rendered_on(rf, main_user, TabBalance, date(2001, 1, 2))

    # past the two header rows, each last cell: a month's flow, then the year's end's
    # label on the average row, its figure on the total row
    last_cells = [cells[-1] for cells in cell_texts(_balance_table(content))[2:]]
    assert last_cells == [*["430,00"] * 12, "Metų pabaigoje", "430,00"]


# the refresh button's posted tab on each balance Tab
REFRESH_TABS = {"overview": "accounts", "funds": "savings"}


# a balance Tab's first load after a refresh says what it found (a skew lands after it),
# the next the ordinary line; Balansas and Grafikai loaded between leave it to that Tab
@pytest.mark.parametrize(
    "tab, skews, between, first, ordinary",
    [
        pytest.param(
            "overview",
            [],
            [],
            (LOOKS["match"], REFRESHED_MATCHES),
            (LOOKS["match"], MATCHES),
            id="match",
        ),
        pytest.param(
            "overview",
            [],
            ["balance", "charts"],
            (LOOKS["match"], REFRESHED_MATCHES),
            (LOOKS["match"], MATCHES),
            id="match-after-balance-and-charts",
        ),
        pytest.param(
            "overview",
            [_accounts_hold_less],
            [],
            (
                LOOKS["mismatch"],
                "! Likučiai perskaičiuoti, bet vis dar nesutampa: "
                "skirtumas -300,00. Ieškokite įrašo.",
            ),
            (
                LOOKS["mismatch"],
                "! Nesutampa su metų pinigų srautu (1.000,00): skirtumas -300,00.",
            ),
            id="mismatch",
        ),
        pytest.param(
            "funds",
            [],
            [],
            (QUIET, "Likučiai perskaičiuoti."),
            (QUIET, FUNDS_SENTENCE),
            id="funds",
        ),
    ],
)
def test_a_balance_tab_after_a_refresh_says_once_what_the_refresh_found(
    client_logged, main_user, tab, skews, between, first, ordinary
):
    select_year(main_user, 1999)
    with quiet_syncs():
        IncomeFactory(date=date(1999, 1, 1), price=100000)
    client_logged.post(REFRESH_URL, {"tab": REFRESH_TABS[tab]})
    for skew in skews:
        skew()
    for other in between:
        tab_fragment(client_logged, INDEX_TABS[other].url)

    first_load = check_lines(tab_fragment(client_logged, INDEX_TABS[tab].url))
    second_load = check_lines(tab_fragment(client_logged, INDEX_TABS[tab].url))

    assert [
        [line[:2] for line in first_load],
        [line[:2] for line in second_load],
    ] == [[first], [ordinary]]


@pytest.mark.parametrize(
    "tab, figures",
    [
        # the accounts' total, the Year strip, the forecast, Be pajamų's three rows
        pytest.param("overview", 6 + 3 + 3 + 3 * 2, id="overview"),
        # a row a month, the average (its last cell a label) and the total, then as many
        # with no type but the total's column
        pytest.param("balance", 12 * 10 + 9 + 10 + 14, id="balance"),
    ],
)
def test_an_empty_years_figures_carry_no_sign(client_logged, main_user, tab, figures):
    select_year(main_user, 1999)

    content = flat_figure_cells(tab_fragment(client_logged, INDEX_TABS[tab].url))

    assert [
        re.findall(r'data-sign="(\w*)"', cell)
        for cell in re.findall(rf"<td(?=[^>]*{hook('main__figure')})[^>]*>", content)
    ] == [[]] * figures


# the funds tables' signed totals: test_funds_tables_cells_carry_their_attributes
def test_balansas_total_of_a_losing_year_is_signed(client_logged, main_user):
    select_year(main_user, 1999)
    with quiet_build(main_user):
        # the year's balance is -20,00
        IncomeFactory(price=1000, date=date(1999, 1, 1))
        ExpenseFactory(price=3000, date=date(1999, 1, 1))

    content = flat_figure_cells(tab_fragment(client_logged, INDEX_TABS["balance"].url))
    # the total row's, not the month's balance of the same figure
    drawn = re.findall(r"(?s)<td>Viso</td>.*?<td([^>]*)>-20,00</td>", content)

    assert [(hooks, _attributes(rest)) for hooks, rest in map(cell_attrs, drawn)] == [
        (("main__figure",), {"data-sign": "loss", "data-cell": ""})
    ]


# Investuota reads the invested price, its fee apart, wherever the fee is paid from;
# a fee paid from the account leaves the money flow with it
@pytest.mark.parametrize(
    "fee_source, flow",
    [
        (SavingType.FeeSource.INVESTMENT, "540,00"),
        (SavingType.FeeSource.ACCOUNT, "537,00"),
    ],
)
@time_machine.travel("2000-06-01", tick=False)
def test_balance_table_draws_each_column(client_logged, main_user, fee_source, flow):
    select_year(main_user, 1999)
    january = date(1999, 1, 1)
    with quiet_build(main_user):
        IncomeFactory(date=january, price=100000)
        ExpenseFactory(date=january, price=20000)
        fund = SavingTypeFactory(title="Fund", fee_source=fee_source)
        buy(fund, 30000, fee=300, when=january)
        sell(fund, 5000, when=january)
        _borrow(date=january)
        _lend(date=january)

    content = tab_fragment(client_logged, INDEX_TABS["balance"].url)
    rows = cell_texts(_balance_table(content).partition("</thead>")[2])

    # in, out; saved, sold; borrowed, paid back; lent, paid back
    moves = [
        "1.000,00",
        "200,00",
        "300,00",
        "50,00",
        "70,00",
        "20,00",
        "90,00",
        "30,00",
    ]
    figures = [*moves[:2], "800,00", *moves[2:]]
    # each move over the twelve months of a year that is over
    # its Balance is blank: an average of balances means nothing
    averages = ["83,33", "16,67", "", "25,00", "4,17", "5,83", "1,67", "7,50", "2,50"]
    # January, the empty months carrying its money flow, then the average and total
    # rows; the average's last cell is its label, a plain cell
    assert rows == [
        [MONTH_NAMES[0], *figures, flow],
        *([month, *[NOTHING] * len(figures), flow] for month in MONTH_NAMES[1:]),
        ["Vidurkis", *averages, "Metų pabaigoje"],
        ["Viso", *figures, flow],
    ]


def _title_and_switch(content):
    """The Balansas Panel's title and the label of the switch it holds."""
    panel = panel_of(content, "table-balance")[1]
    # joined, so a title not found fails the assert, not the read
    title = "".join(re.findall(rf"<h2 {hook('panel__title')}>(.*?)</h2>", panel, re.S))
    switch = (
        r'<button\b(?=[^>]*\brole="switch")(?=[^>]*@click="open = ! open")[^>]*>'
        rf".*?<span {hook('switch__label')}>([^<]*)</span>"
    )
    return title.partition("<")[0], re.findall(switch, title, re.S)


def _panel_state(content):
    return re.findall(r'\bx-data="([^"]*)"', panel_of(content, "table-balance")[0])


def _stray_toggles(content):
    """A state or a toggle inside the Panel, beside its title's switch."""
    return re.findall(
        r"<table\b[^>]*x-data|main__toggle|Rodyti skolas",
        panel_of(content, "table-balance")[1],
    )


def _switched_cells(content):
    """The cells per row the switch shows."""
    return [
        len(re.findall(r'<t[hd]\b[^>]*x-show="open"', row))
        for row in ROWS.findall(_balance_table(content))
    ]


def _group_starts(content):
    """Per row of the Balansas table, each cell starting a group, by its position."""
    return [
        [
            at
            for at, cell in enumerate(re.findall(r"<t[hd]\b([^>]*)>", row))
            if re.search(r'class="[^"]*\bmain__group-start\b', cell)
        ]
        for row in ROWS.findall(_balance_table(content))
    ]


def _end_of_year_cells(content):
    return [
        cell_attrs(cell)
        for cell in re.findall(
            r"<td\b([^>]*)>\s*Metų pabaigoje", _balance_table(content)
        )
    ]


def _edge_labels(content):
    """Each table's head, then each foot row's state and name, its first cell."""
    return [
        (
            sum(cell_texts(table.partition("</thead>")[0]), []),
            [
                (split_class(attrs, "main__average", "main__total")[0], name)
                for attrs, name in re.findall(
                    r"<tr\b([^>]*)>\s*<td[^>]*>([^<]*)</td>",
                    table.partition("<tfoot>")[2],
                )
            ],
        )
        for table in re.findall(r"<table\b.*?</table>", content, re.S)
    ]


# the average a reading, the total the year's sum
FOOT = [(("main__average", "main__total"), "Vidurkis"), (("main__total",), "Viso")]


# an empty 2002
@pytest.mark.parametrize(
    "read, expected",
    [
        # the Panel holds the state its title's switch and its table's columns share
        pytest.param(_panel_state, ["{ open:false }"], id="debts_start_hidden"),
        pytest.param(
            _title_and_switch, ("Balansas", ["Skolos"]), id="debts_switch_in_the_title"
        ),
        pytest.param(_stray_toggles, [], id="debts_no_other_toggle"),
        # the debts group's head, then its four columns in every row
        pytest.param(
            _switched_cells, [1, *[4] * 15], id="debts_columns_the_switch_shows"
        ),
        # the band: Taupymas, Skolos and the cell over Pinigų srautas; then
        # Investuota, Pasiskolinta and Pinigų srautas in every row, and not Parduota
        pytest.param(
            _group_starts,
            [[1, 2, 3], *[[4, 6, 10]] * 15],
            id="rules_where_each_column_group_starts",
        ),
        # like Vidurkis beside it: a row name's face, not a figure's; it starts a group
        pytest.param(
            _end_of_year_cells,
            [cell("main__group-start")],
            id="end_of_year_label_is_a_plain_cell",
        ),
        # no expense type, so no column for one
        pytest.param(
            _edge_labels,
            [
                (
                    ["", "Taupymas", "Skolos", ""]
                    + ["2002", "Pajamos", "Išlaidos", "Balansas", "Investuota"]
                    + ["Parduota", "Pasiskolinta", "Grąžinau", "Paskolinta"]
                    + ["Grąžino", "Pinigų srautas"],
                    FOOT,
                ),
                (["2002", "Viso"], FOOT),
            ],
            id="label_their_edges",
        ),
    ],
)
def test_balance_tables_draw_their_layout(client_logged, main_user, read, expected):
    select_year(main_user, 2002)

    content = tab_fragment(client_logged, INDEX_TABS["balance"].url)

    assert read(content) == expected
