from datetime import date

import pytest

from ....accounts.tests.factories import AccountBalanceFactory, AccountFactory
from ....core.tests.utils import MONTH_NAMES, select_year
from ....debts.models import Debt
from ....debts.tests.factories import (
    BorrowFactory,
    LendFactory,
    LendReturnFactory,
)
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ...lib.make_dataframe import MakeDataFrame
from ...lib.year_balance import YearBalance
from ...services.index.presenters import (
    INDEX_COLUMNS,
    DebtsTable,
    IndexContextBuilder,
    MonthCharts,
    load_service,
)
from ...services.index.providers import IndexDataProvider
from ..helper import quiet_build


@pytest.mark.parametrize(
    "column, price, end, balance",
    [
        pytest.param("incomes", 65, 70, 65, id="gain"),
        pytest.param("expenses", 25, -20, -25, id="loss"),
    ],
)
def test_year_strip_reads_the_years_start_end_and_balance(column, price, end, balance):
    row = {"date": date(2021, 1, 1), "title": column, "sum": price}
    data = MakeDataFrame.for_year(2021, [row], INDEX_COLUMNS)
    year_balance = YearBalance(data=data, amount_start=5, today=date(2022, 1, 1))
    obj = IndexContextBuilder(balance=year_balance, accounts={}, accounts_total=0)

    assert obj.year_strip() == [
        {"title": "2021 pradžioje", "value": 5, "highlight": False},
        {"title": "2021 pabaigoje", "value": end, "highlight": False},
        {"title": "Balansas", "value": balance, "highlight": True},
    ]


@pytest.mark.django_db
def test_index_service_reads_the_year_it_is_handed_not_the_users(main_user):
    select_year(main_user, 2000)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 1, 1), price=120)
        IncomeFactory(date=date(2000, 1, 1), price=70)

    actual = load_service(main_user, 1999, date(2000, 1, 1)).year_strip()

    assert actual == [
        {"title": "1999 pradžioje", "value": 0, "highlight": False},
        {"title": "1999 pabaigoje", "value": 120, "highlight": False},
        {"title": "Balansas", "value": 120, "highlight": True},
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
NO_DEBT = {"debt": 0, "debt_return": 0}


def _row(title, debt, debt_return, remaining):
    return {
        "title": title,
        "debt": debt,
        "debt_return": debt_return,
        "remaining": remaining,
    }


@pytest.mark.parametrize(
    "debts, rows",
    [
        pytest.param(
            {
                BORROW: {"debt": 99, "debt_return": 66},
                LEND: {"debt": 9, "debt_return": 3},
            },
            [_row("Paskolinta", 9, 3, 6), _row("Pasiskolinta", 99, 66, 33)],
            id="lend_before_borrow",
        ),
        pytest.param(
            {LEND: {"debt": 300, "debt_return": 300}, BORROW: NO_DEBT},
            [_row("Paskolinta", 300, 300, 0)],
            id="fully_repaid_lend_only",
        ),
        pytest.param(
            {LEND: NO_DEBT, BORROW: {"debt": 300, "debt_return": 300}},
            [_row("Pasiskolinta", 300, 300, 0)],
            id="fully_repaid_borrow_only",
        ),
        pytest.param({LEND: NO_DEBT, BORROW: NO_DEBT}, [], id="none"),
    ],
)
def test_debts_context_is_a_row_per_kind_with_a_debt(debts, rows):
    assert DebtsTable(debts=debts).debts_context() == rows


@pytest.mark.django_db
@pytest.mark.parametrize(
    "past_by_year, expect",
    [
        pytest.param({2026: [3000, 2000], 2025: [700]}, 5000, id="a_sum"),
        pytest.param({2025: [700]}, 0, id="no_sum"),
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
        LEND: {"debt": 100, "debt_return": 50},
        BORROW: {"debt": 200, "debt_return": 0},
    }


@pytest.mark.parametrize(
    "accounts_total, check",
    [
        pytest.param(
            1600,
            {"state": "match", "cash_flow": 1600, "difference": 0},
            id="equal",
        ),
        pytest.param(
            1599,
            {"state": "mismatch", "cash_flow": 1600, "difference": -1},
            id="below",
        ),
        pytest.param(
            1750,
            {"state": "mismatch", "cash_flow": 1600, "difference": 150},
            id="above",
        ),
    ],
)
def test_balance_context_reads_the_year_and_checks_its_end_against_the_accounts(
    accounts_total, check
):
    # the year starts at 1000 and takes 600 in: it ends at 1600
    row = {"date": date(2026, 1, 1), "title": "incomes", "sum": 600}
    data = MakeDataFrame.for_year(2026, [row], INDEX_COLUMNS)
    balance = YearBalance(data=data, amount_start=1000, today=date(2027, 1, 1))
    builder = IndexContextBuilder(
        balance=balance, accounts={}, accounts_total=accounts_total
    )

    actual = builder.balance_context()

    assert actual == {
        "data": balance.balance,
        "total_row": balance.total_row,
        "amount_end": 1600,
        "avg_row": balance.average,
        "cash_flow_check": check,
    }
    assert (actual["total_row"]["incomes"], actual["avg_row"]["incomes"]) == (600, 50)
