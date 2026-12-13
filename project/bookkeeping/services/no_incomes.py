import json
from datetime import date

from django.db.models import Sum
from django.utils.translation import gettext_lazy as _

from ...core.mixins.shows_profit import FRESH_WORTH
from ...expenses.services.model_services import (
    ExpenseModelService,
    ExpenseTypeModelService,
)
from ...savings.models import SavingType
from ...savings.services.model_services import (
    SavingBalanceModelService,
    SavingModelService,
)
from ...users.models import User
from ..lib.no_incomes import Data, NoIncomes


def load_service(
    user: User, year: int, today: date, account_sum: int, months: int = 6
) -> dict:
    marked_titles = _unnecessary_expense_titles(user)

    cuts = marked_titles
    savings = 0
    if user.journal.unnecessary_savings:
        cuts = [*marked_titles, str(_("Savings"))]
        savings = SavingModelService(user).spent_last_months(today, months)["sum"]

    data = Data(
        account_sum=account_sum,
        fund_sum=_fresh_worth(
            user, year, [SavingType.Types.SHARES, SavingType.Types.FUNDS]
        ),
        pension_sum=_fresh_worth(user, year, [SavingType.Types.PENSIONS]),
        expenses=list(ExpenseModelService(user).last_months(today, months)),
        savings=savings,
        unnecessary=marked_titles,
    )

    no_incomes = NoIncomes(data, months)

    return {
        "no_incomes": no_incomes.summary,
        "save_sum": no_incomes.cut_sum,
        "not_use": cuts,
        "avg_expenses": no_incomes.avg_expenses,
    }


def _unnecessary_expense_titles(user: User) -> list[str]:
    ids = json.loads(user.journal.unnecessary_expenses or "[]")

    return list(
        ExpenseTypeModelService(user)
        .items()
        .filter(pk__in=ids)
        .values_list("title", flat=True)
    )


def _fresh_worth(user: User, year: int, types: list[str]) -> int:
    return (
        SavingBalanceModelService(user)
        .items()
        .filter(year=year, saving_type__type__in=types)
        .aggregate(worth=Sum("market_value", filter=FRESH_WORTH, default=0))["worth"]
    )
