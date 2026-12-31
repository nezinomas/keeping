import json
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from django.utils.translation import gettext_lazy as _

from ...expenses.services.model_services import (
    ExpenseModelService,
    ExpenseTypeModelService,
)
from ...journals.models import Journal
from ...savings.services.model_services import SavingModelService
from ...users.models import User
from ..lib.no_incomes import Data, NoIncomes
from . import accounts
from .wealth import Wealth

# the whole months before today's the spending is averaged over
MONTHS = 6


@dataclass(frozen=True)
class Marks:
    """What would be given up: expense types, by key, and whether Savings are. A key
    that is no type of the journal's counts nothing."""

    expense_types: frozenset[int]
    savings: bool

    @classmethod
    def of_journal(cls, journal: Journal) -> "Marks":
        return cls(
            expense_types=frozenset(json.loads(journal.unnecessary_expenses)),
            savings=journal.unnecessary_savings,
        )


@dataclass(frozen=True)
class Spending:
    """What the `months` whole months before `today`'s cost, each part read once and
    only when asked for."""

    user: User
    today: date
    months: int = MONTHS

    @cached_property
    def expenses(self) -> list[dict]:
        return list(ExpenseModelService(self.user).last_months(self.today, self.months))

    @cached_property
    def savings(self) -> int:
        service = SavingModelService(self.user)
        return service.spent_last_months(self.today, self.months)["sum"]


def load_service(
    user: User, today: date, wealth: Wealth, marks: Marks, months: int = MONTHS
) -> dict:
    return _table(Spending(user, today, months), wealth, marks)


def load_months(user: User, year: int, today: date, marks: Marks) -> dict:
    """The table's two months rows and the sum its cuts save, in `year`, for `marks` the
    journal may not hold."""
    return _months(Spending(user, today), year, marks)


def load_settings(user: User, year: int, today: date, marks: Marks) -> dict:
    """The months, and what each expense type, by its title, and Savings cost a month,
    marked or not."""
    spending = Spending(user, today)

    return {
        **_months(spending, year, marks),
        "type_averages": {
            row["title"]: row["sum"] / spending.months for row in spending.expenses
        },
        "savings_average": spending.savings / spending.months,
    }


def _months(spending: Spending, year: int, marks: Marks) -> dict:
    user = spending.user
    account_sum = accounts.load_service(user, year).total_row.balance
    table = _table(spending, Wealth.load(user, year, account_sum), marks)
    _money, unchanged, after_cuts = table["no_incomes"]

    return {
        "unchanged": unchanged,
        "after_cuts": after_cuts,
        "save_sum": table["save_sum"],
    }


def _table(spending: Spending, wealth: Wealth, marks: Marks) -> dict:
    marked_titles = _marked_titles(spending.user, marks)

    cuts = marked_titles
    savings = 0
    if marks.savings:
        # a type may be titled as Savings: the tip names the two once
        cuts = list(dict.fromkeys([*marked_titles, str(_("Savings"))]))
        savings = spending.savings

    data = Data(
        account_sum=wealth.accounts,
        fund_sum=wealth.funds,
        pension_sum=wealth.pension_kind_funds,
        expenses=spending.expenses,
        savings=savings,
        marked_titles=marked_titles,
    )

    no_incomes = NoIncomes(data, spending.months)

    return {
        "no_incomes": no_incomes.summary,
        "save_sum": no_incomes.cut_sum,
        "not_use": cuts,
        "avg_expenses": no_incomes.avg_expenses,
    }


def _marked_titles(user: User, marks: Marks) -> list[str]:
    if not marks.expense_types:
        return []

    # compared here: a sent key may be past what the database's integer holds
    types = ExpenseTypeModelService(user).items().values_list("pk", "title")
    return [title for pk, title in types if pk in marks.expense_types]
