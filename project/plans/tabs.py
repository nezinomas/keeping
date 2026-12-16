from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME


class PlanTab(Tab):
    app = APP_NAME


TABS = Tabs(
    PlanTab("incomes", _("Incomes")),
    PlanTab("expenses", _("Expenses")),
    PlanTab("savings", _("Savings")),
    PlanTab("day", _("Sum per day")),
)
