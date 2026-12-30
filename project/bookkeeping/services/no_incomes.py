import json
from datetime import date

from django.utils.translation import gettext_lazy as _

from ...expenses.services.model_services import (
    ExpenseModelService,
    ExpenseTypeModelService,
)
from ...savings.services.model_services import SavingModelService
from ...users.models import User
from ..lib.no_incomes import Data, NoIncomes
from .wealth import Wealth


def load_service(user: User, today: date, wealth: Wealth, months: int = 6) -> dict:
    marked_titles = _unnecessary_expense_titles(user)

    cuts = marked_titles
    savings = 0
    if user.journal.unnecessary_savings:
        # a type may be titled as Savings: the tip names the two once
        cuts = list(dict.fromkeys([*marked_titles, str(_("Savings"))]))
        savings = SavingModelService(user).spent_last_months(today, months)["sum"]

    data = Data(
        account_sum=wealth.accounts,
        fund_sum=wealth.funds,
        pension_sum=wealth.pension_kind_funds,
        expenses=list(ExpenseModelService(user).last_months(today, months)),
        savings=savings,
        marked_titles=marked_titles,
    )

    no_incomes = NoIncomes(data, months)

    return {
        "no_incomes": no_incomes.summary,
        "save_sum": no_incomes.cut_sum,
        "not_use": cuts,
        "avg_expenses": no_incomes.avg_expenses,
    }


def _unnecessary_expense_titles(user: User) -> list[str]:
    ids = json.loads(user.journal.unnecessary_expenses)

    return list(
        ExpenseTypeModelService(user)
        .items()
        .filter(pk__in=ids)
        .values_list("title", flat=True)
    )
