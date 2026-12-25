from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import polars as pl
import pytest

from ...lib.day_spending import DaySpending
from ...lib.make_dataframe import MakeDataFrame, MonthDays, TimeSeriesPivotBuilder

TODAY = date(1999, 1, 2)


@pytest.fixture(name="sparse_month")
def fixture_sparse_month():
    days = [date(1999, 1, 1), date(1999, 1, 2), date(1999, 1, 3), date(1999, 1, 31)]
    return SimpleNamespace(
        data=pl.DataFrame({"date": days, "O": [11, 21, 31, 41]}),
        exceptions=lambda leave_out: pl.DataFrame({"date": days, "sum": [0, 0, 0, 0]}),
        date_range=MonthDays(1999, 1),
    )


@pytest.mark.parametrize(
    "today, expect",
    [
        pytest.param(date(1999, 1, 2), 16, id="average_month_two_days"),
        pytest.param(date(1974, 1, 1), 3.35, id="average_month_other_year"),
    ],
)
def test_average_month_over_the_days_reached(sparse_month, today, expect):
    obj = DaySpending(
        expense=sparse_month, necessary=[], per_day=0, free=0, today=today
    )
    actual = obj.avg_per_day

    assert round(actual, 2) == expect


@pytest.mark.parametrize(
    "rows, columns, necessary",
    [
        pytest.param([], [], [], id="no_expense_types"),
        pytest.param(
            [{"date": date(1999, 1, 1), "title": "N", "sum": 999, "exception_sum": 50}],
            ["N"],
            ["N"],
            id="a_necessary_exception",
        ),
    ],
)
def test_a_month_without_free_expenses_spends_nothing_each_day(
    rows, columns, necessary
):
    frame = MakeDataFrame.for_month(1999, 1, rows, columns=columns)

    obj = DaySpending(
        expense=frame,
        necessary=necessary,
        per_day=0,
        free=0,
        today=TODAY,
    )

    assert [row["total"] for row in obj.spending] == [0] * 31
    assert obj.avg_per_day == 0


def _first_two_days(spent):
    keys = ("date", "day", "real", "full")
    return [tuple(day[key] for key in keys) for day in spent.spending[:2]]


# February's figures, not January's
@pytest.mark.parametrize(
    "today, read, expect",
    [
        pytest.param(
            date(1999, 2, 2),
            _first_two_days,
            [(date(1999, 2, 1), -90, 85, -90), (date(1999, 2, 2), -80, -20, -170)],
            id="first_two_days",
        ),
        # nor the month today is in
        pytest.param(
            date(1999, 3, 1),
            lambda spent: round(spent.avg_per_day, 2),
            7.86,
            id="average_of_a_month_past",
        ),
    ],
)
def test_spending_reads_the_month_named_by_caller(today, read, expect):
    rows = [
        {"date": date(1999, 1, 1), "title": "O", "sum": 7000, "exception_sum": 0},
        {"date": date(1999, 2, 1), "title": "N", "sum": 999, "exception_sum": 0},
        {"date": date(1999, 2, 1), "title": "O", "sum": 115, "exception_sum": 10},
        {"date": date(1999, 2, 1), "title": "P", "sum": 10, "exception_sum": 0},
        {"date": date(1999, 2, 2), "title": "O", "sum": 105, "exception_sum": 0},
    ]
    frame = MakeDataFrame.for_month(1999, 2, rows, columns=["N", "O", "P"])

    spent = DaySpending(
        expense=frame, necessary=["N"], per_day=25, free=200, today=today
    )

    assert read(spent) == expect


def test_spending_builds_each_pivot_once():
    rows = [{"date": date(1999, 1, 1), "title": "O", "sum": 125, "exception_sum": 10}]
    frame = MakeDataFrame.for_month(1999, 1, rows, columns=["O"])
    build = TimeSeriesPivotBuilder.build

    with patch.object(
        TimeSeriesPivotBuilder, "build", autospec=True, side_effect=build
    ) as spy:
        DaySpending(expense=frame, necessary=[], per_day=25, free=200, today=TODAY)

    built = [call.kwargs["value_column"] for call in spy.call_args_list]
    assert built == ["sum", "exception_sum"]


def test_spending_refuses_a_year_frame():
    rows = [{"date": date(1999, 1, 1), "title": "O", "sum": 125, "exception_sum": 10}]
    frame = MakeDataFrame.for_year(1999, rows, columns=["O"])

    with pytest.raises(TypeError, match="month frame"):
        DaySpending(expense=frame, necessary=[], per_day=25, free=200, today=TODAY)
