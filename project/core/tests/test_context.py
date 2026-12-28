from datetime import date

import pytest
import time_machine
from django.contrib.auth.models import AnonymousUser

from ..context import context_month, context_months, nav_active, yday, years
from .utils import MONTH_NAMES

pytestmark = pytest.mark.django_db


@time_machine.travel("2006-01-01")
@pytest.mark.parametrize(
    "first_record, expect",
    [
        (date(2005, 2, 3), [2007, 2006, 2005]),
        (date(2004, 2, 3), [2007, 2006, 2005, 2004]),
    ],
)
def test_years_run_from_the_first_record_to_next_year(
    fake_request, first_record, expect
):
    fake_request.user.journal.first_record = first_record

    assert years(fake_request) == {"years": expect}


@time_machine.travel("2020-6-6")
@pytest.mark.parametrize(
    "year, expect",
    [
        (1999, {"yday": 365, "ydays": 365, "year_is_current": False}),
        (2016, {"yday": 366, "ydays": 366, "year_is_current": False}),
        (2020, {"yday": 158, "ydays": 366, "year_is_current": True}),
        (2021, {"yday": 0, "ydays": 365, "year_is_current": False}),
    ],
)
def test_yday_follows_the_users_year(fake_request, year, expect):
    fake_request.user.year = year

    assert yday(fake_request) == expect


# each context function reads the user's own year or remembered month
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "user, context, expect",
    [
        pytest.param(
            {"year": 1998},
            context_months,
            {"context_months": [date(1998, m, 1) for m in range(1, 13)]},
            id="months_of_the_year",
        ),
        pytest.param(
            {"month": 3},
            context_month,
            {"remembered_month_name": "Kovas", "month_names": MONTH_NAMES},
            id="month_3",
        ),
        pytest.param(
            {"month": 12},
            context_month,
            {"remembered_month_name": "Gruodis", "month_names": MONTH_NAMES},
            id="month_12",
        ),
    ],
)
def test_a_users_context_reads_what_they_chose(main_user, rf, user, context, expect):
    vars(main_user).update(user)
    request = rf.get("/")
    request.user = main_user

    assert context(request) == expect


@pytest.mark.parametrize(
    "context, expect",
    [
        pytest.param(years, {"years": []}, id="years"),
        pytest.param(context_months, {"context_months": []}, id="context_months"),
        pytest.param(
            context_month,
            {"remembered_month_name": "", "month_names": []},
            id="context_month",
        ),
    ],
)
def test_an_anonymous_users_context_is_empty(rf, context, expect):
    request = rf.get("/")
    request.user = AnonymousUser()

    assert context(request) == expect


@pytest.mark.parametrize(
    "path, expect",
    [
        pytest.param("/", {"bookkeeping"}, id="year_menu_on_the_root"),
        pytest.param("/bookkeeping/funds/", {"bookkeeping"}, id="index_funds_tab"),
        pytest.param("/bookkeeping/balance/", {"bookkeeping"}, id="index_balance_tab"),
        pytest.param("/bookkeeping/charts/", {"bookkeeping"}, id="index_charts_tab"),
        pytest.param(
            "/bookkeeping/accounts_worth/new/", set(), id="index_tab_exact_path"
        ),
        pytest.param("/detailed/", {"detailed"}, id="detailed_not_the_index"),
        pytest.param("/month/", {"month"}, id="month"),
        pytest.param("/month/days/3/", {"month"}, id="month_days_tab"),
        pytest.param("/month/plan/", {"month"}, id="month_plan_tab"),
        pytest.param("/month/1999-01-01/", {"month"}, id="month_opened_day"),
        pytest.param("/monthly/", set(), id="month_within_its_own_path"),
        pytest.param("/detailed/expenses/", {"detailed"}, id="detailed_not_expenses"),
        pytest.param("/expenses/data/all/", {"expenses"}, id="expenses_tab"),
        pytest.param("/summary/expenses/all/", {"charts"}, id="charts_not_expenses"),
        pytest.param("/summary/", {"charts"}, id="charts_root"),
        pytest.param("/summary/balance/5/", {"charts"}, id="charts_at_a_span"),
        pytest.param("/summary/balance/all/", {"charts"}, id="charts_at_all_years"),
        pytest.param(
            "/summary/expenses/5/", {"charts"}, id="charts_not_expenses_at_a_span"
        ),
        pytest.param("/plans/expenses/", {"plans"}, id="plans_not_expenses"),
        pytest.param("/incomes/", {"incomes"}, id="incomes"),
        pytest.param("/incomes/data/", set(), id="incomes_tab_exact_path"),
        pytest.param("/transactions/", {"transactions"}, id="transactions"),
        pytest.param("/savings/funds/", {"savings"}, id="savings_page"),
        pytest.param("/summary/funds/5/", {"charts"}, id="charts_not_savings"),
        pytest.param("/plans/savings/", {"plans"}, id="plans_not_savings"),
        pytest.param("/detailed/savings/", {"detailed"}, id="detailed_not_savings"),
        pytest.param(
            "/transactions/accounts/", {"transactions"}, id="transactions_tab"
        ),
        pytest.param("/debts/", {"debts"}, id="debts"),
        pytest.param("/debts/borrow/", {"debts"}, id="debts_borrow_tab"),
        pytest.param("/books/data/all/", {"books"}, id="books_tab"),
        pytest.param("/drinks/", {"drinks"}, id="drinks"),
        pytest.param("/drinks/data/", set(), id="drinks_tab_exact_path"),
        pytest.param("/counts/1/", {"counts"}, id="counts"),
        pytest.param("/settings/users/", {"settings"}, id="settings"),
    ],
)
def test_nav_active_names_the_items_a_path_lights(rf, path, expect):
    assert nav_active(rf.get(path)) == {"nav_active": expect}
