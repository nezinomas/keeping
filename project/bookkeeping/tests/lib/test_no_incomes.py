from types import SimpleNamespace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ...lib.no_incomes import NoIncomes

XYZ = [
    {"title": "X", "sum": 1},
    {"title": "Y", "sum": 2},
    {"title": "Z", "sum": 4},
]

EXPENSES = st.lists(
    st.fixed_dictionaries(
        {"title": st.sampled_from(["X", "Y", "Z"]), "sum": st.integers(-1000, 1000)}
    ),
    max_size=6,
)
SAVINGS = st.integers(-1000, 1000)
MARKED_TITLES = st.lists(st.sampled_from(["X", "Y", "Z"]), max_size=4)
MONTHS = st.integers(1, 24)


def _data(expenses, savings, marked_titles):
    return SimpleNamespace(
        account_sum=4,
        fund_sum=2,
        pension_sum=1,
        expenses=expenses,
        savings=savings,
        marked_titles=marked_titles,
    )


@pytest.fixture(name="no_incomes_data")
def fixture_data():
    return _data(XYZ, 0, [])


@given(expenses=EXPENSES, savings=SAVINGS, marked_titles=MARKED_TITLES, months=MONTHS)
def test_avg_expenses_halves_over_twice_the_months(
    expenses, savings, marked_titles, months
):
    data = _data(expenses, savings, marked_titles)

    actual = NoIncomes(data, 2 * months).avg_expenses

    assert actual == pytest.approx(NoIncomes(data, months).avg_expenses / 2)


@given(expenses=EXPENSES, savings=SAVINGS, marked_titles=MARKED_TITLES, months=MONTHS)
def test_avg_expenses_ignores_the_marked_titles(
    expenses, savings, marked_titles, months
):
    actual = NoIncomes(_data(expenses, savings, marked_titles), months).avg_expenses

    assert actual == NoIncomes(_data(expenses, savings, []), months).avg_expenses


def test_summary_lists_the_sums_with_the_months_each_lasts(no_incomes_data):
    no_incomes_data.savings = 2
    no_incomes_data.marked_titles = ["Z"]

    actual = NoIncomes(no_incomes_data, 6).summary

    assert [
        (str(row["title"]), row["money_fund"], row["money_fund_pension"], row["unit"])
        for row in actual
    ] == [
        ("Pinigai, €", 6, 7, "money"),
        ("Nekeičiant išlaidų, mėn", 4, 4.7, "months"),
        ("Sumažinus išlaidas, mėn", 12, 14, "months"),
    ]


@pytest.mark.parametrize(
    "expenses, savings, marked_titles, months, expect_avg, expect_cut",
    [
        pytest.param(
            [
                {"title": "Expense 1", "sum": 100},
                {"title": "Expense 2", "sum": 200},
                {"title": "Expense 3", "sum": 300},
            ],
            500,
            ["Expense 2"],
            12,
            (100 + 200 + 300 + 500) / 12,
            (200 + 500) / 12,
            id="standard-data",
        ),
        pytest.param(
            [{"title": "Expense 1", "sum": 100}],
            0,
            ["Null Expense"],
            1,
            100.0,
            0.0,
            id="marked-title-matches-no-expense",
        ),
        pytest.param(XYZ, 0, ["Z"], 1, 7, 4, id="zero-savings-leave-expenses-alone"),
        pytest.param(XYZ, 2, ["Z"], 1, 9, 6, id="cut-one-month"),
        pytest.param(XYZ, 2, ["Z"], 6, 9 / 6, 6 / 6, id="cut-six-months"),
        pytest.param(XYZ, 2, [], 1, 9, 2, id="no-expense-cut-one-month"),
        pytest.param(XYZ, 2, [], 6, 9 / 6, 2 / 6, id="no-expense-cut-six"),
        pytest.param(XYZ, 0, [], 1, 7, 0, id="zero-savings-one-month"),
        pytest.param(XYZ, 0, [], 6, 7 / 6, 0, id="zero-savings-six-months"),
    ],
)
def test_no_incomes_avg_and_cut_of_other_expenses(
    no_incomes_data, expenses, savings, marked_titles, months, expect_avg, expect_cut
):
    no_incomes_data.expenses = expenses
    no_incomes_data.savings = savings
    no_incomes_data.marked_titles = marked_titles

    obj = NoIncomes(no_incomes_data, months)

    assert obj.avg_expenses == expect_avg
    assert obj.cut_sum == expect_cut


def _months_rows(data, money, expenses_sum, marked_titles):
    data.account_sum = money
    data.fund_sum = 0
    data.pension_sum = 0
    data.expenses = [{"title": "X", "sum": expenses_sum}]
    data.marked_titles = marked_titles

    return [(row["money_fund"], row["unit"]) for row in NoIncomes(data, 1).summary[1:]]


# a months row reads the tenth it draws, a tie rounded up as the cell rounds
@pytest.mark.parametrize(
    "money, expenses_sum, figure",
    [
        pytest.param(10, 2, 5, id="normal"),
        pytest.param(10, 40, 0.3, id="a_tie"),
        # 0.35 is 0.34999… as a float: the tie is read off the figure's digits
        pytest.param(7, 20, 0.4, id="a_float_tie"),
        pytest.param(10, 300, 0, id="under_a_tenth"),
        pytest.param(10, -2, -5, id="negative"),
    ],
)
def test_a_months_row_divides_money_by_the_monthly_expenses_to_a_tenth(
    no_incomes_data, money, expenses_sum, figure
):
    rows = _months_rows(no_incomes_data, money, expenses_sum, [])

    assert rows == [(figure, "months"), (figure, "months")]


# no spending left has nothing to divide, so its months row is blank
@pytest.mark.parametrize(
    "expenses_sum, marked_titles, rows",
    [
        pytest.param(0, [], [(0, "blank"), (0, "blank")], id="zero_division"),
        pytest.param(2, ["X"], [(5, "months"), (0, "blank")], id="cut_to_nothing"),
    ],
)
def test_a_months_row_over_no_spending_is_blank(
    no_incomes_data, expenses_sum, marked_titles, rows
):
    assert _months_rows(no_incomes_data, 10, expenses_sum, marked_titles) == rows
