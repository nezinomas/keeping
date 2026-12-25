from collections.abc import Iterable
from dataclasses import dataclass

from ....core.lib.table_columns import (
    ACCOUNT_FEE,
    BORROW,
    BORROW_RETURN,
    EXPENSES,
    INCOMES,
    LEND,
    LEND_RETURN,
    SAVINGS,
    SAVINGS_CLOSE,
)
from ....plans.services.model_services import IncomePlanModelService
from ....users.models import User
from ..index.providers import IndexDataProvider
from .dtos import ForecastDataDTO

# a debt's money comes in when borrowed, or lent and given back
DEBT_SIGNS = {BORROW: 1, LEND_RETURN: 1, LEND: -1, BORROW_RETURN: -1}


def _by_month(rows: Iterable[dict], signs: dict[str, int]) -> list[int]:
    """The `rows` of the titles in `signs`, each times its sign, summed by month."""
    months = [0] * 12
    for row in rows:
        months[row["date"].month - 1] += signs.get(row["title"], 0) * row["sum"]
    return months


@dataclass(frozen=True)
class ForecastDataProvider:
    user: User
    year: int

    def get_forecast_data(self) -> ForecastDataDTO:
        year = IndexDataProvider(self.user, self.year).get_data()
        rows = year.monthly_data

        return ForecastDataDTO(
            beginning=year.amount_start,
            incomes=_by_month(rows, {INCOMES: 1}),
            expenses=_by_month(rows, {EXPENSES: 1}),
            savings=_by_month(rows, {SAVINGS: 1, ACCOUNT_FEE: 1}),
            savings_close=_by_month(rows, {SAVINGS_CLOSE: 1}),
            debts=_by_month(rows, DEBT_SIGNS),
            income_plans=self._income_plans(),
        )

    def _income_plans(self) -> list[int]:
        months = [0] * 12
        for row in IncomePlanModelService(self.user).summed_by_month(self.year):
            months[row["month"] - 1] = row["amount"]
        return months
