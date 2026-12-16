from django.utils.translation import gettext_lazy as _

from ..core.tabs import Tab, Tabs
from .apps import APP_NAME


class SavingTab(Tab):
    app = APP_NAME


TABS = Tabs(
    SavingTab("savings", _("Savings")),
    SavingTab("funds", _("Funds")),
    SavingTab("pensions", _("II stage")),
    SavingTab("pension_funds", _("II stage funds")),
)
