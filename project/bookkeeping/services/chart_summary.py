from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from django.utils.translation import gettext as _

from ...core.lib.collation import lt_title
from ...core.lib.year_boundary import YearBoundary
from ...expenses.services.model_services import ExpenseModelService
from ...incomes.services.model_services import IncomeModelService
from ...users.models import User
from ..lib.span import AnySpan, every_year, sums_by_year


@dataclass
class Data:
    user: User
    incomes: list = field(init=False, default_factory=list)
    incomes_types: list = field(init=False, default_factory=list)
    expenses: list = field(init=False, default_factory=list)
    salary: list = field(init=False, default_factory=list)
    balance_years: list = field(init=False, default_factory=list)

    def __post_init__(self):
        incomes = IncomeModelService(self.user)
        by_year = incomes.sum_by_year()

        self.incomes = list(by_year)
        self.incomes_types = list(incomes.sum_by_year_and_type())
        self.salary = list(by_year.filter(income_type__type="salary"))
        self.expenses = list(ExpenseModelService(self.user).sum_by_year())
        # filled before a Span cuts them, a quiet year at its start too
        self.balance_years = every_year(
            _years(sums_by_year(self.incomes), sums_by_year(self.expenses))
        )

    def cut(self, span: AnySpan, running: int) -> "Data":
        """Each year's sums as computed, only the years `span` keeps."""
        self.incomes = _cut(self.incomes, span, running, _year)
        self.incomes_types = _cut(self.incomes_types, span, running, _date_year)
        self.salary = _cut(self.salary, span, running, _year)
        self.expenses = _cut(self.expenses, span, running, _year)
        self.balance_years = span.cut(self.balance_years, running)
        return self


def _year(row: dict) -> int:
    return row["year"]


def _date_year(row: dict) -> int:
    return row["date"].year


def _cut(rows, span: AnySpan, running: int, year_of) -> list:
    kept = span.cut({year_of(row) for row in rows}, running)
    return [row for row in rows if year_of(row) in kept]


@dataclass(frozen=True)
class YearNet:
    figure: int
    state: str


def year_net(incomes: int, expenses: int) -> YearNet:
    """What a year's incomes leave once its expenses are paid; spending more is its
    deficit, spending less its surplus, and nothing left over either way is even."""
    figure = incomes - expenses
    state = "even"
    if figure:
        state = "deficit" if figure < 0 else "surplus"
    return YearNet(figure, state)


def monthly_means(sums: dict, years: list[int], today: date) -> list[float | None]:
    """Each year's sum as a mean a month, a year with no sum 0; a running year divided
    by the months of it that have happened. A Coming year has had none, so its mean is
    Highcharts' `null` gap."""
    return [
        _monthly_mean(sums.get(year, 0), YearBoundary(year, today)) for year in years
    ]


def _monthly_mean(total: int, boundary: YearBoundary) -> float | None:
    if boundary.is_coming:
        return None

    return float(total) / boundary.months_elapsed


def _years(*sums: dict) -> list[int]:
    """The years of every series together, each series read by year."""
    return sorted(set().union(*sums))


def _records(years: list[int]) -> dict:
    """How many years a chart holds; a line needs two to draw."""
    return {"records": len(years), "drawn": len(years) > 1}


def _biggest_first(kind: tuple[str, list]) -> tuple:
    title, values = kind
    return -sum(values), lt_title(title)


class Charts:
    def __init__(self, data: Data):
        self._incomes = data.incomes
        self._incomes_types = data.incomes_types
        self._salary = data.salary
        self._expenses = data.expenses
        self._balance_years = data.balance_years

    def chart_balance(self) -> dict:
        incomes, expenses = sums_by_year(self._incomes), sums_by_year(self._expenses)
        years = self._balance_years
        context = _records(years)

        if not years:
            return context

        nets = [year_net(incomes.get(year, 0), expenses.get(year, 0)) for year in years]
        context |= {
            "categories": years,
            "incomes": [incomes.get(year, 0) for year in years],
            "incomes_title": _("Incomes"),
            "expenses": [expenses.get(year, 0) for year in years],
            "expenses_title": _("Expenses"),
            "year_net": [net.figure for net in nets],
            "year_net_states": [net.state for net in nets],
            "year_net_title": _("Year net"),
            "amounts_title": _("€ a year"),
        }

        return context

    def chart_incomes(self, today: date) -> dict:
        incomes, salary = sums_by_year(self._incomes), sums_by_year(self._salary)
        years = _years(incomes, salary)
        context = _records(years)

        if not years:
            return context

        begun = sum(not YearBoundary(year, today).is_coming for year in years)
        context |= {
            "categories": years,
            "incomes": monthly_means(incomes, years, today),
            "incomes_title": _("All incomes"),
            "salary": monthly_means(salary, years, today),
            "salary_title": _("Salary"),
            # the last year with figures prints them; a Coming year has none
            "figures_at": begun - 1,
        }

        return context

    def chart_incomes_types(self) -> dict:
        categories = sorted({x["date"].year for x in self._incomes_types})
        data_values = defaultdict(lambda: [0] * len(categories))

        for item in self._incomes_types:
            idx = categories.index(item["date"].year)
            data_values[item["title"]][idx] = item["sum"]

        data = [
            {"name": title, "data": values}
            for title, values in sorted(data_values.items(), key=_biggest_first)
        ]
        # the biggest type's share prints only in a year it earned (Q05.15)
        biggest = []
        if data:
            biggest = data[0]["data"]

        return {
            "categories": categories,
            "data": data,
            "share_shown": [value > 0 for value in biggest],
        }


def load_service(user: User, today: date, span: AnySpan) -> dict:
    data = Data(user).cut(span, today.year)
    obj = Charts(data)

    return {
        "chart_balance": obj.chart_balance(),
        "chart_incomes": obj.chart_incomes(today),
        "chart_incomes_types": obj.chart_incomes_types(),
    }
