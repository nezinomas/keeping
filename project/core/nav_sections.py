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


# the sections in the app's order: a user moves them between the main menu's two groups
# (`User.menu_sometimes`), and these two are the groups of one who never chose
NAV_OFTEN = (
    NavSection("expenses", "expenses:index", _("Expenses")),
    NavSection("incomes", "incomes:index", _("Incomes")),
    NavSection("transactions", "transactions:index", _("Transactions")),
    NavSection("drinks", "drinks:index", _("Drinks")),
    NavSection("counts", "counts:redirect", _("Counter")),
    NavSection("books", "books:index", _("Books")),
)

NAV_SOMETIMES = (
    NavSection("detailed", "bookkeeping:detailed", _("Detailed")),
    NavSection("savings", "savings:index", _("Savings")),
    NavSection("debts", "debts:index", _("Debts")),
    NavSection("plans", "plans:index", _("Plans")),
    NavSection("charts", "bookkeeping:summary", _("Charts")),
)

NAV_SECTIONS = (*NAV_OFTEN, *NAV_SOMETIMES)

NAV_SETTINGS = NavSection("settings", "users:settings_index", _("Settings"))
