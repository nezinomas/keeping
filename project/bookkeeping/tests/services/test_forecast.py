from datetime import date

import pytest

from ....accounts.tests.factories import AccountBalanceFactory, AccountFactory
from ....core.tests.utils import select_year
from ....debts.tests.factories import (
    BorrowFactory,
    BorrowReturnFactory,
    LendFactory,
    LendReturnFactory,
)
from ....expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....plans.tests.factories import IncomePlanFactory
from ....savings.models import SavingType
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ...services.forecast.calculators import ForecastCalculator
from ...services.forecast.dtos import AveragesDTO, CurrentMonthDTO, ForecastDataDTO
from ...services.forecast.presenters import load_service
from ...services.forecast.providers import ForecastDataProvider
from ...services.index.presenters import YearStripFigure
from ...services.index.presenters import load_service as index_load_service
from ..helper import quiet_build, seed_account_balances
from ..signals.helpers import buy, sell


def _three_months(**edits):
    """Three months of incomes, expenses and savings, and plans for the next three."""
    data = {
        "incomes": [10.0, 11.0, 12.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "expenses": [1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "savings": [4.0, 5.0, 6.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "savings_close": [0] * 12,
        "debts": [0] * 12,
        "income_plans": [0.0, 0.0, 0.0, 7.0, 8.0, 9.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    }
    return _edited(data, edits)


def _empty(**edits):
    data = {
        "incomes": [0] * 12,
        "expenses": [0] * 12,
        "savings": [0] * 12,
        "savings_close": [0] * 12,
        "debts": [0] * 12,
        "income_plans": [0] * 12,
    }
    return _edited(data, edits)


def _edited(data, edits):
    for field, months in edits.items():
        for index, value in months.items():
            data[field][index] = value
    return ForecastDataDTO(beginning=0, **data)


# each figure the calculator gives: a month's own, the past months', the plans to come,
# and the year's forecast from them
@pytest.mark.parametrize(
    "read, month, data, expect",
    [
        pytest.param(
            ForecastCalculator.current_month,
            4,
            _three_months(
                expenses={3: 1},
                savings={3: 2},
                incomes={3: 3},
                savings_close={3: 4},
                debts={3: -5},
            ),
            CurrentMonthDTO(
                expenses=1,
                savings=2,
                incomes=3,
                savings_close=4,
                debts=-5,
                income_plans=7,
            ),
            id="current_month",
        ),
        pytest.param(
            ForecastCalculator.balance,
            4,
            _three_months(savings_close={1: 3, 2: 2}, debts={0: 40, 2: -10}),
            47,
            id="balance",
        ),
        pytest.param(
            ForecastCalculator.income_plans,
            4,
            _three_months(),
            17,
            id="income_plans",
        ),
        pytest.param(
            ForecastCalculator.medians,
            7,
            _three_months(
                expenses={3: 6.0, 4: 16.0, 5: 26.0},
                savings={3: 7.0, 4: 17.0, 5: 27.0},
            ),
            AveragesDTO(expenses=4.5, savings=6.5),
            id="medians-six_months",
        ),
        pytest.param(
            ForecastCalculator.medians,
            1,
            _empty(),
            AveragesDTO(expenses=0, savings=0),
            id="medians-no_data",
        ),
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(),
            -27,
            id="forecast-three_months",
        ),
        pytest.param(
            ForecastCalculator.forecast, 1, _empty(), 0, id="forecast-no_data"
        ),
        pytest.param(
            ForecastCalculator.forecast,
            1,
            _empty(income_plans={3: 1}),
            1,
            id="forecast-only_planned_data",
        ),
        # the current month's figure past its median or its plan
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(expenses={3: 100}),
            -125,
            id="forecast-expenses_over_their_median",
        ),
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(incomes={3: 100}),
            66,
            id="forecast-incomes_over_their_plan",
        ),
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(savings={3: 100}),
            -122,
            id="forecast-savings_over_their_median",
        ),
        # a sale and a debt count once, from their month on, and none is foreseen
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(savings_close={1: 2, 2: 2}, debts={0: 40, 1: 40}),
            57,
            id="forecast-a_past_sale_and_debt",
        ),
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(savings_close={3: 200}),
            173,
            id="forecast-a_sale_in_the_current_month",
        ),
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(debts={3: -50}),
            -77,
            id="forecast-a_debt_in_the_current_month",
        ),
        # their net is 30, so counting them all shows as well as counting one
        pytest.param(
            ForecastCalculator.forecast,
            4,
            _three_months(
                incomes={4: 100},
                expenses={4: 200},
                savings={4: 300},
                savings_close={4: 480},
                debts={4: -50},
            ),
            -27,
            id="forecast-every_flow_next_month",
        ),
    ],
)
def test_the_calculator_gives_each_figure(read, month, data, expect):
    assert read(ForecastCalculator(month=month, data=data)) == expect


def _seed_forecast_year(year, scale):
    IncomeFactory(date=date(year, 1, 1), price=100 * scale)
    IncomeFactory(date=date(year, 12, 1), price=500 * scale)
    ExpenseFactory(date=date(year, 2, 1), price=50 * scale)
    fund = SavingTypeFactory(title=f"Fund {year}")
    buy(fund, 30 * scale, when=date(year, 3, 1))
    sell(fund, 20 * scale, when=date(year, 4, 1))
    IncomePlanFactory(year=year, month=1, price=300 * scale)
    IncomePlanFactory(year=year, month=5, price=200 * scale)
    bonus = IncomeTypeFactory(title="Bonus")
    IncomePlanFactory(year=year, month=5, price=70 * scale, income_type=bonus)
    IncomePlanFactory(year=year, month=12, price=400 * scale)
    BorrowFactory(date=date(year, 2, 1), price=40 * scale)
    BorrowReturnFactory(
        date=date(year, 3, 1),
        price=5 * scale,
        debt=BorrowFactory(date=date(year, 2, 1), price=6 * scale),
    )
    LendFactory(date=date(year, 5, 1), price=60 * scale)
    LendReturnFactory(
        date=date(year, 5, 1),
        price=7 * scale,
        debt=LendFactory(date=date(year, 5, 1), price=8 * scale),
    )


def _seed_another_journal(user):
    """Every flow in one January and a plan, no two of a size, so none hides another."""
    january = date(1999, 1, 1)
    account = AccountFactory(title="Theirs", journal=user.journal)
    income_type = IncomeTypeFactory(title="Theirs", journal=user.journal)
    IncomeFactory(date=january, price=100_000, account=account, income_type=income_type)
    ExpenseFactory(
        date=january,
        price=200_000,
        account=account,
        expense_type=ExpenseTypeFactory(title="Theirs", journal=user.journal),
    )
    fund = SavingTypeFactory(title="Theirs", journal=user.journal)
    SavingFactory(date=january, price=300_000, account=account, saving_type=fund)
    sell(fund, 400_000, when=january, to_account=account)
    IncomePlanFactory(
        year=1999,
        month=1,
        price=800_000,
        income_type=income_type,
        journal=user.journal,
    )
    theirs = {"date": january, "account": account}
    borrowed = BorrowFactory(price=500_000, journal=user.journal, **theirs)
    lent = LendFactory(price=700_000, journal=user.journal, **theirs)
    BorrowReturnFactory(price=10_000, debt=borrowed, **theirs)
    LendReturnFactory(price=30_000, debt=lent, **theirs)


# 1999's figures alone: not another year's, nor another journal's rows
@pytest.mark.django_db
@pytest.mark.parametrize(
    "seed_other, beginning",
    [
        pytest.param(
            lambda user: _seed_forecast_year(1998, 1000), 520_000, id="another_year"
        ),
        pytest.param(_seed_another_journal, 0, id="another_journal"),
    ],
)
def test_forecast_data_provider_get_forecast_data(
    main_user, second_user, seed_other, beginning
):
    select_year(main_user, 2000)  # apart from the 1999 handed in
    with quiet_build(main_user):
        _seed_forecast_year(1999, 1)
        seed_other(second_user)
    # after the sync, which would delete it
    their_account = AccountFactory(title="Their start", journal=second_user.journal)
    AccountBalanceFactory(account=their_account, year=1999, past=600_000)

    actual = ForecastDataProvider(main_user, 1999).get_forecast_data()

    assert actual == ForecastDataDTO(
        beginning=beginning,
        incomes=[100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500],
        expenses=[0, 50, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        savings=[0, 0, 30, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        savings_close=[0, 0, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0],
        debts=[0, 46, -5, 0, -61, 0, 0, 0, 0, 0, 0, 0],
        income_plans=[300, 0, 0, 0, 270, 0, 0, 0, 0, 0, 0, 400],
    )


# March 1999's Income counts only in the month the handed year reads (3, not 1), and
# February's Income plan, its month over, not at all
@pytest.mark.django_db
def test_forecast_reads_the_year_handed_in_not_the_selected_one(main_user):
    select_year(main_user, 2000)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 3, 1), price=100)
    IncomePlanFactory(year=1999, month=2, price=5000)
    seed_account_balances([("A", 1999, {"past": 1500}), ("B", 2000, {"past": 7})])

    actual = load_service(main_user, 1999, date(1999, 3, 15))

    assert actual == [
        YearStripFigure("1999 pradžioje", 1500),
        YearStripFigure("1999 pabaigoje", 1600),
        YearStripFigure("Balansas", 100, highlight=True),
    ]


def _quiet_december():
    """December holds a sale and a plan nobody earned: no expense and no Saving."""
    fund = SavingTypeFactory(title="Fund", closed=1999)
    for month in range(1, 12):
        ExpenseFactory(date=date(1999, month, 1), price=100)
        buy(fund, 10, when=date(1999, month, 1))
    sell(fund, 70, when=date(1999, 12, 1))
    IncomePlanFactory(year=1999, month=12, price=500)
    BorrowReturnFactory(
        date=date(1999, 3, 1),
        price=200,
        debt=BorrowFactory(date=date(1999, 2, 1), price=3000),
    )
    LendReturnFactory(
        date=date(1999, 5, 1),
        price=40,
        debt=LendFactory(date=date(1999, 4, 1), price=600),
    )


def _busy_december():
    """All in December, no month before: rows of an account and a fund closed that year,
    a debt, and a part of each of 1998's closed debts given back."""
    december = date(1999, 12, 31)
    account = AccountFactory(title="Closed", closed=1999)
    IncomeFactory(date=december, price=5000, account=account)
    ExpenseFactory(date=december, price=100, account=account)
    fund = SavingTypeFactory(
        title="Fund", closed=1999, fee_source=SavingType.FeeSource.ACCOUNT
    )
    buy(fund, 10, fee=2, when=december)
    BorrowFactory(date=december, price=300)
    last_year = {"date": date(1998, 5, 1), "price": 60, "closed": True}
    BorrowReturnFactory(date=december, price=5, debt=BorrowFactory(**last_year))
    LendReturnFactory(date=december, price=8, debt=LendFactory(**last_year))


# a finished year is read as it happened, December too: what the Year strip reads
@pytest.mark.django_db
@pytest.mark.parametrize(
    "seed, today, end, balance",
    [
        pytest.param(
            _quiet_december, date(2005, 6, 15), 8100, 1100, id="quiet_december"
        ),
        pytest.param(_busy_december, date(2000, 1, 1), 12191, 5191, id="busy_december"),
    ],
)
def test_a_finished_years_forecast_is_its_year_strip(
    main_user, seed, today, end, balance
):
    with quiet_build(main_user):
        IncomeFactory(date=date(1998, 1, 1), price=7000)
        seed()

    forecast = load_service(main_user, 1999, today)

    assert forecast == index_load_service(main_user, 1999, today).year_strip()
    assert forecast == [
        YearStripFigure("1999 pradžioje", 7000),
        YearStripFigure("1999 pabaigoje", end),
        YearStripFigure("Balansas", balance, highlight=True),
    ]


def _spend_each_month(first, last):
    for month in range(first, last + 1):
        ExpenseFactory(date=date(1999, month, 1), price=100)


def _december_with_a_plan():
    _spend_each_month(1, 11)
    IncomePlanFactory(year=1999, month=12, price=500)


def _a_start_below_nothing():
    ExpenseFactory(date=date(1998, 1, 1), price=500)
    IncomeFactory(date=date(1999, 3, 1), price=100)


def _every_flow_in_june():
    """After March's Income, rows of June alone, their net 340."""
    june = date(1999, 6, 1)
    fund = SavingTypeFactory(title="Fund")
    IncomeFactory(date=date(1999, 3, 1), price=100)
    IncomeFactory(date=june, price=500)
    ExpenseFactory(date=june, price=300)
    buy(fund, 50, when=june)
    sell(fund, 40, when=june)
    BorrowFactory(date=june, price=150)


def _half_a_cent_median(march_income):
    """January's 1 and February's 2 foresee 1.5 in each of the nine months left."""
    IncomeFactory(date=date(1998, 1, 1), price=1001)
    IncomeFactory(date=date(1999, 1, 1), price=1)
    IncomeFactory(date=date(1999, 3, 1), price=march_income)
    for month, price in ((1, 1), (2, 2), (3, 100)):
        ExpenseFactory(date=date(1999, month, 1), price=price)


# December's last day is still forecast; the months before the first record are read as
# the noughts they are, in the median too
@pytest.mark.django_db
@pytest.mark.parametrize(
    "seed, today, figures",
    [
        pytest.param(
            _december_with_a_plan, date(1999, 12, 31), [0, -700, -700], id="december"
        ),
        pytest.param(
            lambda: _spend_each_month(1, 1),
            date(1999, 1, 15),
            [0, -100, -100],
            id="january",
        ),
        pytest.param(
            lambda: _spend_each_month(6, 8),
            date(1999, 9, 15),
            [0, -300, -300],
            id="a_first_record_in_june",
        ),
        pytest.param(
            _a_start_below_nothing,
            date(1999, 3, 15),
            [-500, -400, 100],
            id="a_start_below_nothing",
        ),
        pytest.param(
            _every_flow_in_june,
            date(1999, 3, 15),
            [0, 100, 100],
            id="later_rows_wait",
        ),
        # -114.5 and 114.5: a half goes away from zero, and the end is the start and the
        # balance as drawn
        pytest.param(
            lambda: _half_a_cent_median(1),
            date(1999, 3, 10),
            [1001, 886, -115],
            id="half_a_cent_down",
        ),
        pytest.param(
            lambda: _half_a_cent_median(230),
            date(1999, 3, 10),
            [1001, 1116, 115],
            id="half_a_cent_up",
        ),
    ],
)
def test_a_running_years_forecast(main_user, seed, today, figures):
    with quiet_build(main_user):
        seed()

    actual = load_service(main_user, 1999, today)

    assert [figure.value for figure in actual] == figures


# read in June, a Coming year still starts at its January: its June rows wait
@pytest.mark.django_db
def test_a_coming_years_forecast_starts_at_its_january(main_user):
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 1, 1), price=1000)
        for month, income, expense in ((1, 70, 30), (6, 80, 40)):
            IncomeFactory(date=date(2000, month, 1), price=income)
            ExpenseFactory(date=date(2000, month, 1), price=expense)
    IncomePlanFactory(year=2000, month=1, price=60)
    IncomePlanFactory(year=2000, month=12, price=50)

    actual = load_service(main_user, 2000, date(1999, 6, 15))

    assert [figure.value for figure in actual] == [1000, 1090, 90]
