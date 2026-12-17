from types import SimpleNamespace

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib import total_rows

_ZEROS = dict.fromkeys(total_rows.FUNDS_TABLE_FIELDS, 0)


class _ComputedRow:
    """A row that works out its `doubled`, as a model's property does."""

    paid = 1

    @property
    def doubled(self):
        return self.paid * 2


@pytest.mark.parametrize(
    "data, fields, expect",
    [
        pytest.param(
            [SimpleNamespace(x=111, A=1, B=2), SimpleNamespace(x=222, A=1, B=2)],
            ["A", "B"],
            {"A": 2, "B": 4},
            id="sums_only_the_named_fields",
        ),
        pytest.param([], ["A", "B"], {"A": 0, "B": 0}, id="zero_without_rows"),
        pytest.param(
            [
                SimpleNamespace(incomes=100, sold=0, profit_sum=200),
                SimpleNamespace(incomes=50, sold=100, profit_sum=100),
            ],
            ["incomes", "profit_sum", "sold"],
            {"incomes": 150, "profit_sum": 300, "sold": 100},
            id="a_zero_adds_nothing",
        ),
        pytest.param(
            [_ComputedRow(), _ComputedRow()],
            ["paid", "doubled"],
            {"paid": 2, "doubled": 4},
            id="a_field_the_row_works_out",
        ),
    ],
)
def test_total_row_sums_each_field(data, fields, expect):
    assert total_rows.total_row(data, fields=fields) == expect


def test_total_row_raises_on_a_row_without_a_column():
    with pytest.raises(AttributeError, match="B"):
        total_rows.total_row([SimpleNamespace(A=1)], fields=["A", "B"])


def _fund_row(shows_profit, **values):
    return SimpleNamespace(shows_profit=shows_profit, **_ZEROS | values)


def _funds_total(**values):
    return total_rows.FundsTotal(**_ZEROS | values)


_SHOWN_AND_HIDDEN = [
    _fund_row(True, incomes=100000, fee=5, market_value=110000, profit_sum=10000),
    _fund_row(False, incomes=50000, fee=7, market_value=20000, profit_sum=-30000),
]
_SWITCHED = [
    _fund_row(True, incomes=230000, fee=0, market_value=140000, profit_sum=10000),
]


def _switched_total(percent):
    return _funds_total(
        incomes=230000,
        fee=0,
        market_value=140000,
        profit_sum=10000,
        profit_proc=pytest.approx(percent),
        shows_profit=True,
    )


# every field summed over all rows; the profit and its % only over the rows showing
# one, the %'s base less the money it is told was switched within the table
@pytest.mark.parametrize(
    "data, switched_within, expect",
    [
        pytest.param(
            _SHOWN_AND_HIDDEN,
            0,
            _funds_total(
                incomes=150000,
                fee=12,
                market_value=130000,
                profit_sum=10000,
                profit_proc=10.0,
                shows_profit=True,
            ),
            id="profit_of_the_shown_rows_the_rest_summed",
        ),
        pytest.param(
            [_fund_row(False, incomes=50000, fee=0, market_value=0, profit_sum=-3)],
            0,
            _funds_total(
                incomes=50000,
                fee=0,
                market_value=0,
                profit_sum=0,
                profit_proc=0.0,
                shows_profit=False,
            ),
            id="no_row_shows_a_profit",
        ),
        pytest.param(_SWITCHED, 100000, _switched_total(7.6923076923), id="switched"),
        pytest.param(_SWITCHED, 229999, _switched_total(1000000.0), id="a-cent-left"),
        pytest.param(_SWITCHED, 230000, _switched_total(0.0), id="used_up"),
    ],
)
def test_funds_total_row(data, switched_within, expect):
    actual = total_rows.funds_total_row(data, switched_within=switched_within)

    assert actual == expect


# more switched out than the shown rows paid in (`used_up` is the edge): no base
@given(switched_within=st.integers(min_value=230001, max_value=10**9))
@example(switched_within=300000)
def test_a_funds_total_switched_past_its_base_reads_a_0_percent(switched_within):
    actual = total_rows.funds_total_row(_SWITCHED, switched_within=switched_within)

    assert actual == _switched_total(0.0)
