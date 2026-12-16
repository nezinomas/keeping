from dataclasses import dataclass

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME


@dataclass(frozen=True)
class DetailedTab(Tab):
    app = APP_NAME
    template: str

    @property
    def url(self) -> str:
        return reverse(f"bookkeeping:detailed_{self.name}")

    @property
    def template_name(self) -> str:
        return f"{self.app}/detailed/tab_{self.template}.html"


DETAILED_TABS = Tabs(
    DetailedTab("incomes", _("Incomes"), "table"),
    DetailedTab("savings", _("Savings"), "table"),
    DetailedTab("expenses", _("Expenses"), "expenses"),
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
