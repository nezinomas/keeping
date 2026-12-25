from django.urls import path, register_converter

from ..core.converters import DateConverter
from . import views
from .apps import APP_NAME
from .converters import SpanConverter
from .lib.span import FIVE

app_name = APP_NAME

register_converter(DateConverter, "date")
register_converter(SpanConverter, "span")

urlpatterns = [
    path("", views.TabOverview.as_view(), name="tab_overview"),
    path("bookkeeping/funds/", views.TabFunds.as_view(), name="tab_funds"),
    path("bookkeeping/balance/", views.TabBalance.as_view(), name="tab_balance"),
    path("bookkeeping/charts/", views.TabCharts.as_view(), name="tab_charts"),
    path(
        "set/balances/", views.RegenerateBalances.as_view(), name="regenerate_balances"
    ),
    path(
        "bookkeeping/accounts_worth/new/",
        views.AccountsWorthNew.as_view(),
        name="accounts_worth_new",
    ),
    path(
        "bookkeeping/savings_worth/new/",
        views.SavingsWorthNew.as_view(),
        name="savings_worth_new",
    ),
    path(
        "bookkeeping/pensions_worth/new/",
        views.PensionsWorthNew.as_view(),
        name="pensions_worth_new",
    ),
    path("detailed/", views.TabIncomes.as_view(), name="detailed"),
    path("detailed/incomes/", views.TabIncomes.as_view(), name="detailed_incomes"),
    path("detailed/savings/", views.TabSavings.as_view(), name="detailed_savings"),
    path("detailed/expenses/", views.TabExpenses.as_view(), name="detailed_expenses"),
    path(
        "detailed/expenses/<slug:type_slug>/",
        views.DetailedTable.as_view(),
        {"category": "expenses"},
        name="detailed_type",
    ),
    path("summary/", views.SummaryBalance.as_view(), {"span": FIVE}, name="summary"),
    path(
        "summary/balance/<span:span>/",
        views.SummaryBalance.as_view(),
        name="summary_balance",
    ),
    path(
        "summary/saved/<span:span>/",
        views.SummarySaved.as_view(),
        name="summary_saved",
    ),
    path(
        "summary/funds/<span:span>/",
        views.SummaryFunds.as_view(),
        name="summary_funds",
    ),
    path(
        "summary/expenses/<span:span>/",
        views.SummaryExpenses.as_view(),
        name="summary_expenses",
    ),
    path("month/", views.TabDays.as_view(), name="tab_days"),
    path("month/days/<int:month>/", views.TabDays.as_view(), name="month_days"),
    path("month/plan/", views.TabPlan.as_view(), name="tab_plan"),
    path("month/plan/<int:month>/", views.TabPlan.as_view(), name="month_plan"),
    path(
        "month/<date:date>/",
        views.ExpandDayExpenses.as_view(),
        name="expand_day_expenses",
    ),
]
