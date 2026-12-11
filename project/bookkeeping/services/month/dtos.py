import calendar
from dataclasses import dataclass, field
from datetime import date

from ....core.lib.table_columns import DATE


@dataclass(frozen=True)
class DienosDTO:
    expenses: list[dict]
    expense_types: list[str]
    necessary_expense_types: list[str]
    savings: list[dict]
    plans_data: dict


@dataclass(frozen=True)
class PlanasDTO(DienosDTO):
    incomes: int
    targets: dict
    account_fees: list[dict] = field(default_factory=list)
    last_year_expenses: list[dict] = field(default_factory=list)
    last_year_savings: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class CardFigures:
    income: float
    saving: float
    expense: float
    per_day: float
    balance: float


@dataclass(frozen=True)
class DayRow:
    date: date
    table: dict
    spending: dict
    weekend: bool
    week_start: bool
    today: bool
    over_plan: bool
    behind_plan: bool

    @classmethod
    def build(cls, table: dict, spending: dict, today: date) -> "DayRow":
        day = table[DATE]
        return cls(
            date=day,
            table=table,
            spending=spending,
            weekend=day.weekday() >= calendar.SATURDAY,
            week_start=day.weekday() == calendar.MONDAY and day.day != 1,
            today=day == today,
            over_plan=spending["day"] < 0,
            behind_plan=spending["full"] < 0,
        )
