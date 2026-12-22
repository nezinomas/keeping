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
from ...services.forecast.dtos import ForecastDataDTO
from ...services.forecast.presenters import get_month, load_service
from ...services.forecast.providers import ForecastDataProvider, MonthlyDataFormatter
from ...services.index.presenters import YearStripFigure
from ..helper import quiet_build, seed_account_balances
from ..signals.helpers import buy, sell


def test_get_data():
    data = [
        {"date": date(1000, 1, 1), "sum": 1, "title": "incomes"},
        {"date": date(1000, 12, 1), "sum": 2, "title": "incomes"},
    ]

    actual = MonthlyDataFormatter.from_monthly_sum(data)
    expect = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 2.0]

    assert actual == expect


@pytest.mark.parametrize("january, december", [(1, 2), (5, 8)])
def test_get_planned_data(january, december):
    data = [
        {"month": 1, "price": january},
        {"month": 12, "price": december},
    ]

    actual = MonthlyDataFormatter.from_planned_data(data)

    assert actual == [january, *[0.0] * 10, december]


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


def test_current_month():
    data = _three_months(expenses={3: 1}, savings={3: 2}, incomes={3: 3})

    actual = ForecastCalculator(month=4, data=data).current_month()

    assert (
        actual.expenses,
        actual.savings,
        actual.incomes,
        actual.planned_incomes,
    ) == (
        1,
        2,
        3,
        7,
    )


@pytest.mark.parametrize(
    "month, data, expect",
    [
        pytest.param(4, _three_months(), 12.0, id="three_months"),
        pytest.param(
            4, _three_months(savings_close={2: 2}), 14, id="with_savings_close"
        ),
        pytest.param(1, _empty(), 0, id="no_data"),
    ],
)
def test_balance(month, data, expect):
    assert ForecastCalculator(month=month, data=data).balance() == expect


@pytest.mark.parametrize(
    "month, data, expect",
    [
        pytest.param(4, _three_months(), 17.0, id="three_months"),
        pytest.param(1, _empty(), 0, id="no_data"),
        pytest.param(1, _empty(planned_incomes={3: 1}), 1, id="only_planned_data"),
    ],
)
def test_planned_incomes(month, data, expect):
    assert ForecastCalculator(month=month, data=data).planned_incomes() == expect


@pytest.mark.parametrize(
    "month, data, expect",
    [
        pytest.param(
            7,
            _three_months(
                expenses={3: 6.0, 4: 16.0, 5: 26.0},
                savings={3: 7.0, 4: 17.0, 5: 27.0},
            ),
            (4.5, 6.5),
            id="six_months",
        ),
        pytest.param(1, _empty(), (0, 0), id="no_data"),
    ],
)
def test_medians(month, data, expect):
    actual = ForecastCalculator(month=month, data=data).medians()

    assert (actual.expenses, actual.savings) == expect


@pytest.mark.parametrize(
    "month, data, expect",
    [
        pytest.param(4, _three_months(), -27, id="three_months"),
        pytest.param(
            4, _three_months(savings_close={2: 2}), -25, id="with_savings_close"
        ),
        pytest.param(1, _empty(), 0, id="no_data"),
        pytest.param(1, _empty(planned_incomes={3: 1}), 1, id="only_planned_data"),
    ],
)
def test_forecast(month, data, expect):
    assert ForecastCalculator(month=month, data=data).forecast() == expect


@pytest.mark.parametrize(
    "field, expect",
    [
        pytest.param("expenses", -125, id="expenses_over_their_median"),
        pytest.param("incomes", 66, id="incomes_over_their_plan"),
        pytest.param("savings", -122, id="savings_over_their_median"),
    ],
)
def test_forecast_takes_the_current_months_figure_past_its_estimate(field, expect):
    data = _three_months(**{field: {3: 100}})

    assert ForecastCalculator(month=4, data=data).forecast() == expect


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
    ExpenseFactory(date=date(year, 2, 1), price=50 * scale)
    fund = SavingTypeFactory(title=f"Fund {year}")
    buy(fund, 30 * scale, when=date(year, 3, 1))
    sell(fund, 20 * scale, when=date(year, 4, 1))
    IncomePlanFactory(year=year, month=5, price=200 * scale)


def _seed_another_journals_income(user):
    IncomeFactory(
        date=date(1999, 1, 1),
        price=100_000,
        account=AccountFactory(title="Theirs", journal=user.journal),
        income_type=IncomeTypeFactory(title="Theirs", journal=user.journal),
    )


# 1999's figures alone: not another year's, nor another journal's Income
@pytest.mark.django_db
@pytest.mark.parametrize(
    "seed_other",
    [
        pytest.param(lambda user: _seed_forecast_year(1998, 1000), id="another_year"),
        pytest.param(_seed_another_journals_income, id="another_journal"),
    ],
)
def test_forecast_data_provider_get_forecast_data(main_user, second_user, seed_other):
    select_year(main_user, 2000)  # apart from the 1999 handed in
    with quiet_build(main_user):
        _seed_forecast_year(1999, 1)
        seed_other(second_user)

    actual = ForecastDataProvider(main_user, 1999).get_forecast_data()

    assert actual == ForecastDataDTO(
        incomes=[100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        expenses=[0, 50, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        savings=[0, 0, 30, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        savings_close=[0, 0, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0],
        planned_incomes=[0, 0, 0, 0, 200, 0, 0, 0, 0, 0, 0, 0],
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
