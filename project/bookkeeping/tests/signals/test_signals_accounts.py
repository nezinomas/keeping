from datetime import datetime

import pytest

from ...lib.balance_rows import AccountBalanceRows
from .helpers import owner, table_rows

# the fourth with no entry and no worth
TYPES = [owner(pk) for pk in range(1, 5)]


@pytest.fixture(name="incomes")
def fixture_incomes():
    return [
        {"year": 1999, "incomes": 50, "category_id": 1},
        {"year": 1999, "incomes": 50, "category_id": 1},
        {"year": 2000, "incomes": 100, "category_id": 1},
        {"year": 2000, "incomes": 100, "category_id": 1},
        {"year": 1999, "incomes": 55, "category_id": 2},
        {"year": 1999, "incomes": 55, "category_id": 2},
        {"year": 2000, "incomes": 110, "category_id": 2},
        {"year": 2000, "incomes": 110, "category_id": 2},
    ]


@pytest.fixture(name="expenses")
def fixture_expenses():
    return [
        {"year": 1999, "expenses": 25, "category_id": 1},
        {"year": 1999, "expenses": 25, "category_id": 1},
        {"year": 2000, "expenses": 50, "category_id": 1},
        {"year": 2000, "expenses": 50, "category_id": 1},
        {"year": 2000, "expenses": 55, "category_id": 2},
        {"year": 2000, "expenses": 55, "category_id": 2},
    ]


@pytest.fixture(name="have")
def fixture_have():
    return [
        {
            "category_id": 1,
            "year": 1999,
            "have": 10,
            "latest_check": datetime(1999, 1, 1, 3, 2, 1),
        },
        {
            "category_id": 1,
            "year": 2000,
            "have": 15,
            "latest_check": datetime(2000, 1, 4, 3, 2, 1),
        },
        {
            "category_id": 2,
            "year": 1999,
            "have": 20,
            "latest_check": datetime(1999, 1, 2, 3, 2, 1),
        },
        {
            "category_id": 2,
            "year": 2000,
            "have": 25,
            "latest_check": datetime(2000, 1, 6, 3, 2, 1),
        },
    ]


@pytest.mark.parametrize(
    "given_inputs, expected",
    [
        pytest.param(
            ("incomes", "expenses", "have"),
            {
                "category_id": [1, 1, 1, 2, 2, 2],
                "year": [1999, 2000, 2001, 1999, 2000, 2001],
                "past": [0, 50, 150, 0, 110, 220],
                "incomes": [100, 200, 0, 110, 220, 0],
                "expenses": [50, 100, 0, 0, 110, 0],
                "balance": [50, 150, 150, 110, 220, 220],
                "have": [10, 15, 15, 20, 25, 25],
                "delta": [-40, -135, -135, -90, -195, -195],
                "latest_check": [
                    datetime(1999, 1, 1, 3, 2, 1),
                    datetime(2000, 1, 4, 3, 2, 1),
                    datetime(2000, 1, 4, 3, 2, 1),
                    datetime(1999, 1, 2, 3, 2, 1),
                    datetime(2000, 1, 6, 3, 2, 1),
                    datetime(2000, 1, 6, 3, 2, 1),
                ],
            },
            id="incomes_expenses_and_have",
        ),
        pytest.param(
            ("expenses",),
            {
                "category_id": [1, 1, 1, 2, 2],
                "year": [1999, 2000, 2001, 2000, 2001],
                "past": [0, -50, -150, 0, -110],
                "incomes": [0, 0, 0, 0, 0],
                "expenses": [50, 100, 0, 110, 0],
                "balance": [-50, -150, -150, -110, -110],
                "have": [0, 0, 0, 0, 0],
                "delta": [50, 150, 150, 110, 110],
                "latest_check": [None] * 5,
            },
            id="expenses",
        ),
        pytest.param(
            ("have",),
            {
                "category_id": [1, 1, 1, 2, 2, 2],
                "year": [1999, 2000, 2001, 1999, 2000, 2001],
                "past": [0, 0, 0, 0, 0, 0],
                "incomes": [0, 0, 0, 0, 0, 0],
                "expenses": [0, 0, 0, 0, 0, 0],
                "balance": [0, 0, 0, 0, 0, 0],
                "have": [10, 15, 15, 20, 25, 25],
                "delta": [10, 15, 15, 20, 25, 25],
                "latest_check": [
                    datetime(1999, 1, 1, 3, 2, 1),
                    datetime(2000, 1, 4, 3, 2, 1),
                    datetime(2000, 1, 4, 3, 2, 1),
                    datetime(1999, 1, 2, 3, 2, 1),
                    datetime(2000, 1, 6, 3, 2, 1),
                    datetime(2000, 1, 6, 3, 2, 1),
                ],
            },
            id="have",
        ),
        pytest.param((), {"category_id": [], "year": []}, id="nothing"),
    ],
)
def test_table_from_the_inputs_given(incomes, expenses, have, given_inputs, expected):
    inputs = {"incomes": incomes, "expenses": expenses, "have": have}
    actual = table_rows(
        AccountBalanceRows, TYPES, **{name: inputs[name] for name in given_inputs}
    )

    assert actual.select(*expected).to_dict(as_series=False) == expected


def test_table_carries_the_money_and_the_worth_over_the_years_between_entries():
    incomes = [
        {"year": 1998, "incomes": 50, "category_id": 1},
        {"year": 1995, "incomes": 100, "category_id": 1},
        {"year": 1995, "incomes": 20, "category_id": 1},
    ]
    expenses = [
        {"year": 1998, "expenses": 30, "category_id": 1},
        {"year": 1994, "expenses": 5, "category_id": 3},
    ]
    # 1's in a year with no entry, 2's its only row, 3's in its first year and the
    # journal's last with an entry
    have = [
        {"category_id": pk, "year": year, "have": worth, "latest_check": None}
        for pk, year, worth in ((3, 1998, 4), (1, 1996, 90), (2, 1997, 7), (3, 1994, 1))
    ]

    actual = table_rows(
        AccountBalanceRows, TYPES, incomes=incomes, expenses=expenses, have=have
    )

    owner_year = "category_id", "year"
    money = "past", "incomes", "expenses", "balance"
    assert actual.select(*owner_year, *money, "have", "delta").rows() == [
        (1, 1995, 0, 120, 0, 120, 0, -120),
        (1, 1996, 120, 0, 0, 120, 90, -30),
        (1, 1997, 120, 0, 0, 120, 90, -30),
        (1, 1998, 120, 50, 30, 140, 90, -50),
        (1, 1999, 140, 0, 0, 140, 90, -50),
        (2, 1997, 0, 0, 0, 0, 7, 7),
        (2, 1998, 0, 0, 0, 0, 7, 7),
        (2, 1999, 0, 0, 0, 0, 7, 7),
        (3, 1994, 0, 0, 5, -5, 1, 6),
        (3, 1995, -5, 0, 0, -5, 1, 6),
        (3, 1996, -5, 0, 0, -5, 1, 6),
        (3, 1997, -5, 0, 0, -5, 1, 6),
        (3, 1998, -5, 0, 0, -5, 4, 9),
        (3, 1999, -5, 0, 0, -5, 4, 9),
    ]
