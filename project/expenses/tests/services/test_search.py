from datetime import date

import factory
import pytest
from django.db.models.signals import post_save

from ....core.tests.utils import MONTH_NAMES
from ...models import Expense
from ...services.search import SumSeries, search_expenses, search_totals
from ..factories import ExpenseFactory, ExpenseNameFactory, ExpenseTypeFactory


@pytest.mark.django_db
@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "_search, expect",
    [
        (
            "1999",
            [
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        (
            "-y 1999",
            [
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        ("1999.1", [{"type": "Type_A", "name": "Name_A", "remark": "XXX"}]),
        ("1999-1", [{"type": "Type_A", "name": "Name_A", "remark": "XXX"}]),
        ("-y 1999 -m 1", [{"type": "Type_A", "name": "Name_A", "remark": "XXX"}]),
        ("3000", []),
        ("a", []),
        ("ab", []),
        (
            "type_a",
            [
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        (
            "-c type_a",
            [
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        (
            "type_a name_b",
            [
                {"type": "Type_B", "name": "Name_B", "remark": "WWW"},
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        (
            "-c type_a name_b",
            [
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
            ],
        ),
        (
            "type_a xxx",
            [
                {"type": "Type_A", "name": "Name_B", "remark": "YYY"},
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        ("-c type_a -r xxx", [{"type": "Type_A", "name": "Name_A", "remark": "XXX"}]),
        ("-c type_a name_a -r www", []),
        (
            "-c type_a name_a -r xxx",
            [
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        (
            "1999 name_a",
            [
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        (
            "-y 1999 -c name_a",
            [
                {"type": "Type_A", "name": "Name_A", "remark": "XXX"},
            ],
        ),
        pytest.param(
            "-c žvaigž",
            [
                {"type": "Žvaigždė", "name": "Ąžuolas", "remark": "ąčęėįšųūž"},
            ],
            marks=pytest.mark.xfail(
                strict=True,
                reason="SQLite icontains folds ASCII only; MariaDB collation folds",
            ),
        ),
        pytest.param(
            "-c ąžuo",
            [
                {"type": "Žvaigždė", "name": "Ąžuolas", "remark": "ąčęėįšųūž"},
            ],
            marks=pytest.mark.xfail(
                strict=True,
                reason="SQLite icontains folds ASCII only; MariaDB collation folds",
            ),
        ),
        (
            "-r ąčęėįšųūž",
            [
                {"type": "Žvaigždė", "name": "Ąžuolas", "remark": "ąčęėįšųūž"},
            ],
        ),
    ],
)
def test_expense_search(main_user, _search, expect):
    ExpenseFactory(
        date=date(1999, 1, 1),
        expense_type=ExpenseTypeFactory(title="Type_A"),
        expense_name=ExpenseNameFactory(title="Name_A"),
        remark="XXX",
    )
    ExpenseFactory(
        date=date(1999, 2, 1),
        expense_type=ExpenseTypeFactory(title="Type_A"),
        expense_name=ExpenseNameFactory(title="Name_B"),
        remark="YYY",
    )
    ExpenseFactory(
        date=date(2000, 1, 1),
        expense_type=ExpenseTypeFactory(title="Type_B"),
        expense_name=ExpenseNameFactory(title="Name_A"),
        remark="ZZZ",
    )
    ExpenseFactory(
        date=date(2000, 2, 1),
        expense_type=ExpenseTypeFactory(title="Type_B"),
        expense_name=ExpenseNameFactory(title="Name_B"),
        remark="WWW",
    )
    ExpenseFactory(
        date=date(2001, 2, 1),
        expense_type=ExpenseTypeFactory(title="Žvaigždė"),
        expense_name=ExpenseNameFactory(title="Ąžuolas"),
        remark="ąčęėįšųūž",
    )

    q = search_expenses(main_user, _search)

    assert [
        {
            "type": row["expense_type__title"],
            "name": row["expense_name__title"],
            "remark": row["remark"],
        }
        for row in q
    ] == expect


@pytest.mark.django_db
@pytest.mark.parametrize(
    "quantities, expect",
    [
        pytest.param(
            [13, 13],
            {
                "count": 2,
                "sum_price": 226,
                "sum_quantity": 26,
                "average": pytest.approx(226 / 26),
            },
            id="rows",
        ),
        pytest.param(
            [0, 0],
            {"count": 2, "sum_price": 226, "sum_quantity": 0, "average": 0.0},
            id="zero_quantity",
        ),
        pytest.param(
            [],
            {"count": 0, "sum_price": 0, "sum_quantity": 0, "average": 0.0},
            id="no_rows",
        ),
    ],
)
def test_search_totals(quantities, expect):
    for quantity in quantities:
        ExpenseFactory(quantity=quantity, price=113)

    assert search_totals(Expense.objects.all()) == expect


@pytest.mark.django_db
@pytest.mark.parametrize(
    "rows, today, expected",
    [
        # 2024 has no match: a 0 bar that counts; 2026 runs, faded and out of it
        pytest.param(
            [
                (date(2022, 1, 1), 41000),
                (date(2023, 1, 1), 58800),
                (date(2025, 1, 1), 39800),
                (date(2026, 1, 1), 39000),
            ],
            date(2026, 11, 15),
            {
                "categories": ["2022", "2023", "2024", "2025", "2026"],
                "data": [410.0, 588.0, 0.0, 398.0, 390.0],
                "unfinished": [False, False, False, False, True],
                "average": 349.0,
            },
            id="years",
        ),
        # early January: last year is finished already
        pytest.param(
            [
                (date(2024, 1, 1), 1200),
                (date(2025, 1, 1), 600),
                (date(2026, 1, 1), 300),
            ],
            date(2026, 1, 20),
            {
                "categories": ["2024", "2025", "2026"],
                "data": [12.0, 6.0, 3.0],
                "unfinished": [False, False, True],
                "average": 9.0,
            },
            id="years_in_january",
        ),
        pytest.param(
            [(date(1998, 1, 1), 1200), (date(1998, 3, 1), 2400)],
            date(1999, 6, 15),
            {
                "categories": list(MONTH_NAMES),
                "data": [12.0, 0.0, 24.0] + [0.0] * 9,
                "unfinished": [False] * 12,
                "average": 3.0,
            },
            id="a_past_year",
        ),
        pytest.param(
            [
                (date(1998, 1, 1), 1200),
                (date(1998, 1, 20), 600),
                (date(1998, 3, 1), 2400),
            ],
            date(1999, 6, 15),
            {
                "categories": list(MONTH_NAMES),
                "data": [18.0, 0.0, 24.0] + [0.0] * 9,
                "unfinished": [False] * 12,
                "average": 3.5,
            },
            id="a_month_of_two_rows",
        ),
        pytest.param(
            [
                (date(1998, 1, 1), 1200),
                (date(1998, 1, 20), 600),
                (date(1998, 3, 1), 2400),
                (date(1999, 1, 1), 600),
            ],
            date(1999, 6, 15),
            {
                "categories": ["1998", "1999"],
                "data": [42.0, 6.0],
                "unfinished": [False, True],
                "average": 42.0,
            },
            id="a_year_of_two_months",
        ),
        pytest.param(
            [(date(1999, 1, 1), 1200), (date(1999, 3, 1), 2400)],
            date(1999, 3, 15),
            {
                "categories": list(MONTH_NAMES),
                "data": [12.0, 0.0, 24.0] + [None] * 9,
                "unfinished": [False] * 3 + [True] * 9,
                "average": 12.0,
            },
            id="this_year",
        ),
        # Q18.4: a row after today draws its bar, faded and out of the average
        pytest.param(
            [(date(1999, 1, 1), 1200), (date(1999, 5, 1), 600)],
            date(1999, 3, 15),
            {
                "categories": list(MONTH_NAMES),
                "data": [12.0, 0.0, 0.0, None, 6.0] + [None] * 7,
                "unfinished": [False] * 3 + [True] * 9,
                "average": 4.0,
            },
            id="a_month_after_today",
        ),
        pytest.param(
            [(date(2000, 1, 1), 1200), (date(2000, 2, 1), 600)],
            date(1999, 6, 15),
            {
                "categories": list(MONTH_NAMES),
                "data": [12.0, 6.0] + [None] * 10,
                "unfinished": [True] * 12,
            },
            id="a_coming_year",
        ),
        pytest.param(
            [(date(1999, 1, 1), 1200), (date(2000, 1, 1), 600)],
            date(1999, 6, 15),
            {
                "categories": ["1999", "2000"],
                "data": [12.0, 6.0],
                "unfinished": [True, True],
            },
            id="no_year_finished",
        ),
        pytest.param(
            [(date(1998, 1, 1), 1200), (date(1999, 1, 1), 600)],
            date(1999, 6, 15),
            {
                "categories": ["1998", "1999"],
                "data": [12.0, 6.0],
                "unfinished": [False, True],
                "average": 12.0,
            },
            id="one_year_finished",
        ),
        # Q18.12: a year after today with no match is a 0 bar, as one before it
        pytest.param(
            [(date(1998, 1, 1), 1200), (date(2001, 1, 1), 600)],
            date(1999, 6, 15),
            {
                "categories": ["1998", "1999", "2000", "2001"],
                "data": [12.0, 0.0, 0.0, 6.0],
                "unfinished": [False, True, True, True],
                "average": 12.0,
            },
            id="a_later_empty_year",
        ),
        pytest.param(
            [(date(1999, 1, 3), 1200), (date(1999, 1, 9), 600)],
            date(1999, 6, 15),
            {},
            id="one_month",
        ),
        pytest.param([], date(1999, 6, 15), {}, id="no_match"),
    ],
)
@factory.django.mute_signals(post_save)
def test_a_search_charts_its_sums(rows, today, expected):
    for when, cents in rows:
        ExpenseFactory(date=when, price=cents)

    chart = SumSeries.build(Expense.objects.all(), today).chart

    assert {key: value for key, value in chart.items() if key != "text"} == expected
