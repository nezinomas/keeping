from datetime import date
from types import SimpleNamespace

import pytest

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import select_year
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....plans.tests.factories import IncomePlanFactory
from ....savings.tests.factories import SavingTypeFactory
from ...services.forecast.calculators import ForecastCalculator
from ...services.forecast.dtos import AveragesDTO, CurrentMonthDTO, ForecastDataDTO
from ...services.forecast.presenters import get_month, load_service
from ...services.forecast.providers import ForecastDataProvider
from ...services.index.presenters import YearStripFigure
from ..helper import quiet_build, seed_account_balances
from ..signals.helpers import buy, sell


def _three_months(**edits):
    """Three months of incomes, expenses and savings, and plans for the next three."""
    data = {
        "incomes": [10.0, 11.0, 12.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "expenses": [1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "savings": [4.0, 5.0, 6.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "savings_close": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        "planned_incomes": [0.0, 0.0, 0.0, 7.0, 8.0, 9.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    }
    return _edited(data, edits)


def _empty(**edits):
    data = {
        "incomes": [0] * 12,
        "expenses": [0] * 12,
        "savings": [0] * 12,
        "savings_close": [0] * 12,
        "planned_incomes": [0] * 12,
    }
    return _edited(data, edits)


def _edited(data, edits):
    for field, months in edits.items():
        for index, value in months.items():
            data[field][index] = value
    return SimpleNamespace(**data)


# each figure the calculator gives: a month's own, the past months', the plans to come,
# and the year's forecast from them
@pytest.mark.parametrize(
    "read, month, data, expect",
    [
        pytest.param(
            ForecastCalculator.current_month,
            4,
            _three_months(expenses={3: 1}, savings={3: 2}, incomes={3: 3}),
            CurrentMonthDTO(expenses=1, savings=2, incomes=3, planned_incomes=7),
            id="current_month",
        ),
        pytest.param(
            ForecastCalculator.balance,
            4,
            _three_months(),
            12,
            id="balance-three_months",
        ),
        pytest.param(
            ForecastCalculator.balance,
            4,
            _three_months(savings_close={1: 3, 2: 2}),
            17,
            id="balance-with_savings_close",
        ),
        pytest.param(ForecastCalculator.balance, 1, _empty(), 0, id="balance-no_data"),
        pytest.param(
            ForecastCalculator.planned_incomes,
            4,
            _three_months(),
            17,
            id="planned_incomes-three_months",
        ),
        pytest.param(
            ForecastCalculator.planned_incomes,
            1,
            _empty(),
            0,
            id="planned_incomes-no_data",
        ),
        pytest.param(
            ForecastCalculator.planned_incomes,
            1,
            _empty(planned_incomes={3: 1}),
            1,
            id="planned_incomes-only_planned_data",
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
            ForecastCalculator.forecast,
            4,
            _three_months(savings_close={2: 2}),
            -25,
            id="forecast-with_savings_close",
        ),
        pytest.param(
            ForecastCalculator.forecast, 1, _empty(), 0, id="forecast-no_data"
        ),
        pytest.param(
            ForecastCalculator.forecast,
            1,
            _empty(planned_incomes={3: 1}),
            1,
            id="forecast-only_planned_data",
        ),
        # the current month's figure past its estimate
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
    ],
)
def test_the_calculator_gives_each_figure(read, month, data, expect):
    assert read(ForecastCalculator(month=month, data=data)) == expect


@pytest.mark.parametrize(
    "year, expected",
    [
        (1999, 3),
        (1998, 12),
        (2000, 1),
    ],
)
def test_get_month(year, expected):
    assert get_month(year, date(1999, 3, 1)) == expected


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


def _seed_another_journal(user):
    income_type = IncomeTypeFactory(title="Theirs", journal=user.journal)
    IncomeFactory(
        date=date(1999, 1, 1),
        price=100_000,
        account=AccountFactory(title="Theirs", journal=user.journal),
        income_type=income_type,
    )
    IncomePlanFactory(
        year=1999,
        month=1,
        price=100_000,
        income_type=income_type,
        journal=user.journal,
    )


# 1999's figures alone: not another year's, nor another journal's Income and plan
@pytest.mark.django_db
@pytest.mark.parametrize(
    "seed_other",
    [
        pytest.param(lambda user: _seed_forecast_year(1998, 1000), id="another_year"),
        pytest.param(_seed_another_journal, id="another_journal"),
    ],
)
def test_forecast_data_provider_get_forecast_data(main_user, second_user, seed_other):
    select_year(main_user, 2000)  # apart from the 1999 handed in
    with quiet_build(main_user):
        _seed_forecast_year(1999, 1)
        seed_other(second_user)

    actual = ForecastDataProvider(main_user, 1999).get_forecast_data()

    assert actual == ForecastDataDTO(
        incomes=[100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500],
        expenses=[0, 50, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        savings=[0, 0, 30, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        savings_close=[0, 0, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0],
        planned_incomes=[300, 0, 0, 0, 270, 0, 0, 0, 0, 0, 0, 400],
    )


@pytest.mark.django_db
def test_forecast_data_provider_get_beginning_balance(main_user):
    select_year(main_user, 2000)  # apart from the 1999 handed in
    seed_account_balances(
        [
            ("A", 1999, {"past": 1000}),
            ("B", 1999, {"past": 500}),
            ("C", 2000, {"past": 7}),
        ]
    )

    actual = ForecastDataProvider(main_user, 1999).get_beginning_balance()

    assert actual == 1500


# March 1999's Income counts only in the month the handed year reads (3, not 1)
@pytest.mark.django_db
def test_forecast_reads_the_year_handed_in_not_the_selected_one(main_user):
    select_year(main_user, 2000)
    with quiet_build(main_user):
        IncomeFactory(date=date(1999, 3, 1), price=100)
    seed_account_balances([("A", 1999, {"past": 1500}), ("B", 2000, {"past": 7})])

    actual = load_service(main_user, 1999, date(1999, 3, 15))

    assert actual == [
        YearStripFigure("1999 pradžioje", 1500),
        YearStripFigure("1999 pabaigoje", 1600),
        YearStripFigure("Balansas", 100, highlight=True),
    ]
