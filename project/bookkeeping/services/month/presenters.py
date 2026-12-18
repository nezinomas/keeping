from collections.abc import Sequence
from datetime import date
from functools import cached_property

from ....core.lib.table_columns import SAVINGS, TOTAL
from ....plans.lib.calc_day_sum import CalcRow, InputRow, PlanCalculateDaySum
from ....users.models import User
from ...lib.day_spending import DaySpending
from ...lib.make_dataframe import MakeDataFrame
from .builders import (
    ChartBuilder,
    DayTableBuilder,
    build_free_money_chart,
    month_state,
    plan_cards,
    plan_fact_delta,
)
from .dtos import CardFigures, DayRow, DienosDTO, PlanasDTO
from .providers import MonthDataProvider


class DienosPresenter:
    def __init__(self, year, month, dto: DienosDTO, today: date):
        self.year = year
        self.month = month
        self.dto = dto
        self.today = today

    def _frame(
        self, year: int, data: list[dict], columns: Sequence[str] = ()
    ) -> MakeDataFrame:
        return MakeDataFrame.for_month(
            year=year, month=self.month, data=data, columns=columns
        )

    @cached_property
    def expense_frame(self) -> MakeDataFrame:
        return self._frame(self.year, self.dto.expenses, self.dto.expense_types)

    @cached_property
    def day_table(self) -> DayTableBuilder:
        return DayTableBuilder(
            self.expense_frame.data, self._frame(self.year, self.dto.savings).data
        )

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
    def day_rows(self) -> list[DayRow]:
        return [
            DayRow.build(table, spending, self.today)
            for table, spending in zip(
                self.day_table.table, self.spending.spending, strict=True
            )
        ]


class PlanasPresenter(DienosPresenter):
    dto: PlanasDTO

    @cached_property
    def totals(self) -> dict:
        return {
            "income": self.dto.incomes,
            "expense": self.day_table.total_row.get(TOTAL, 0),
            "saving": self.day_table.total_row.get(SAVINGS, 0),
            "avg_per_day": self.spending.avg_per_day,
        }

    @cached_property
    def account_fees(self) -> int:
        return sum(row["sum"] for row in self.dto.account_fees)

    @cached_property
    def fact_state(self) -> CardFigures:
        return CardFigures(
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

    @cached_property
    def plan_state(self) -> CardFigures:
        savings = self._planned(InputRow.SAVINGS)
        return CardFigures(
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

    @cached_property
    def figures(self) -> dict:
        return plan_fact_delta(fact=self.fact_state, plan=self.plan_state)

    @cached_property
    def charts(self) -> ChartBuilder:
        return ChartBuilder(targets=self.dto.targets, totals=self.day_table.total_row)

    @cached_property
    def last_year_table(self) -> DayTableBuilder:
        year = self.year - 1
        return DayTableBuilder(
            self._frame(year, self.dto.last_year_expenses, self.dto.expense_types).data,
            self._frame(year, self.dto.last_year_savings).data,
        )

    @cached_property
    def month_state(self) -> str:
        return month_state(self.year, self.month, self.today)

    @cached_property
    def last_year_chart(self) -> dict:
        return self.charts.build_last_year_chart(
            self.day_table.df,
            self.last_year_table.df,
            self.month_state,
            self.year,
            self.today.day,
        )

    @cached_property
    def free_money_chart(self) -> dict:
        return build_free_money_chart(
            self.spending.spending,
            self.spending.avg_per_day,
            self.month_state,
            self.today,
        )


def load_days(user: User, year: int, month: int, today: date) -> dict:
    provider = MonthDataProvider(user, year, month)
    dto = provider.dienos_data()
    presenter = DienosPresenter(provider.year, provider.month, dto, today)

    return {
        "day_table": {
            "expenses": presenter.day_rows,
            "expense_types": dto.expense_types,
            "total_row": presenter.day_table.total_row,
        },
    }


def load_plan(user: User, year: int, month: int, today: date) -> dict:
    provider = MonthDataProvider(user, year, month)
    presenter = PlanasPresenter(
        provider.year, provider.month, provider.planas_data(), today
    )

    return {
        "cards": plan_cards(presenter.figures),
        "plan_chart": presenter.charts.build_plan_chart(),
        "free_money_chart": presenter.free_money_chart,
        "last_year_chart": presenter.last_year_chart,
    }
