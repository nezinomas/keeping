from datetime import date

import pytest

from ....accounts.tests.factories import AccountBalanceFactory, AccountFactory
from ....core.lib.stat_card import EmptyStatCard, StatCard
from ....core.lib.table_columns import EXPENSES, INCOMES
from ....core.tests.utils import MONTH_NAMES, select_year
from ....debts.models import Debt
from ....debts.tests.factories import (
    BorrowFactory,
    LendFactory,
    LendReturnFactory,
)
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ...lib.balance_rows import NO_BASE_PERCENT
from ...lib.make_dataframe import MakeDataFrame
from ...lib.total_rows import FUNDS_TABLE_FIELDS, FundsTotal
from ...lib.year_balance import YearBalance
from ...services.accounts import NOT_COUNTED, AccountBalancesTable, AccountsTotal
from ...services.index.presenters import (
    INDEX_COLUMNS,
    CashFlowCheck,
    DebtsTable,
    DebtSums,
    IndexContextBuilder,
    MonthCharts,
    YearStripFigure,
    funds_context,
    load_service,
)
from ...services.index.providers import IndexDataProvider
from ...services.savings import FundsTable
from ..helper import quiet_build


def _accounts(balance):
    return AccountBalancesTable(
        items=[],
        total_row=AccountsTotal(
            past=0,
            incomes=0,
            expenses=0,
            balance=balance,
            have=0,
            delta=0,
            worth_check=NOT_COUNTED,
        ),
    )


@pytest.mark.parametrize(
    "column, price, end, balance",
    [
        pytest.param(INCOMES, 65, 70, 65, id="gain"),
        pytest.param(EXPENSES, 25, -20, -25, id="loss"),
    ],
)
def test_year_strip_reads_the_years_start_end_and_balance(column, price, end, balance):
    row = {"date": date(2021, 1, 1), "title": column, "sum": price}
    data = MakeDataFrame.for_year(2021, [row], INDEX_COLUMNS)
    year_balance = YearBalance(data=data, amount_start=5, today=date(2022, 1, 1))
    obj = IndexContextBuilder(balance=year_balance, accounts=_accounts(0))

    assert obj.year_strip() == [
        YearStripFigure("2021 pradžioje", 5),
        YearStripFigure("2021 pabaigoje", end),
        YearStripFigure("Balansas", balance, highlight=True),
    ]


@pytest.mark.django_db
def test_index_service_reads_the_year_it_is_handed_not_the_users(main_user):
    select_year(main_user, 2000)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 1, 1), price=120)
        IncomeFactory(date=date(2000, 1, 1), price=70)

    actual = load_service(main_user, 1999, date(2000, 1, 1)).year_strip()

    assert actual[:2] == [
        YearStripFigure("1999 pradžioje", 0),
        YearStripFigure("1999 pabaigoje", 120),
    ]


GAP = [None] * 8


@pytest.mark.django_db
@pytest.mark.parametrize(
    "today, months",
    [
        pytest.param(
            date(2000, 1, 1),
            {
                "incomes": [120] + [0] * 11,
                "incomes_average": 10,
                "expenses": [0, 24] + [0] * 9 + [36],
                "expenses_average": 5,
                "current_month": [False] * 12,
            },
            id="past_year_every_month_and_none_current",
        ),
        pytest.param(
            date(1999, 3, 31),
            {
                "incomes": [120, 0, 0, *GAP, 0],
                "incomes_average": 40,
                "expenses": [0, 24, 0, *GAP, 36],
                "expenses_average": 8,
                "current_month": [False, False, True] + [False] * 9,
            },
            id="this_year_to_march_and_december_holding_rows",
        ),
        pytest.param(
            date(1998, 6, 1),
            {
                "incomes": [120, 0, None, *GAP, 0],
                "incomes_average": 0,
                "expenses": [0, 24, None, *GAP, 36],
                "expenses_average": 0,
                "current_month": [False] * 12,
            },
            id="coming_year_only_months_holding_rows",
        ),
        pytest.param(
            date(1999, 7, 31),
            {
                "incomes": [120] + [0] * 6 + [None] * 4 + [0],
                "incomes_average": 17,
                "expenses": [0, 24] + [0] * 5 + [None] * 4 + [36],
                "expenses_average": 3,
                "current_month": [False] * 6 + [True] + [False] * 5,
            },
            id="averages_rounded_to_whole_cents",
        ),
        pytest.param(
            date(1999, 9, 30),
            {
                "incomes": [120] + [0] * 8 + [None] * 2 + [0],
                "incomes_average": 13,
                "expenses": [0, 24] + [0] * 7 + [None] * 2 + [36],
                "expenses_average": 3,
                "current_month": [False] * 8 + [True] + [False] * 3,
            },
            id="expenses_average_of_2_67_rounded_up",
        ),
        pytest.param(
            date(1999, 11, 30),
            {
                "incomes": [120] + [0] * 11,
                "incomes_average": 11,
                "expenses": [0, 24] + [0] * 9 + [36],
                "expenses_average": 2,
                "current_month": [False] * 10 + [True, False],
            },
            id="incomes_average_of_10_91_rounded_up",
        ),
    ],
)
def test_month_charts_read_the_months_reached(main_user, today, months):
    # the user views 2000: the charts read the year they are handed
    select_year(main_user, 2000)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 1, 1), price=120)
        ExpenseFactory(date=date(1999, 2, 1), price=24)
        ExpenseFactory(date=date(1999, 12, 1), price=36)
        IncomeFactory(date=date(2000, 1, 1), price=70)

    actual = MonthCharts.load(main_user, 1999, today).context()

    assert actual == {
        "categories": MONTH_NAMES,
        "incomes_title": "Pajamos",
        "expenses_title": "Išlaidos",
        "balance_title": "Balansas",
        "average_title": "Vidurkis",
        "so_far": "iki šiol",
        **months,
    }


LEND, BORROW = Debt.DebtType.LEND, Debt.DebtType.BORROW
LENT, BORROWED = "Paskolinta", "Pasiskolinta"


def _row(title, debt, debt_return, remaining):
    return {
        "title": title,
        "debt": debt,
        "debt_return": debt_return,
        "remaining": remaining,
    }


def _drawn(row: DebtSums) -> dict:
    return _row(row.title, row.debt, row.debt_return, row.remaining)


@pytest.mark.parametrize(
    "debts, rows",
    [
        pytest.param(
            {
                LEND: DebtSums(LENT, 300, 300),
                BORROW: DebtSums(BORROWED, 0, 0),
            },
            [_row(LENT, 300, 300, 0)],
            id="fully_repaid_lend_only",
        ),
        pytest.param(
            {
                LEND: DebtSums(LENT, 0, 0),
                BORROW: DebtSums(BORROWED, 300, 300),
            },
            [_row(BORROWED, 300, 300, 0)],
            id="fully_repaid_borrow_only",
        ),
        pytest.param(
            {
                LEND: DebtSums(LENT, 100, 0),
                BORROW: DebtSums(BORROWED, 0, 0),
            },
            [_row(LENT, 100, 0, 100)],
            id="nothing_back_yet",
        ),
    ],
)
def test_debts_context_is_a_row_per_debt_type_with_a_debt(debts, rows):
    actual = DebtsTable(debts=debts).debts_context()

    assert [_drawn(row) for row in actual] == rows


@pytest.mark.django_db
@pytest.mark.parametrize(
    "past_by_year, expect",
    [
        pytest.param({2026: [3000, 2000], 2025: [700]}, 5000, id="a_sum"),
        pytest.param({2027: [700]}, 0, id="no_sum"),
        pytest.param({2024: [700], 2023: [90]}, 700, id="the_last_row"),
    ],
)
def test_index_data_provider_amount_start(main_user, past_by_year, expect):
    # every account is saved before any balance row: an account's save re-syncs
    accounts = {
        (year, past): AccountFactory(title=f"{year}-{past}")
        for year, pasts in past_by_year.items()
        for past in pasts
    }
    for year, pasts in past_by_year.items():
        for past in pasts:
            AccountBalanceFactory(
                account=accounts[year, past],
                year=year,
                past=past,
                balance=past + 111,
            )

    actual = IndexDataProvider(main_user, 2026).get_data().amount_start

    assert actual == expect


@pytest.mark.django_db
def test_debts_table_sums_each_kind_of_open_debt(main_user):
    LendReturnFactory(debt=LendFactory(price=100), price=50)
    BorrowFactory(price=200)
    BorrowFactory(price=999, closed=True)

    actual = DebtsTable.load(main_user).debts

    assert actual == {
        LEND: DebtSums(LENT, 100, 50),
        BORROW: DebtSums(BORROWED, 200, 0),
    }


def test_balance_context_is_the_years_balansas_tab():
    # the year starts at 1000 and takes 600 in January: it ends at 1600
    row = {"date": date(2026, 1, 1), "title": INCOMES, "sum": 600}
    data = MakeDataFrame.for_year(2026, [row], INDEX_COLUMNS)
    balance = YearBalance(data=data, amount_start=1000, today=date(2027, 1, 1))
    builder = IndexContextBuilder(balance=balance, accounts=_accounts(1600))

    actual = builder.balance_context()

    assert (
        [month[INCOMES] for month in actual["data"]],
        actual["total_row"][INCOMES],
        actual["avg_row"][INCOMES],
        actual["amount_end"],
        actual["cash_flow_check"],
    ) == ([600] + [0] * 11, 600, 50, 1600, CashFlowCheck("match", 1600, 0))


# a table whose money was all switched within it has no base: its 0% still draws
def test_a_profit_with_no_base_still_draws_its_card():
    total = FundsTotal(
        **dict.fromkeys(FUNDS_TABLE_FIELDS, 0),
        profit_sum=500,
        profit_proc=NO_BASE_PERCENT,
        shows_profit=True,
    )
    table = FundsTable("Fondai", [], total)

    actual = funds_context(table, table, EmptyStatCard("Pajamų dalis"))["cards"]

    assert actual[1:] == [
        StatCard("Fondų pelnas", value="5", note="0,0%"),
        StatCard("Pensijų pelnas", value="5", note="0,0%"),
    ]
