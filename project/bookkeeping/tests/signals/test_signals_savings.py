from datetime import date, datetime

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.balance_rows import SavingBalanceRows
from .helpers import owner, table_rows

# the fourth with no entry and no worth
TYPES = [owner(1), owner(2), owner(3, closed=1976), owner(4)]


@pytest.fixture(name="incomes")
def fixture_incomes():
    return [
        {"year": 2000, "incomes": 100, "fee": 2, "category_id": 1},
        {"year": 2000, "incomes": 100, "fee": 2, "category_id": 1},
        {"year": 1999, "incomes": 50, "fee": 1, "category_id": 1},
        {"year": 1999, "incomes": 50, "fee": 1, "category_id": 1},
    ]


@pytest.fixture(name="expenses")
def fixture_expenses():
    return [
        {"year": 2000, "expenses": 50, "fee": 2, "category_id": 1},
        {"year": 2000, "expenses": 50, "fee": 2, "category_id": 1},
        {"year": 1999, "expenses": 25, "fee": 3, "category_id": 1},
        {"year": 1999, "expenses": 25, "fee": 3, "category_id": 1},
    ]


@pytest.fixture(name="have")
def fixture_have():
    return [
        {
            "category_id": 1,
            "year": 1999,
            "have": 75,
            "latest_check": datetime(1999, 1, 1),
        },
        {
            "category_id": 1,
            "year": 2000,
            "have": 300,
            "latest_check": datetime(2000, 1, 2),
        },
    ]


@pytest.mark.parametrize(
    "given_inputs, expected",
    [
        pytest.param(
            ("incomes", "expenses", "have"),
            {
                "category_id": [1, 1, 1],
                "year": [1999, 2000, 2001],
                "past_amount": [0, 100, 300],
                "past_fee": [0, 2, 6],
                "fee": [2, 6, 6],
                "per_year_incomes": [100, 200, 0],
                "per_year_fee": [2, 4, 0],
                "sold": [50, 150, 150],
                "sold_fee": [6, 10, 10],
                "incomes": [100, 300, 300],
                "market_value": [75, 300, 300],
                "profit_sum": [23, 144, 144],
                "profit_proc": [23, 48, 48],
                "latest_check": [
                    datetime(1999, 1, 1),
                    datetime(2000, 1, 2),
                    datetime(2000, 1, 2),
                ],
            },
            id="incomes_expenses_and_have",
        ),
        pytest.param(
            ("expenses",),
            {
                "category_id": [1, 1, 1],
                "year": [1999, 2000, 2001],
                "past_amount": [0, 0, 0],
                "past_fee": [0, 0, 0],
                "fee": [0, 0, 0],
                "per_year_incomes": [0, 0, 0],
                "per_year_fee": [0, 0, 0],
                "sold": [50, 150, 150],
                "sold_fee": [6, 10, 10],
                "incomes": [0, 0, 0],
                "market_value": [0, 0, 0],
                "profit_sum": [50, 150, 150],
                "profit_proc": [0, 0, 0],
                "latest_check": [None] * 3,
            },
            id="expenses",
        ),
        pytest.param(
            ("incomes",),
            {
                "category_id": [1, 1, 1],
                "year": [1999, 2000, 2001],
                "past_amount": [0, 100, 300],
                "past_fee": [0, 2, 6],
                "fee": [2, 6, 6],
                "per_year_incomes": [100, 200, 0],
                "per_year_fee": [2, 4, 0],
                "sold": [0, 0, 0],
                "sold_fee": [0, 0, 0],
                "incomes": [100, 300, 300],
                "market_value": [0, 0, 0],
                "profit_sum": [-102, -306, -306],
                "profit_proc": [0, 0, 0],
                "latest_check": [None] * 3,
            },
            id="incomes",
        ),
        pytest.param(
            ("have",),
            {
                "category_id": [1, 1, 1],
                "year": [1999, 2000, 2001],
                "past_amount": [0, 0, 0],
                "past_fee": [0, 0, 0],
                "fee": [0, 0, 0],
                "per_year_incomes": [0, 0, 0],
                "per_year_fee": [0, 0, 0],
                "sold": [0, 0, 0],
                "sold_fee": [0, 0, 0],
                "incomes": [0, 0, 0],
                "market_value": [75, 300, 300],
                "profit_sum": [75, 300, 300],
                "profit_proc": [0, 0, 0],
                "latest_check": [
                    datetime(1999, 1, 1),
                    datetime(2000, 1, 2),
                    datetime(2000, 1, 2),
                ],
            },
            id="have",
        ),
    ],
)
def test_table_from_the_inputs_given(incomes, expenses, have, given_inputs, expected):
    inputs = {"incomes": incomes, "expenses": expenses, "have": have}
    actual = table_rows(
        SavingBalanceRows, TYPES, **{name: inputs[name] for name in given_inputs}
    )

    assert actual.select(*expected).to_dict(as_series=False) == expected


@pytest.mark.parametrize(
    "expenses, expected",
    [
        pytest.param(
            [{"year": 2000, "expenses": 1, "fee": 20, "category_id": 1}],
            {
                "year": [1999, 2000],
                "market_value": [1200, 0],
                "sold": [0, 1],
                "sold_fee": [0, 20],
                "incomes": [1000, 1000],
                "fee": [10, 10],
                "profit_sum": [190, -1009],
                "profit_proc": [19, -100.9],
            },
            id="a_sell_reads_no_worth",
        ),
        pytest.param(
            [{"year": 1999, "expenses": 600, "fee": 20, "category_id": 1}],
            {
                "year": [1999, 2000],
                "market_value": [1200, 0],
                "sold": [600, 600],
                "sold_fee": [20, 20],
                "incomes": [1000, 1000],
                "fee": [10, 10],
                "profit_sum": [790, -410],
                "profit_proc": [79, -41],
            },
            id="a_sell_the_year_before_reads_no_worth",
        ),
        pytest.param(
            [{"year": 1998, "expenses": 600, "fee": 20, "category_id": 1}],
            {
                "year": [1998, 1999, 2000],
                "market_value": [0, 1200, 0],
                "sold": [600, 600, 600],
                "sold_fee": [20, 20, 20],
                "incomes": [0, 1000, 1000],
                "fee": [0, 10, 10],
                "profit_sum": [600, 790, -410],
                "profit_proc": [0, 79, -41],
            },
            id="a_sell_two_years_before_reads_no_worth",
        ),
        # the other fund, open, sold
        pytest.param(
            [{"year": 1999, "expenses": 600, "fee": 20, "category_id": 0}],
            {
                "category_id": [0, 0, 0, 1, 1],
                "year": [1999, 2000, 2001, 1999, 2000],
                "market_value": [0, 0, 0, 1200, 500],
                "sold": [600, 600, 600, 0, 0],
                "sold_fee": [20, 20, 20, 0, 0],
                "incomes": [0, 0, 0, 1000, 1000],
                "fee": [0, 0, 0, 10, 10],
                "profit_sum": [600, 600, 600, 190, -510],
                "profit_proc": [0, 0, 0, 19, -51],
            },
            id="another_funds_sell_keeps_the_worth",
        ),
    ],
)
def test_table_close_year(expenses, expected):
    incomes = [{"year": 1999, "incomes": 1000, "fee": 10, "category_id": 1}]
    have = [
        {"category_id": 1, "year": 1999, "have": 1200, "latest_check": None},
        {"category_id": 1, "year": 2000, "have": 500, "latest_check": None},
    ]
    actual = table_rows(
        SavingBalanceRows,
        [owner(0), owner(1, closed=2000)],
        incomes=incomes,
        expenses=expenses,
        have=have,
    )

    assert actual.select(*expected).to_dict(as_series=False) == expected


ORDER_INCOMES = [
    {"year": year, "incomes": 10 * year % 7 + 1, "fee": 1, "category_id": pk}
    for pk in (1, 2, 3)
    for year in (1996, 1997, 1999, 2002)
]
ORDER_EXPENSES = [
    {"year": 1999, "expenses": 3, "fee": 1, "category_id": 2},
    {"year": 2002, "expenses": 4, "fee": 0, "category_id": 3},
]
ORDER_HAVE = [
    {"category_id": pk, "year": year, "have": pk * year % 50, "latest_check": dt}
    for pk in (1, 2, 3)
    for year, dt in ((1997, datetime(1997, 3, 1)), (2000, datetime(2000, 5, 1)))
]
ORDER_MOVES = [
    {"category_id": 2, "date": date(1999, 6, 1), "price": 3},
    {"category_id": 3, "date": date(2002, 6, 1), "price": 4},
]
ORDER_TYPES = [owner(pk) for pk in (1, 2, 3)]
ORDER_INPUT = {
    "incomes": ORDER_INCOMES,
    "expenses": ORDER_EXPENSES,
    "have": ORDER_HAVE,
    "types": ORDER_TYPES,
    "moves": ORDER_MOVES,
}


@pytest.fixture(name="order_table", scope="module")
def fixture_order_table():
    return table_rows(SavingBalanceRows, **ORDER_INPUT)


@given(st.fixed_dictionaries({k: st.permutations(v) for k, v in ORDER_INPUT.items()}))
@example({name: rows[::-1] for name, rows in ORDER_INPUT.items()})
def test_table_does_not_depend_on_the_input_row_order(order_table, given_rows):
    actual = table_rows(SavingBalanceRows, **given_rows)

    assert actual.rows() == order_table.rows()


def test_table_carries_the_money_and_the_worth_over_the_years_between_entries():
    incomes = [
        {"year": 1998, "incomes": 50, "fee": 4, "category_id": 1},
        {"year": 1995, "incomes": 100, "fee": 2, "category_id": 1},
        {"year": 1995, "incomes": 20, "fee": 1, "category_id": 1},
        {"year": 1974, "incomes": 10, "fee": 1, "category_id": 3},
    ]
    expenses = [{"year": 1997, "expenses": 30, "fee": 3, "category_id": 1}]
    # 1's in a year with no entry, then a nought; 2's its only row
    have = [
        {"category_id": 1, "year": 1996, "have": 90, "latest_check": None},
        {"category_id": 1, "year": 1998, "have": 0, "latest_check": None},
        {"category_id": 2, "year": 1997, "have": 7, "latest_check": None},
    ]

    actual = table_rows(
        SavingBalanceRows, TYPES, incomes=incomes, expenses=expenses, have=have
    )

    paid_in = "past_amount", "per_year_incomes", "incomes"
    fees = "past_fee", "per_year_fee", "fee"
    gain = "sold", "sold_fee", "market_value", "profit_sum"
    # the third's rows start in the first year a row accepts and end in its Close year
    assert actual.select("category_id", "year", *paid_in, *fees, *gain).rows() == [
        (1, 1995, 0, 120, 120, 0, 3, 3, 0, 0, 0, -123),
        (1, 1996, 120, 0, 120, 3, 0, 3, 0, 0, 90, -33),
        (1, 1997, 120, 0, 120, 3, 0, 3, 30, 3, 90, -3),
        (1, 1998, 120, 50, 170, 3, 4, 7, 30, 3, 0, -147),
        (1, 1999, 170, 0, 170, 7, 0, 7, 30, 3, 0, -147),
        (2, 1997, 0, 0, 0, 0, 0, 0, 0, 0, 7, 7),
        (2, 1998, 0, 0, 0, 0, 0, 0, 0, 0, 7, 7),
        (2, 1999, 0, 0, 0, 0, 0, 0, 0, 0, 7, 7),
        (3, 1974, 0, 10, 10, 0, 1, 1, 0, 0, 0, -11),
        (3, 1975, 10, 0, 10, 1, 0, 1, 0, 0, 0, -11),
        (3, 1976, 10, 0, 10, 1, 0, 1, 0, 0, 0, -11),
    ]
