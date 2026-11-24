import itertools as it
from datetime import date
from functools import cached_property

from ....core.lib.date import current_day
from ....core.lib.table_columns import SAVINGS, TOTAL
from ....plans.lib.calc_day_sum import CalcRow, InputRow, PlanCalculateDaySum
from ....users.models import User
from ...lib.day_spending import DaySpending
from ...lib.make_dataframe import MakeDataFrame
from .builders import ChartBuilder, InfoBuilder, MonthTableBuilder
from .dtos import DienosDTO, InfoState, PlanasDTO
from .providers import MonthDataProvider


class DienosPresenter:
    def __init__(self, year, month, dto: DienosDTO, today: date):
        self.year = year
        self.month = month
        self.dto = dto
        self.today = today

    @cached_property
    def expense_frame(self) -> MakeDataFrame:
        return MakeDataFrame.for_month(
            year=self.year,
            month=self.month,
            data=self.dto.expenses,
            columns=self.dto.expense_types,
        )

    @cached_property
    def month_table(self) -> MonthTableBuilder:
        saving_df_object = MakeDataFrame.for_month(
            year=self.year, month=self.month, data=self.dto.savings
        )
        return MonthTableBuilder(self.expense_frame.data, saving_df_object.data)

    @cached_property
    def plans(self) -> PlanCalculateDaySum:
        return PlanCalculateDaySum(self.dto.plans_data)

    def _planned(self, name: CalcRow | InputRow) -> float:
        return self.plans.cell(name, self.month)

    @cached_property
    def spending(self) -> DaySpending:
        return DaySpending(
            expense=self.expense_frame,
            necessary=self.dto.necessary_expense_types,
            per_day=self._planned(InputRow.DAY_PLAN),
            free=self._planned(CalcRow.EXPENSES_FREE),
            today=self.today,
        )

    @cached_property
    def tables(self) -> dict:
        return {
            "main_table": self.month_table.table,
            "spending_table": self.spending.spending,
            "total_row": self.month_table.total_row,
        }


class PlanasPresenter(DienosPresenter):
    def __init__(self, year, month, dto: PlanasDTO, today: date):
        super().__init__(year, month, dto, today)

    @cached_property
    def totals(self) -> dict:
        _exp = self.month_table.total_row.get(TOTAL, 0)
        _sav = self.month_table.total_row.get(SAVINGS, 0)

        return {
            "income": self.dto.incomes,
            "expense": _exp,
            "saving": _sav,
            "avg_per_day": self.spending.avg_per_day,
        }

    @cached_property
    def account_fees(self) -> int:
        return sum(row["sum"] for row in self.dto.account_fees)

    @cached_property
    def info_context(self) -> dict:
        fact_state = InfoState(
            income=self.totals["income"],
            expense=self.totals["expense"],
            saving=self.totals["saving"],
            per_day=self.totals["avg_per_day"],
            balance=(
                self.totals["income"]
                - self.totals["expense"]
                - self.totals["saving"]
                - self.account_fees
            ),
        )

        savings = self._planned(InputRow.SAVINGS)
        plan_state = InfoState(
            income=self._planned(InputRow.INCOMES),
            expense=(
                self._planned(CalcRow.EXPENSES_NECESSARY)
                + self._planned(CalcRow.EXPENSES_FREE)
                - savings
            ),
            saving=savings,
            per_day=self._planned(InputRow.DAY_PLAN),
            balance=self._planned(CalcRow.REMAINS),
        )

        return InfoBuilder.build(fact=fact_state, plan=plan_state)

    @cached_property
    def charts(self) -> ChartBuilder:
        return ChartBuilder(targets=self.dto.targets, totals=self.month_table.total_row)


def load_days(user: User, today: date) -> dict:
    provider = MonthDataProvider(user)
    dto = provider.dienos_data()
    presenter = DienosPresenter(provider.year, provider.month, dto, today)

    return {
        "month_table": {
            "day": current_day(
                provider.year, provider.month, today, return_past_day=False
            ),
            "expenses": it.zip_longest(
                presenter.tables["main_table"], presenter.tables["spending_table"]
            ),
            "expense_types": dto.expense_types,
            "total_row": presenter.tables["total_row"],
        },
    }


def load_plan(user: User, today: date) -> dict:
    provider = MonthDataProvider(user)
    presenter = PlanasPresenter(
        provider.year, provider.month, provider.planas_data(), today
    )

    return {
        "info": presenter.info_context,
        "chart_targets": presenter.charts.build_targets(),
    }
