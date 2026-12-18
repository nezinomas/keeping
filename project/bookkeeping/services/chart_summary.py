from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from django.utils.translation import gettext as _

from ...expenses.services.model_services import ExpenseModelService
from ...incomes.services.model_services import IncomeModelService
from ...users.models import User
from ..lib.span import AnySpan
from . import common


@dataclass
class Data:
    user: User
    incomes: list = field(init=False, default_factory=list)
    incomes_types: list = field(init=False, default_factory=list)
    expenses: list = field(init=False, default_factory=list)
    salary: list = field(init=False, default_factory=list)

    def __post_init__(self):
        incomes = IncomeModelService(self.user)

        self.incomes = incomes.sum_by_year()
        self.incomes_types = incomes.sum_by_year_and_type()
        self.salary = self.incomes.filter(income_type__type="salary")
        self.expenses = ExpenseModelService(self.user).sum_by_year()

    def cut(self, span: AnySpan, running: int) -> "Data":
        """Each year's sums as computed, only the years `span` keeps."""
        self.incomes = _cut(self.incomes, span, running, _year)
        self.incomes_types = _cut(self.incomes_types, span, running, _date_year)
        self.salary = _cut(self.salary, span, running, _year)
        self.expenses = _cut(self.expenses, span, running, _year)
        return self


def _year(row: dict) -> int:
    return row["year"]


def _date_year(row: dict) -> int:
    return row["date"].year


def _cut(rows, span: AnySpan, running: int, year_of) -> list:
    kept = span.cut({year_of(row) for row in rows}, running)
    return [row for row in rows if year_of(row) in kept]


class Charts:
    def __init__(self, data: Data):
        self._incomes = data.incomes
        self._incomes_types = data.incomes_types
        self._salary = data.salary
        self._expenses = data.expenses

    def chart_balance(self) -> dict:
        data = self._incomes or self._expenses
        balance_years = [x["year"] for x in data]

        records = len(balance_years)
        context = {"records": records, "drawn": records > 1}

        if not records:
            return context

        context |= {
            "chart_title": _("Incomes and Expenses"),
            "categories": balance_years,
            "incomes": [*map(lambda x: float(x["sum"]), self._incomes)],
            "incomes_title": _("Incomes"),
            "expenses": [*map(lambda x: float(x["sum"]), self._expenses)],
            "expenses_title": _("Expenses"),
        }

        return context

    def chart_incomes(self, today: date) -> dict:
        salary_years = [x["year"] for x in self._salary]

        records = len(salary_years)
        context = {"records": records, "drawn": records > 1}

        if not records:
            return context

        context |= {
            "chart_title": _("Incomes"),
            "categories": salary_years,
            "incomes": common.average(self._incomes, today),
            "incomes_title": _("Average incomes"),
            "salary": common.average(self._salary, today),
            "salary_title": _("Average salary") + ", €",
        }

        return context

    def chart_incomes_types(self) -> dict:
        categories = sorted({x["date"].year for x in self._incomes_types})
        data_values = defaultdict(lambda: [0] * len(categories))

        for item in self._incomes_types:
            idx = categories.index(item["date"].year)
            data_values[item["title"]][idx] = item["sum"]

        data = [
            {"name": title, "data": values} for title, values in data_values.items()
        ]

        return {
            "chart_title": _("Incomes"),
            "categories": categories,
            "data": data,
        }


def load_service(user: User, today: date, span: AnySpan) -> dict:
    data = Data(user).cut(span, today.year)
    obj = Charts(data)

    return {
        "chart_balance": obj.chart_balance(),
        "chart_incomes": obj.chart_incomes(today),
        "chart_incomes_types": obj.chart_incomes_types(),
    }
