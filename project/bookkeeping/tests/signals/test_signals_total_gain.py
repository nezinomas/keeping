from datetime import date

import pytest

from ....bookkeeping.tests.factories import PensionWorthFactory
from ....bookkeeping.tests.helper import quiet_build
from ....core.tests.utils import count_queries
from ....pensions.tests.factories import PensionFactory, PensionTypeFactory
from ....savings.models import SavingBalance
from ....savings.tests.factories import SavingTypeFactory
from ....transactions.tests.factories import SavingChangeFactory
from .helpers import (
    YEAR,
    balance,
    buy,
    resync_queries,
    sell,
    switch_out,
    worth,
    worth_date,
)

pytestmark = pytest.mark.django_db


# ----------------------------------------------------------------------------
#                                          total gain: market value + taken out
# ----------------------------------------------------------------------------
def _partly_sold(fund):
    buy(fund, 100000)
    worth(fund, 120000, month=3, day=1)
    sell(fund, 60000)
    worth(fund, 60000)


def _sold_whole_with_fees(fund):
    buy(fund, 100000, fee=1000)
    sell(fund, 95000, fee=5000)
    worth(fund, 0)


def _partly_sold_without_a_worth(fund):
    buy(fund, 100000, fee=1000)
    sell(fund, 40000)


@pytest.mark.parametrize(
    "seed, expected",
    [
        pytest.param(_partly_sold, (60000, 60000, 20000, 20.0), id="partly-sold"),
        pytest.param(
            _sold_whole_with_fees, (95000, 0, -6000, -6.0), id="sold-whole-with-fees"
        ),
        pytest.param(
            _partly_sold_without_a_worth,
            (40000, 0, -61000, -61.0),
            id="partly-sold-without-a-worth",
        ),
    ],
)
def test_an_open_funds_gain_counts_the_money_taken_out(seed, expected):
    fund = SavingTypeFactory(title="Fund")

    seed(fund)

    actual = balance(fund)
    assert (
        actual.sold,
        actual.market_value,
        actual.profit_sum,
        actual.profit_proc,
    ) == expected


def test_switch_moves_the_gain_to_the_fund_it_left(main_user):
    with quiet_build(main_user):
        a = SavingTypeFactory(title="A")
        buy(a, 100000)
        worth(a, 130000, month=3, day=1)
        b = switch_out(a, 130000, date(YEAR, 6, 1)).to_account
        worth(b, 140000)
    worth(a, 0)

    assert (balance(a).profit_sum, balance(b).profit_sum) == (30000, 10000)


# ----------------------------------------------------------------------------
#                                                                    close year
# ----------------------------------------------------------------------------
def _closed_after_the_sell(user):
    with quiet_build(user):
        fund = SavingTypeFactory(title="Fund")
        buy(fund, 100000, fee=1000)
        sell(fund, 110000)
        worth(fund, 110000)

    fund.closed = YEAR
    fund.save()
    return fund


def _closed_with_the_worth_after_a_switch_last_year(user):
    with quiet_build(user):
        fund = SavingTypeFactory(title="Fund")
        buy(fund, 100000, when=date(YEAR - 1, 1, 1))
        switch_out(fund, 110000, date(YEAR - 1, 6, 1))
        fund.closed = YEAR
        fund.save()
    worth(fund, 110000)
    return fund


@pytest.mark.parametrize(
    "arrange, expected",
    [
        pytest.param(
            _closed_after_the_sell,
            (100000, 1000, 110000, 0, 0, 9000, 9.0),
            id="closed-after-the-sell",
        ),
        pytest.param(
            _closed_with_the_worth_after_a_switch_last_year,
            (100000, 0, 110000, 0, 0, 10000, 10.0),
            id="sold-last-year-by-a-switch",
        ),
    ],
)
def test_a_closed_fund_that_was_sold_reads_no_market_value_in_its_close_year(
    main_user, arrange, expected
):
    fund = arrange(main_user)

    actual = balance(fund)
    assert (
        actual.incomes,
        actual.fee,
        actual.sold,
        actual.sold_fee,
        actual.market_value,
        actual.profit_sum,
        actual.profit_proc,
    ) == expected


# ----------------------------------------------------------------------------
#                                                a row with nothing taken out
# ----------------------------------------------------------------------------
def _no_worth(fund):
    buy(fund, 10000, when=date(1999, 1, 1))


def _worth_below_cost(fund):
    buy(fund, 10000, fee=100, when=date(1999, 1, 1))
    worth(fund, 9000, year=1999)


def _fee_only_without_worth(fund):
    buy(fund, 0, fee=100, when=date(1999, 1, 1))


def _fee_only_with_worth(fund):
    buy(fund, 0, fee=100, when=date(1999, 1, 1))
    worth(fund, 500, year=1999)


def _several_years(fund):
    buy(fund, 10000, fee=100, when=date(1998, 1, 1))
    buy(fund, 5000, fee=50, when=date(1999, 1, 1))
    worth(fund, 16000, year=1999)


@pytest.mark.parametrize(
    "seed, expected",
    [
        pytest.param(
            _no_worth,
            [(1999, 0, -10000, 0.0), (2000, 0, -10000, 0.0)],
            id="no_worth",
        ),
        pytest.param(
            _worth_below_cost,
            [(1999, 0, -1100, -11.0), (2000, 0, -1100, -11.0)],
            id="worth_below_cost",
        ),
        pytest.param(
            _fee_only_without_worth,
            [(1999, 0, -100, 0.0), (2000, 0, -100, 0.0)],
            id="fee_only_without_worth",
        ),
        pytest.param(
            _fee_only_with_worth,
            [(1999, 0, 400, 0.0), (2000, 0, 400, 0.0)],
            id="fee_only_with_worth",
        ),
        pytest.param(
            _several_years,
            [
                (1998, 0, -10100, 0.0),
                (1999, 0, 850, pytest.approx(5.6667, abs=0.0001)),
                (2000, 0, 850, pytest.approx(5.6667, abs=0.0001)),
            ],
            id="several_years",
        ),
    ],
)
def test_a_gain_with_nothing_taken_out_is_the_worth_less_the_money_paid_in(
    seed, expected
):
    fund = SavingTypeFactory(title="Fund")

    seed(fund)

    rows = SavingBalance.objects.filter(saving_type=fund).order_by("year")
    assert [*rows.values_list("year", "sold", "profit_sum", "profit_proc")] == expected


# ----------------------------------------------------------------------------
#                                                                   query count
# ----------------------------------------------------------------------------
def _fund_with_worth(title):
    fund = SavingTypeFactory(title=title)
    buy(fund, 100000, fee=10)
    worth(fund, 90000)
    return fund


def _close_with_a_sell_after_a_switch_in(closed, other):
    closed.closed = YEAR
    closed.save()
    sell(closed, 50000)
    SavingChangeFactory(
        from_account=other,
        to_account=closed,
        price=1000,
        fee=0,
        date=date(YEAR, 5, 1),
    )


def _funds_closed_by_a_sell_after_a_switch_in(first, count):
    for i in range(first, first + count):
        _close_with_a_sell_after_a_switch_in(
            _fund_with_worth(f"Closed {i}"), _fund_with_worth(f"Other {i}")
        )


def _funds_with_moves(first, count):
    for i in range(first, first + count):
        fund = SavingTypeFactory(title=f"M{i}")
        buy(fund, 100000)
        worth(fund, 100000, month=3, day=1)
        sell(fund, 1000, when=date(YEAR, 6, 1))
        switch_out(fund, 1000, date(YEAR, 7, 1))


def _save_queries(type_):
    return count_queries(type_.save)


def _pension_with_worth(title):
    pension = PensionTypeFactory(title=title)
    PensionFactory(pension_type=pension, price=10000, fee=0, date=date(YEAR, 1, 1))
    PensionWorthFactory(pension_type=pension, price=11000, date=worth_date())
    return pension


@pytest.mark.parametrize(
    "build",
    [_fund_with_worth, _pension_with_worth],
    ids=["saving_type", "pension_type"],
)
def test_saving_a_type_query_count_does_not_grow_with_the_types(main_user, build):
    with quiet_build(main_user):
        types = [build(f"T{i}") for i in range(2)]
    few = _save_queries(types[0])

    with quiet_build(main_user):
        types += [build(f"T{i}") for i in range(2, 6)]
    many = _save_queries(types[0])

    assert many == few


@pytest.mark.parametrize(
    "build_few, build_more",
    [
        pytest.param(
            lambda: _funds_closed_by_a_sell_after_a_switch_in(0, 2),
            lambda: _funds_closed_by_a_sell_after_a_switch_in(2, 2),
            id="closed-by-a-sell-after-a-switch-in",
        ),
        pytest.param(
            lambda: _funds_with_moves(0, 2),
            lambda: _funds_with_moves(2, 2),
            id="moves-out",
        ),
    ],
)
def test_resync_query_count_does_not_grow_with_the_funds(
    main_user, build_few, build_more
):
    with quiet_build(main_user):
        build_few()
    few = resync_queries(main_user)

    with quiet_build(main_user):
        build_more()
    many = resync_queries(main_user)

    assert many == few
