from datetime import date, timedelta

import pytest

from ....core.tests.utils import count_queries
from ....incomes.tests.factories import IncomeFactory
from ....savings.models import SavingType
from ....savings.tests.factories import SavingTypeFactory
from ...services.forecast.presenters import load_service as forecast_load_service
from ...services.month.presenters import PlanasPresenter, load_days, load_plan
from ...services.month.providers import MonthDataProvider
from ...services.no_incomes import Marks
from ...services.no_incomes import load_service as no_incomes_load_service
from ...services.wealth import Wealth
from ..helper import quiet_build
from ..signals.helpers import buy

pytestmark = pytest.mark.django_db

ACCOUNT = SavingType.FeeSource.ACCOUNT
INVESTMENT = SavingType.FeeSource.INVESTMENT


def _purchase(fee_source, title="Fund", day=date(1999, 1, 1), price=200, fee=3):
    buy(SavingTypeFactory(title=title, fee_source=fee_source), price, fee, when=day)


TODAY = date(1999, 1, 1)
FORECAST_TODAY = date(1999, 1, 15)
NO_INCOMES_TODAY = date(1999, 6, 1)
NO_WEALTH = Wealth(accounts=0, funds=0, pension_kind_funds=0, pension_funds=0)
JAN_1, FEB_1, MAY_10 = date(1999, 1, 1), date(1999, 2, 1), date(1999, 5, 10)


def _planas_fact(user):
    provider = MonthDataProvider(user, 1999, 1)
    presenter = PlanasPresenter(
        provider.year, provider.month, provider.planas_data(), TODAY
    )
    return presenter.fact_state


def _month_balance(user):
    return [_planas_fact(user).balance]


def _month_savings(user):
    return [
        _planas_fact(user).saving,
        load_days(user, 1999, 1, TODAY)["day_table"]["total_row"]["savings"],
    ]


def _forecast_end_balance(user):
    return [forecast_load_service(user, 1999, FORECAST_TODAY)[1].value]


def _no_incomes_spend(user):
    user.journal.unnecessary_savings = True
    user.journal.save()
    marks = Marks.of_journal(user.journal)
    actual = no_incomes_load_service(user, NO_INCOMES_TODAY, NO_WEALTH, marks, months=1)
    return [actual["avg_expenses"], actual["save_sum"]]


@pytest.mark.parametrize(
    "read, fee_source, day, price, figures",
    [
        (_month_balance, ACCOUNT, JAN_1, 200, [797]),
        (_month_balance, INVESTMENT, JAN_1, 200, [800]),
        (_month_balance, ACCOUNT, FEB_1, 200, [1000]),
        (_month_savings, ACCOUNT, JAN_1, 200, [200, 200]),
        (_forecast_end_balance, ACCOUNT, JAN_1, 200, [797]),
        (_forecast_end_balance, INVESTMENT, JAN_1, 200, [800]),
        (_forecast_end_balance, ACCOUNT, JAN_1, 0, [997]),
        (_no_incomes_spend, ACCOUNT, MAY_10, 200, [203, 203]),
        (_no_incomes_spend, INVESTMENT, MAY_10, 200, [200, 200]),
    ],
    ids=[
        "month-account",
        "month-investment",
        "month-another_month",
        "month-savings_stay_the_purchase_price",
        "forecast-account",
        "forecast-investment",
        "forecast-fee_with_no_price",
        "no_incomes-account",
        "no_incomes-investment",
    ],
)
def test_a_fee_counts_only_when_the_account_is_charged(
    main_user, read, fee_source, day, price, figures
):
    with quiet_build(main_user):
        IncomeFactory(date=JAN_1, price=1000)
        _purchase(fee_source, day=day, price=price)

    assert read(main_user) == figures


@pytest.mark.parametrize(
    "load, day, user_month, unnecessary_savings",
    [
        pytest.param(
            lambda user: load_days(user, 1999, 1, TODAY),
            TODAY,
            1,
            False,
            id="month_days",
        ),
        pytest.param(
            lambda user: load_plan(user, 1999, 1, TODAY),
            TODAY,
            1,
            False,
            id="month_plan",
        ),
        pytest.param(
            lambda user: forecast_load_service(user, 1999, FORECAST_TODAY),
            TODAY,
            12,
            False,
            id="forecast",
        ),
        pytest.param(
            lambda user: no_incomes_load_service(
                user, NO_INCOMES_TODAY, NO_WEALTH, Marks.of_journal(user.journal)
            ),
            date(1999, 5, 10),
            12,
            True,
            id="no_incomes",
        ),
    ],
)
def test_query_count_does_not_grow(
    main_user, load, day, user_month, unnecessary_savings
):
    main_user.month = user_month
    main_user.journal.unnecessary_savings = unnecessary_savings
    main_user.journal.save()

    with quiet_build(main_user):
        for i in range(2):
            _purchase(ACCOUNT, title=f"T{i}", day=day + timedelta(days=i))
    two = count_queries(lambda: load(main_user))

    with quiet_build(main_user):
        for i in range(2, 6):
            _purchase(ACCOUNT, title=f"T{i}", day=day + timedelta(days=i))

    assert count_queries(lambda: load(main_user)) == two
