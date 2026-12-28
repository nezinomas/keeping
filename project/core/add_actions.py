from dataclasses import dataclass

from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy


@dataclass(frozen=True)
class AddAction:
    """What one button adds: `label` is its pill's word, `listed` the launcher's,
    `short` the one for a narrow place. `group` is its launcher group, "" when the
    launcher leaves it out; `page` marks a page's link, not a form. `tab` is its
    url's last arg, the Tab's name, when the page does not name its open one."""

    url_name: str
    label: str | Promise
    args: tuple[str, ...] = ()
    tab: str = ""
    listed: str | Promise = ""
    short: str | Promise = ""
    group: str = ""
    page: bool = False
    # reversed by the `add_action` tag, which has the page's args
    url: str = ""


# the launcher's rows first, in its order: a phone draws the first two as tiles
ADD_ACTIONS = {
    "expense": AddAction(
        "expenses:new",
        _("Add expense"),
        listed=pgettext_lazy("expenses button", "Expenses"),
        short=_("Expenses"),
        group="entry",
    ),
    "drink": AddAction(
        "drinks:new",
        pgettext_lazy("drinks button", "Drinks"),
        tab="index",
        listed=pgettext_lazy("drink button", "Drinks"),
        short=_("Drinks"),
        group="entry",
    ),
    "income": AddAction(
        "incomes:new",
        _("Add income"),
        listed=pgettext_lazy("incomes button", "Incomes"),
        short=_("Incomes"),
        group="entry",
    ),
    "transaction": AddAction(
        "transactions:new",
        _("Add transaction"),
        listed=pgettext_lazy("transactions button", "Transactions"),
        short=_("Transactions"),
        group="entry",
    ),
    "saving": AddAction(
        "savings:new",
        _("Add saving"),
        listed=pgettext_lazy("savings button", "Savings"),
        short=_("Savings"),
        group="entry",
    ),
    "lend": AddAction(
        "debts:new",
        pgettext_lazy("lend button", "Lend"),
        args=("lend",),
        listed=pgettext_lazy("lend button", "Lend"),
        group="entry",
    ),
    "borrow": AddAction(
        "debts:new",
        pgettext_lazy("borrow button", "Borrow"),
        args=("borrow",),
        listed=pgettext_lazy("borrow button", "Borrow"),
        group="entry",
    ),
    "account": AddAction(
        "accounts:new",
        _("Add account"),
        listed=pgettext_lazy("account button", "Account"),
        group="line",
    ),
    "income_type": AddAction(
        "incomes:type_new",
        _("Add income type"),
        listed=pgettext_lazy("income type button", "Incomes type"),
        group="line",
    ),
    "expense_type": AddAction(
        "expenses:type_new",
        _("Add expense type"),
        listed=pgettext_lazy("expenses type button", "Expenses type"),
        group="line",
    ),
    "expense_name": AddAction(
        "expenses:name_new",
        _("Add expense name"),
        listed=pgettext_lazy("expenses name button", "Expenses name"),
        group="line",
    ),
    "fund": AddAction(
        "savings:type_new",
        _("Add fund"),
        listed=pgettext_lazy("fund button", "Fund"),
        group="line",
    ),
    "counter": AddAction(
        "counts:type_new",
        _("Add counter"),
        listed=pgettext_lazy("counter button", "Counter"),
        group="line",
    ),
    "import_receipt": AddAction("expenses:import", _("Import receipt"), page=True),
    "accounts_worth": AddAction("bookkeeping:accounts_worth_new", _("Accounts fact")),
    "savings_worth": AddAction("bookkeeping:savings_worth_new", _("Funds fact")),
    "pensions_worth": AddAction("bookkeeping:pensions_worth_new", _("Pensions fact")),
    "book": AddAction("books:new", _("Add book")),
    "lend_return": AddAction("debts:return_new", _("Add return"), args=("lend",)),
    "borrow_return": AddAction("debts:return_new", _("Add return"), args=("borrow",)),
    "expenses_plan": AddAction("plans:expense_new", _("Add expenses plan")),
    "necessary_plan": AddAction("plans:necessary_new", _("Add necessary plan")),
    "incomes_plan": AddAction("plans:income_new", _("Add incomes plan")),
    "savings_plan": AddAction("plans:saving_new", _("Add savings plan")),
    "day_plan": AddAction("plans:day_new", _("Add day plan")),
    "copy_plans": AddAction("plans:copy", _("Copy plans")),
    "pension": AddAction("pensions:new", _("Add pension")),
    "pension_fund": AddAction("pensions:type_new", _("Add II stage fund")),
    "fund_sale": AddAction("transactions:savings_close_new", _("Add fund sale")),
    "fund_switch": AddAction("transactions:savings_change_new", _("Add fund switch")),
    # its Counter and its Tab come from the page
    "record": AddAction("counts:new", _("Add record")),
    "invite": AddAction("users:invite", _("Send invite link")),
}
