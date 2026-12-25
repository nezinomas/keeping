from datetime import date

import pytest

from ....core.tests.utils import count_queries
from ....pensions.tests.factories import (
    PensionBalanceFactory,
    PensionFactory,
    PensionTypeFactory,
)
from ....savings.models import SavingType
from ....savings.tests.factories import SavingBalanceFactory, SavingTypeFactory
from ....transactions.tests.factories import SavingChangeFactory
from ...lib.span import ALL
from ...services import savings, summary_funds
from ..factories import PensionWorthFactory
from ..helper import quiet_build
from ..signals.helpers import (
    YEAR,
    buy,
    sell,
    worth,
    worth_date,
)

pytestmark = pytest.mark.django_db


def _chart(user, pointer="funds"):
    charts = summary_funds.load_service(user, date(YEAR, 12, 31), ALL)["charts"]
    return next(chart for chart in charts if chart["id"] == pointer)


def _figures(chart):
    """YEAR's figures, none when the chart does not draw it."""
    if YEAR not in chart["categories"]:
        return {}
    i = chart["categories"].index(YEAR)
    return {
        "total": chart["total"][i],
        "profit": chart["profit"][i],
        "invested": chart["invested"][i],
        "proc": chart["proc"][i],
    }


def _worth_only():
    fund = SavingTypeFactory(title="Fund")
    buy(fund, 100000)
    worth(fund, 120000)


def _worth_after_a_sell():
    fund = SavingTypeFactory(title="Fund")
    buy(fund, 100000)
    sell(fund, 40000)
    worth(fund, 70000)


def _a_stale_and_a_fresh_fund():
    stale = SavingTypeFactory(title="Stale")
    buy(stale, 100000)
    worth(stale, 100000, month=3, day=1)
    sell(stale, 40000)
    fresh = SavingTypeFactory(title="Fresh")
    buy(fresh, 50000)
    worth(fresh, 60000)


def _a_pension_with_a_worth_and_one_without():
    shown = PensionTypeFactory(title="Shown")
    hidden = PensionTypeFactory(title="Hid")
    PensionFactory(pension_type=shown, price=10000, fee=0, date=date(YEAR, 1, 1))
    PensionFactory(pension_type=hidden, price=5000, fee=0, date=date(YEAR, 1, 1))
    PensionWorthFactory(
        pension_type=shown,
        price=12000,
        date=worth_date(),
    )


def _another_journals_worths(journal):
    """After the syncs, which would delete them."""
    fund = SavingTypeFactory(title="Their fund", journal=journal)
    SavingBalanceFactory(saving_type=fund, year=YEAR, sold_since_check=0)
    pension = PensionTypeFactory(title="Their pension", journal=journal)
    PensionBalanceFactory(pension_type=pension, year=YEAR, sold_since_check=0)


def _money_from_another_type():
    a, b, c = (SavingTypeFactory(title=t, type="funds") for t in "ABC")
    shares = SavingTypeFactory(title="S", type="shares")
    buy(a, 30000)
    buy(shares, 10000)
    for source, target, price, month in [
        (a, b, 10000, 6),
        (shares, b, 10000, 6),
        (b, c, 20000, 7),
    ]:
        SavingChangeFactory(
            from_account=source,
            to_account=target,
            price=price,
            fee=0,
            date=date(YEAR, month, 1),
        )
    worth(a, 20000)
    worth(c, 22000)


@pytest.mark.parametrize(
    "seed, pointer, figures",
    [
        pytest.param(
            _worth_only,
            "funds",
            {"total": 120000, "profit": 20000, "invested": 100000, "proc": 20.0},
            id="no_sell_or_switch",
        ),
        pytest.param(
            _worth_after_a_sell,
            "funds",
            {"total": 70000, "profit": 10000, "invested": 60000, "proc": 10.0},
            id="after_a_sell",
        ),
        pytest.param(
            _a_stale_and_a_fresh_fund,
            "funds",
            {"total": 60000, "profit": 10000, "invested": 50000, "proc": 20.0},
            id="stale_worth_left_out",
        ),
        pytest.param(
            _a_pension_with_a_worth_and_one_without,
            "pensions2",
            {"total": 12000, "profit": 2000, "invested": 10000, "proc": 20.0},
            id="pension_without_a_worth_left_out",
        ),
        # money switched in from another type is outside the funds chart
        *(
            pytest.param(
                _money_from_another_type,
                pointer,
                {"total": 42000, "profit": 2000, "invested": 40000, "proc": 5.0},
                id=f"money_from_another_type-{pointer}",
            )
            for pointer in ("funds", "funds_shares")
        ),
    ],
)
def test_a_chart_sums_total_profit_invested_and_proc_of_the_rows_that_show_a_profit(
    main_user, second_user, seed, pointer, figures
):
    with quiet_build(main_user):
        seed()
    _another_journals_worths(second_user.journal)

    assert _figures(_chart(main_user, pointer)) == figures


def _switch_scene():
    a, b = SavingTypeFactory(title="A"), SavingTypeFactory(title="B")
    buy(a, 100000)
    SavingChangeFactory(
        from_account=a, to_account=b, price=40000, fee=0, date=date(YEAR, 6, 1)
    )
    worth(a, 70000)
    worth(b, 45000)


@pytest.mark.parametrize("pointer", ["funds", "funds_shares", "funds_shares_pensions"])
def test_the_funds_charts_take_a_switch_off_their_percent_as_the_funds_table_does(
    main_user, pointer
):
    with quiet_build(main_user):
        _switch_scene()

    table = savings.load_service(main_user, YEAR).total_row.profit_proc
    chart = _figures(_chart(main_user, pointer))

    assert chart["proc"] == round(table, 1) == 15.0


def _grow(years):
    """Adds the funds of each of the last `years` years not yet there."""
    for k in range(years):
        year = YEAR - k
        if SavingType.objects.filter(title=f"A{year}").exists():
            continue
        a = SavingTypeFactory(title=f"A{year}")
        closed = SavingTypeFactory(title=f"C{year}", closed=year)
        c = SavingTypeFactory(title=f"T{year}")
        stale = SavingTypeFactory(title=f"S{year}")
        buy(a, 100000, when=date(year, 1, 1))
        buy(closed, 20000, when=date(year, 1, 1))
        SavingChangeFactory(
            from_account=a, to_account=closed, price=40000, date=date(year, 2, 1)
        )
        SavingChangeFactory(
            from_account=closed, to_account=c, price=70000, date=date(year, 3, 1)
        )
        worth(a, 70000, year=year)
        worth(c, 80000, year=year)
        buy(stale, 1000, when=date(year, 1, 1))
        worth(stale, 1000, month=3, day=1, year=year)
        sell(stale, 100, when=date(year, 6, 1))


def _queries(user, years):
    with quiet_build(user):
        _grow(years)
    return count_queries(lambda: _chart(user))


def test_the_chart_queries_do_not_grow_with_the_years(main_user):
    two = _queries(main_user, 2)
    four = _queries(main_user, 4)

    assert two == four
