from functools import cached_property

from django.db.models import Sum

from ....expenses.services.model_services import (
    ExpenseModelService,
    ExpenseTypeModelService,
)
from ....incomes.services.model_services import IncomeModelService
from ....plans.lib.calc_day_sum import PlanCollectData
from ....plans.services.model_services import (
    ExpensePlanModelService,
    MonthTargets,
    NecessaryPlanModelService,
    SavingPlanModelService,
)
from ....savings.services.model_services import SavingModelService
from ....users.models import User
from .dtos import DienosDTO, PlanasDTO


class MonthDataProvider:
    def __init__(self, user: User):
        self.user = user
        self.year = user.selected_year()
        self.month = user.month

    def dienos_data(self) -> DienosDTO:
        return DienosDTO(**self._dienos_fields())

    def planas_data(self) -> PlanasDTO:
        return PlanasDTO(
            **self._dienos_fields(),
            last_year_expenses=self._expenses(self.year - 1),
            last_year_savings=self._savings(self.year - 1),
            incomes=(
                IncomeModelService(self.user)
                .objects.filter(date__year=self.year, date__month=self.month)
                .aggregate(Sum("price", default=0))["price__sum"]
            ),
            account_fees=list(
                SavingModelService(self.user).account_fees_by_day(self.year, self.month)
            ),
            targets=MonthTargets.for_month(
                type_titles=self._expense_types,
                expense_plans=ExpensePlanModelService(self.user).year(self.year),
                necessary_plans=NecessaryPlanModelService(self.user).year(self.year),
                saving_plans=SavingPlanModelService(self.user).year(self.year),
                month=self.month,
            ),
        )

    @cached_property
    def _types(self):
        return ExpenseTypeModelService(self.user).objects

    @cached_property
    def _expense_types(self) -> list[str]:
        return list(self._types.values_list("title", flat=True))

    def _expenses(self, year: int) -> list[dict]:
        return list(
            ExpenseModelService(self.user).sum_by_day_and_type(year, self.month)
        )

    def _savings(self, year: int) -> list[dict]:
        return list(SavingModelService(self.user).sum_by_day(year, self.month))

    def _dienos_fields(self) -> dict:
        return {
            "expenses": self._expenses(self.year),
            "expense_types": self._expense_types,
            "necessary_expense_types": list(
                self._types.filter(necessary=True).values_list("title", flat=True)
            ),
            "savings": self._savings(self.year),
            "plans_data": PlanCollectData(self.user, self.year).get_data(),
        }
