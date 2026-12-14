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
EVERY_PRICE = [10, 25, 30, 50, 100]
ZERO_INCOMES = [
    {"date": date(2026, 1, 1), "price": 0},
    {"date": date(2026, 1, 2), "price": 0},
]
SAVINGS = [{"date": date(1999, 1, 15), "price": 150, "fee": 5}]


@pytest.fixture
def service():
    return DummySumService()


@pytest.fixture
def base_qs():
    return Income.objects.all()


@pytest.fixture
def populate_data(quiet_syncs):
    def populate(factory, rows):
        for row in rows:
            factory(**row)

    return populate


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method, rows, filters, expected",
    [
        pytest.param(
            SumMixin.year_sum,
            INCOMES,
            {},
            [{"year": 1999, "sum": 65}, {"year": 2000, "sum": 150}],
            id="year_sum-every_year",
        ),
        pytest.param(
            SumMixin.year_sum,
            INCOMES,
            {"year": 1999},
            [{"year": 1999, "sum": 65}],
            id="year_sum-one_year",
        ),
        pytest.param(
            SumMixin.year_sum, INCOMES, {"year": 2001}, [], id="year_sum-empty_year"
        ),
        pytest.param(SumMixin.year_sum, [], {}, [], id="year_sum-no_rows"),
        pytest.param(
            SumMixin.year_sum,
            ZERO_INCOMES,
            {},
            [{"year": 2026, "sum": 0}],
            id="year_sum-zero_prices",
        ),
        pytest.param(
            SumMixin.month_sum,
            INCOMES,
            {"year": 1999},
            [{"date": date(1999, 1, 1), "sum": 65}],
            id="month_sum-rows_on_two_days_of_a_month",
        ),
        pytest.param(
            SumMixin.month_sum,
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
            INCOMES,
            {"year": 2000, "month": 5},
            [{"date": date(2000, 5, 1), "sum": 100}],
            id="month_sum-one_month",
        ),
        pytest.param(
            SumMixin.month_sum,
            INCOMES,
            {"year": 1999, "month": 2},
            [],
            id="month_sum-empty_month",
        ),
        pytest.param(
            SumMixin.month_sum, INCOMES, {"year": 2001}, [], id="month_sum-empty_year"
        ),
        pytest.param(
            SumMixin.day_sum,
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
            INCOMES,
            {"year": 2000},
            [
                {"date": date(2000, 5, 10), "sum": 100},
                {"date": date(2000, 6, 15), "sum": 50},
            ],
            id="day_sum-every_day",
        ),
        pytest.param(
            SumMixin.day_sum,
            INCOMES,
            {"year": 2000, "month": 5},
            [{"date": date(2000, 5, 10), "sum": 100}],
            id="day_sum-one_month",
        ),
        pytest.param(
            SumMixin.day_sum,
            INCOMES,
            {"year": 1999, "month": 2},
            [],
            id="day_sum-empty_month",
        ),
        pytest.param(
            SumMixin.day_sum, INCOMES, {"year": 2001}, [], id="day_sum-empty_year"
        ),
    ],
)
def test_a_sum_sums_the_spans_asked_oldest_first(
    service, base_qs, populate_data, method, rows, filters, expected
):
    populate_data(IncomeFactory, rows)

    summed = method(service, qs=base_qs, **filters)

    # a model-less QuerySet crashes a list read but counts 1 (Q433)
    assert summed.count() == len(expected)
    assert list(summed) == expected
    # SQLite's GROUP BY tends to return its groups sorted; only an ORDER BY promises it
    assert summed.ordered is True


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method, filters, expected",
    [
        (SumMixin.year_sum, {"year": 1999}, [{"year": 1999, "total": 65}]),
        (SumMixin.month_sum, {"year": 1999}, [{"date": date(1999, 1, 1), "total": 65}]),
        (
            SumMixin.day_sum,
            {"year": 2000},
            [
                {"date": date(2000, 5, 10), "total": 100},
                {"date": date(2000, 6, 15), "total": 50},
            ],
        ),
    ],
    ids=["year_sum", "month_sum", "day_sum"],
)
def test_a_sum_hands_its_sum_under_the_name_given(
    service, base_qs, populate_data, method, filters, expected
):
    populate_data(IncomeFactory, INCOMES)

    summed = method(service, qs=base_qs, sum_annotation="total", **filters)

    assert list(summed) == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method, expected",
    [
        (SumMixin.year_sum, [{"year": 1999, "sum": 5}]),
        (SumMixin.month_sum, [{"date": date(1999, 1, 1), "sum": 5}]),
        (SumMixin.day_sum, [{"date": date(1999, 1, 15), "sum": 5}]),
    ],
    ids=["year_sum", "month_sum", "day_sum"],
)
def test_a_sum_reads_the_column_it_is_given(service, populate_data, method, expected):
    populate_data(SavingFactory, SAVINGS)

    actual = method(service, qs=Saving.objects.all(), year=1999, sum_column="fee")

    assert list(actual) == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method, span, expected",
    [
        (SumMixin.year_filter, 1999, [10, 25, 30]),
        (SumMixin.year_filter, 2000, [50, 100]),
        (SumMixin.year_filter, 0, EVERY_PRICE),
        (SumMixin.month_filter, 1, [10, 25, 30]),
        (SumMixin.month_filter, 6, [50]),
        (SumMixin.month_filter, 0, EVERY_PRICE),
    ],
    ids=[
        "year_filter-one_year",
        "year_filter-the_last_year",
        "year_filter-no_year",
        "month_filter-one_month",
        "month_filter-the_last_month",
        "month_filter-no_month",
    ],
)
def test_a_filter_keeps_the_rows_of_the_span_asked(
    service, base_qs, populate_data, method, span, expected
):
    populate_data(IncomeFactory, INCOMES)

    kept = method(service, base_qs, span)

    # a model-less QuerySet crashes a list read but counts 1 (Q433)
    assert kept.count() == len(expected)
    assert sorted(kept.values_list("price", flat=True)) == expected
