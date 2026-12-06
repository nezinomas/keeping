import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from django.utils.translation import gettext_lazy as _

from ...accounts.services.model_services import AccountBalanceModelService
from ...core.mixins.shows_profit import FRESH_WORTH
from ...expenses.services.model_services import (
    ExpenseModelService,
    ExpenseTypeModelService,
)
from ...savings.services.model_services import (
    SavingBalanceModelService,
    SavingModelService,
)
from ...users.models import User


@dataclass(frozen=True)
class Data:
    account_sum: int
    fund_sum: int
    pension_sum: int
    expenses: list
    savings: dict
    unnecessary: list


# a row's unit: euros, months the money lasts (to the drawn tenth, which its state
# reads), or blank: a months row over no spending has nothing to divide
MONEY = "money"
MONTHS = "months"
BLANK = "blank"


def _row(title, money_fund, money_fund_pension, *, unit) -> dict:
    return {
        "title": title,
        "money_fund": money_fund,
        "money_fund_pension": money_fund_pension,
        "unit": unit,
    }


def _months_row(title, money_fund, money_fund_pension, expenses) -> dict:
    if not expenses:
        return _row(title, 0.0, 0.0, unit=BLANK)

    return _row(
        title,
        _tenths(money_fund / expenses),
        _tenths(money_fund_pension / expenses),
        unit=MONTHS,
    )


def _tenths(months: float) -> float:
    """Months to the tenth, a tie rounded away from zero, as the cell draws them."""
    return float(Decimal(str(months)).quantize(Decimal("0.1"), ROUND_HALF_UP))


class NoIncomes:
    def __init__(self, data: Data, months: int = 6):
        self.data = data
        self.months = months
        self.avg_expenses, self.cut_sum = self._monthly_metrics()

    @property
    def unnecessary(self) -> list:
        return self.data.unnecessary

    @property
    def summary(self) -> list[dict]:
        money_fund = self.data.account_sum + self.data.fund_sum
        money_fund_pension = money_fund + self.data.pension_sum
        reduced_expenses = self.avg_expenses - self.cut_sum

        return [
            _row(f"{_('Money')}, €", money_fund, money_fund_pension, unit=MONEY),
            _months_row(
                _("No change in spending, month"),
                money_fund,
                money_fund_pension,
                self.avg_expenses,
            ),
            _months_row(
                _("After spending cuts, month"),
                money_fund,
                money_fund_pension,
                reduced_expenses,
            ),
        ]

    def _monthly_metrics(self) -> tuple[float, float]:
        expenses_sum = 0
        cut_sum = 0

        for expense in self.data.expenses:
            val = expense.get("sum", 0)

            expenses_sum += val

            if expense.get("title") in self.data.unnecessary:
                cut_sum += val

        savings_val = self.data.savings.get("sum", 0)

        return (
            (expenses_sum + savings_val) / self.months,
            (cut_sum + savings_val) / self.months,
        )


def load_service(user: User, year: int, today: date, months: int = 6) -> dict:
    unnecessary = _unnecessary_expense_titles(user)

    savings = {}
    if user.journal.unnecessary_savings:
        unnecessary.append(str(_("Savings")))
        savings = SavingModelService(user).spent_last_months(today, months)

    data = Data(
        account_sum=(
            AccountBalanceModelService(user)
            .year(year)
            .aggregate(Sum("balance", default=0))["balance__sum"]
        ),
        fund_sum=_fresh_worth(user, year, ["shares", "funds"]),
        pension_sum=_fresh_worth(user, year, ["pensions"]),
        expenses=list(ExpenseModelService(user).last_months(today, months)),
        savings=savings,
        unnecessary=unnecessary,
    )

    obj = NoIncomes(data, months=months)

    return {
        "no_incomes": obj.summary,
        "save_sum": obj.cut_sum,
        "not_use": obj.unnecessary,
        "avg_expenses": obj.avg_expenses,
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
