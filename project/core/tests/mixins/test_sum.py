from datetime import date

import pytest

from ....incomes.models import Income
from ....incomes.tests.factories import IncomeFactory
from ....savings.models import Saving
from ....savings.tests.factories import SavingFactory
from ...mixins.sum import SumMixin


class DummySumService(SumMixin):
    pass


INCOMES = [
    {"date": date(1999, 1, 15), "price": 25},
    {"date": date(1999, 1, 15), "price": 30},
    {"date": date(1999, 1, 20), "price": 10},
    {"date": date(2000, 5, 10), "price": 100},
    {"date": date(2000, 6, 15), "price": 50},
]
ZERO_INCOMES = [
    {"date": date(2026, 1, 1), "price": 0},
    {"date": date(2026, 1, 2), "price": 0},
]
SAVINGS = [{"date": date(1999, 1, 15), "price": 150, "fee": 5}]
INCOME_SOURCE = (IncomeFactory, Income)
SAVING_SOURCE = (SavingFactory, Saving)


@pytest.fixture
def service():
    return DummySumService()


@pytest.fixture
def populate_data(quiet_syncs):
    def populate(factory, rows):
        for row in rows:
            factory(**row)

    return populate


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method, source, rows, kwargs, expected",
    [
        pytest.param(
            SumMixin.year_sum,
            INCOME_SOURCE,
            INCOMES,
            {},
            [{"year": 1999, "sum": 65}, {"year": 2000, "sum": 150}],
            id="year_sum-every_year",
        ),
        pytest.param(
            SumMixin.year_sum, INCOME_SOURCE, [], {}, [], id="year_sum-no_rows"
        ),
        pytest.param(
            SumMixin.year_sum,
            INCOME_SOURCE,
            ZERO_INCOMES,
            {},
            [{"year": 2026, "sum": 0}],
            id="year_sum-zero_prices",
        ),
        pytest.param(
            SumMixin.year_sum,
            INCOME_SOURCE,
            INCOMES,
            {"sum_annotation": "total"},
            [{"year": 1999, "total": 65}, {"year": 2000, "total": 150}],
            id="year_sum-named_sum",
        ),
        pytest.param(
            SumMixin.year_sum,
            SAVING_SOURCE,
            SAVINGS,
            {"sum_column": "fee"},
            [{"year": 1999, "sum": 5}],
            id="year_sum-fee_column",
        ),
        pytest.param(
            SumMixin.month_sum,
            INCOME_SOURCE,
            INCOMES,
            {"year": 1999},
            [{"date": date(1999, 1, 1), "sum": 65}],
            id="month_sum-rows_on_two_days_of_a_month",
        ),
        pytest.param(
            SumMixin.month_sum,
            INCOME_SOURCE,
            INCOMES,
            {"year": 2000},
            [
                {"date": date(2000, 5, 1), "sum": 100},
                {"date": date(2000, 6, 1), "sum": 50},
            ],
            id="month_sum-every_month",
        ),
        pytest.param(
            SumMixin.month_sum,
            INCOME_SOURCE,
            INCOMES,
            {"year": 1999, "sum_annotation": "total"},
            [{"date": date(1999, 1, 1), "total": 65}],
            id="month_sum-named_sum",
        ),
        pytest.param(
            SumMixin.month_sum,
            SAVING_SOURCE,
            SAVINGS,
            {"year": 1999, "sum_column": "fee"},
            [{"date": date(1999, 1, 1), "sum": 5}],
            id="month_sum-fee_column",
        ),
        pytest.param(
            SumMixin.day_sum,
            INCOME_SOURCE,
            INCOMES,
            {"year": 1999},
            [
                {"date": date(1999, 1, 15), "sum": 55},
                {"date": date(1999, 1, 20), "sum": 10},
            ],
            id="day_sum-two_rows_on_one_day_one_on_another",
        ),
        pytest.param(
            SumMixin.day_sum,
            INCOME_SOURCE,
            INCOMES,
            {"year": 2000},
            [
                {"date": date(2000, 5, 10), "sum": 100},
                {"date": date(2000, 6, 15), "sum": 50},
            ],
            id="day_sum-every_day",
        ),
        *[
            pytest.param(
                sum_,
                INCOME_SOURCE,
                INCOMES,
                {"year": 2001},
                [],
                id=f"{name}-empty_year",
            )
            for name, sum_ in [
                ("month_sum", SumMixin.month_sum),
                ("day_sum", SumMixin.day_sum),
            ]
        ],
        pytest.param(
            SumMixin.day_sum,
            SAVING_SOURCE,
            SAVINGS,
            {"year": 1999, "sum_annotation": "total"},
            [{"date": date(1999, 1, 15), "total": 150}],
            id="day_sum-named_sum",
        ),
        pytest.param(
            SumMixin.day_sum,
            SAVING_SOURCE,
            SAVINGS,
            {"year": 1999, "sum_column": "fee"},
            [{"date": date(1999, 1, 15), "sum": 5}],
            id="day_sum-fee_column",
        ),
        pytest.param(
            SumMixin.day_sum_of_month,
            INCOME_SOURCE,
            INCOMES,
            {"year": 2000, "month": 5},
            [{"date": date(2000, 5, 10), "sum": 100}],
            id="day_sum_of_month-one_month",
        ),
        pytest.param(
            SumMixin.day_sum_of_month,
            INCOME_SOURCE,
            INCOMES,
            {"year": 1999, "month": 2},
            [],
            id="day_sum_of_month-empty_month",
        ),
        pytest.param(
            SumMixin.day_sum_of_month,
            INCOME_SOURCE,
            INCOMES,
            {"year": 2000, "month": 6},
            [{"date": date(2000, 6, 15), "sum": 50}],
            id="day_sum_of_month-the_last_month",
        ),
        pytest.param(
            SumMixin.day_sum_of_month,
            INCOME_SOURCE,
            [
                {"date": date(1998, 5, 10), "price": 1},
                {"date": date(1999, 5, 10), "price": 3},
                {"date": date(2000, 5, 10), "price": 7},
            ],
            {"year": 1999, "month": 5},
            [{"date": date(1999, 5, 10), "sum": 3}],
            id="day_sum_of_month-the_month_of_one_year",
        ),
        pytest.param(
            SumMixin.day_sum_of_month,
            INCOME_SOURCE,
            INCOMES,
            {"year": 2000, "month": 5, "sum_annotation": "total"},
            [{"date": date(2000, 5, 10), "total": 100}],
            id="day_sum_of_month-named_sum",
        ),
        pytest.param(
            SumMixin.day_sum_of_month,
            SAVING_SOURCE,
            SAVINGS,
            {"year": 1999, "month": 1, "sum_column": "fee"},
            [{"date": date(1999, 1, 15), "sum": 5}],
            id="day_sum_of_month-fee_column",
        ),
    ],
)
def test_a_sum_totals_each_period_oldest_first(
    service, populate_data, method, source, rows, kwargs, expected
):
    factory, model = source
    populate_data(factory, rows)

    summed = method(service, qs=model.objects.all(), **kwargs)

    # a model-less QuerySet crashes a list read but counts 1 (Q433)
    assert summed.count() == len(expected)
    assert list(summed) == expected
    # SQLite's GROUP BY tends to return its groups sorted; only an ORDER BY promises it
    assert summed.ordered is True
