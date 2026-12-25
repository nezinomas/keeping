from dataclasses import dataclass

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME
from .lib.span import FIVE, AnySpan


@dataclass(frozen=True)
class WrittenTab(Tab):
    """Its url name and template written out, not built from its name as core's."""

    app = APP_NAME
    url_name: str
    template: str

    @property
    def url(self) -> str:
        return reverse(self.url_name)

    @property
    def template_name(self) -> str:
        return self.template


DETAILED_TABS = Tabs(
    WrittenTab(
        "incomes",
        _("Incomes"),
        "bookkeeping:detailed_incomes",
        "bookkeeping/detailed/tab_table.html",
    ),
    WrittenTab(
        "savings",
        _("Savings"),
        "bookkeeping:detailed_savings",
        "bookkeeping/detailed/tab_table.html",
    ),
    WrittenTab(
        "expenses",
        _("Expenses"),
        "bookkeeping:detailed_expenses",
        "bookkeeping/detailed/tab_expenses.html",
    ),
)


class IndexTab(Tab):
    app = APP_NAME


INDEX_TABS = Tabs(
    IndexTab("overview", _("Overview")),
    IndexTab("funds", _("Funds")),
    IndexTab("balance", _("Balance")),
    IndexTab("charts", _("Charts")),
)


@dataclass(frozen=True)
class MonthTab(Tab):
    app = APP_NAME
    month_url_name: str

    def url_at(self, month: int) -> str:
        return reverse(self.month_url_name, args=[month])


MONTH_TABS = Tabs(
    MonthTab("days", _("Days"), "bookkeeping:month_days"),
    MonthTab("plan", _("Plan"), "bookkeeping:month_plan"),
)


@dataclass(frozen=True)
class SummaryTab(WrittenTab):
    """Links itself at a Span (`url_at`), at 5 years by default."""

    @property
    def url(self) -> str:
        return self.url_at(FIVE)

    def url_at(self, span: AnySpan) -> str:
        return reverse(self.url_name, args=[span])


SUMMARY_TABS = Tabs(
    SummaryTab(
        "balance",
        _("Incomes and expenses"),
        "bookkeeping:summary_balance",
        "bookkeeping/summary/tab_balance.html",
    ),
    SummaryTab(
        "saved",
        _("Incomes and savings"),
        "bookkeeping:summary_saved",
        "bookkeeping/summary/tab_saved.html",
    ),
    SummaryTab(
        "funds",
        _("Savings"),
        "bookkeeping:summary_funds",
        "bookkeeping/summary/tab_funds.html",
    ),
    SummaryTab(
        "expenses",
        _("Expenses"),
        "bookkeeping:summary_expenses",
        "bookkeeping/summary/tab_expenses.html",
    ),
)
