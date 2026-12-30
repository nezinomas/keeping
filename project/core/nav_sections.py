from typing import NamedTuple

from django.urls import reverse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _


class NavSection(NamedTuple):
    # its name in core/context.py's NAV_RULES
    key: str
    url_name: str
    name: Promise

    @property
    def url(self) -> str:
        return reverse(self.url_name)


# the main menu's second tier, and the phone menu's first group
NAV_OFTEN = (
    NavSection("expenses", "expenses:index", _("Expenses")),
    NavSection("incomes", "incomes:index", _("Incomes")),
    NavSection("transactions", "transactions:index", _("Transactions")),
    NavSection("drinks", "drinks:index", _("Drinks")),
    NavSection("counts", "counts:redirect", _("Counter")),
    NavSection("books", "books:index", _("Books")),
)

# the main menu's third tier, *More* holding what the bar has no room for, and the
# phone menu's second group
NAV_SOMETIMES = (
    NavSection("detailed", "bookkeeping:detailed", _("Detailed")),
    NavSection("savings", "savings:index", _("Savings")),
    NavSection("debts", "debts:index", _("Debts")),
    NavSection("plans", "plans:index", _("Plans")),
    NavSection("charts", "bookkeeping:summary", _("Charts")),
)

NAV_SETTINGS = NavSection("settings", "users:settings_index", _("Settings"))
