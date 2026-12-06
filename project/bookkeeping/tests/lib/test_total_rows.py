from types import SimpleNamespace

import pytest

from ...lib import total_rows

_PROFIT_FIELDS = ["incomes", "fee", "market_value", "profit_sum", "profit_proc"]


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
    ],
)
def test_total_row_sums_each_field(data, fields, expect):
    assert total_rows.total_row(data, fields=fields) == expect


def test_total_row_raises_on_a_row_without_a_column():
    with pytest.raises(KeyError, match="B"):
        total_rows.total_row([SimpleNamespace(A=1)], fields=["A", "B"])


def _fund_row(shows_profit, **values):
    return SimpleNamespace(shows_profit=shows_profit, **values)


@pytest.mark.parametrize(
    "data, expect",
    [
        pytest.param(
            [
                _fund_row(
                    True, incomes=100000, fee=5, market_value=110000, profit_sum=10000
                ),
                _fund_row(
                    False, incomes=50000, fee=7, market_value=20000, profit_sum=-30000
                ),
            ],
            {
                "incomes": 150000,
                "fee": 12,
                "market_value": 130000,
                "profit_sum": 10000,
                "profit_proc": 10.0,
                "profit_proc_signed": True,
                "shows_profit": True,
            },
            id="profit_of_the_shown_rows_the_rest_summed",
        ),
        pytest.param(
            [_fund_row(False, incomes=50000, fee=0, market_value=0, profit_sum=-3)],
            {
                "incomes": 50000,
                "fee": 0,
                "market_value": 0,
                "profit_sum": 0,
                "profit_proc": 0.0,
                "profit_proc_signed": False,
                "shows_profit": False,
            },
            id="no_row_shows_a_profit",
        ),
    ],
)
def test_funds_total_row(data, expect):
    assert total_rows.funds_total_row(data, fields=_PROFIT_FIELDS) == expect


# the base is what was paid in less what was switched; down to one cent it holds
@pytest.mark.parametrize(
    "switched_within, percent, signed",
    [
        pytest.param(100000, 7.6923076923, True, id="switched"),
        pytest.param(229999, 1000000.0, True, id="a-cent-left"),
        pytest.param(230000, 0.0, False, id="used_up"),
        pytest.param(300000, 0.0, False, id="more_than_paid_in"),
    ],
)
def test_funds_total_row_takes_the_switched_money_off_the_shown_base(
    switched_within, percent, signed
):
    data = [
        _fund_row(True, incomes=230000, fee=0, market_value=140000, profit_sum=10000),
    ]

    actual = total_rows.funds_total_row(
        data, fields=_PROFIT_FIELDS, switched_within=switched_within
    )

    assert actual == {
        "incomes": 230000,
        "fee": 0,
        "market_value": 140000,
        "profit_sum": 10000,
        "profit_proc": pytest.approx(percent),
        "profit_proc_signed": signed,
        "shows_profit": True,
    }
