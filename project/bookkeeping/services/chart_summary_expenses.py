from dataclasses import dataclass
from datetime import date
from functools import reduce
from operator import or_

from django.db.models import Q, Sum
from django.db.models.functions import Coalesce

from ...core.lib.collation import lt_title
from ...core.lib.date import years_to_date
from ...core.lib.money_cells import amount
from ...expenses.services.model_services import (
    ExpenseModelService,
    ExpenseTypeModelService,
)
from ...users.models import User
from ..lib.span import AnySpan, every_year

BIGGEST = 6


@dataclass(frozen=True)
class PickerName:
    """An Expense name in the Picker; its column and Chip titled with its type."""

    type_id: int
    id: int
    title: str
    type_title: str

    @property
    def value(self) -> str:
        return f"{self.type_id}:{self.id}"

    @property
    def box_id(self) -> str:
        return f"{self.type_id}-{self.id}"

    @property
    def column(self) -> str:
        return f"{self.type_title} / {self.title}"

    @property
    def expense_filter(self) -> Q:
        return Q(expense_name=self.id)

    def holds(self, row: dict) -> bool:
        return row["expense_name"] == self.id


@dataclass(frozen=True)
class PickerType:
    """An Expense type in the Picker: its all-years total in cents, its names."""

    id: int
    title: str
    total: int
    names: tuple[PickerName, ...]

    @property
    def value(self) -> str:
        return str(self.id)

    @property
    def box_id(self) -> str:
        return self.value

    @property
    def column(self) -> str:
        return self.title

    @property
    def expense_filter(self) -> Q:
        return Q(expense_type=self.id)

    @property
    def total_text(self) -> str:
        return amount(self.total)

    def holds(self, row: dict) -> bool:
        return row["expense_type"] == self.id


PickerItem = PickerType | PickerName


@dataclass(frozen=True)
class Picker:
    """The user's Expense types, each with its names, by the Lithuanian key (Q21)."""

    types: tuple[PickerType, ...]

    @classmethod
    def load(cls, user: User) -> "Picker":
        rows = (
            ExpenseTypeModelService(user)
            .objects.annotate(total=Coalesce(Sum("expense__price"), 0))
            .prefetch_related("expensename_set")
        )
        types = (
            PickerType(
                row.pk,
                row.title,
                row.total,
                tuple(
                    sorted(
                        (
                            PickerName(row.pk, name.pk, name.title, row.title)
                            for name in row.expensename_set.all()
                        ),
                        key=lambda name: lt_title(name.title),
                    )
                ),
            )
            for row in rows
        )
        return cls(tuple(sorted(types, key=lambda item: lt_title(item.title))))

    @property
    def items(self) -> list[PickerItem]:
        """Every type, then its names, in the Picker's order."""
        return [item for row in self.types for item in (row, *row.names)]

    def biggest(self) -> list[str]:
        """The values of the six types of the largest total above 0 (Q20), a tie by
        the Lithuanian key (Q14, Q21)."""
        spent = [row for row in self.types if row.total > 0]
        ranked = sorted(spent, key=lambda row: -row.total)[:BIGGEST]
        return self.kept([row.value for row in ranked])

    def kept(self, values: list[str]) -> list[str]:
        """The values the Picker lists, once each, in its order: anything else is
        dropped (Q3)."""
        return [item.value for item in self.items_of(values)]

    def items_of(self, values: list[str]) -> list[PickerItem]:
        """The items `values` name, in the Picker's order."""
        asked = set(values)
        return [item for item in self.items if item.value in asked]


@dataclass(frozen=True)
class Cell:
    cents: int
    empty: bool = False


EMPTY = Cell(0, empty=True)


def _sum_of(cells) -> Cell:
    figures = [cell.cents for cell in cells if not cell.empty]
    if not figures:
        return EMPTY
    return Cell(sum(figures))


def _cell(rows: list[dict]) -> Cell:
    return _sum_of(Cell(row["sum"]) for row in rows)


@dataclass(frozen=True)
class ExpenseRow:
    cells: tuple[Cell, ...]
    total: Cell


@dataclass(frozen=True)
class ExpenseYear(ExpenseRow):
    year: int


@dataclass(frozen=True)
class ExpenseTable:
    rows: tuple[ExpenseYear, ...]
    total: ExpenseRow


def expense_table(
    rows: list[dict], items: list[PickerItem], years: list[int]
) -> ExpenseTable:
    """A row per year, newest first: a cell per chosen item, then *Viso*, each
    expense once however many chosen items hold it (Q37)."""
    drawn = []
    for year in sorted(years, reverse=True):
        of_year = [row for row in rows if row["year"] == year]
        of_items = [row for row in of_year if any(item.holds(row) for item in items)]
        cells = tuple(
            _cell([row for row in of_year if item.holds(row)]) for item in items
        )
        drawn.append(ExpenseYear(cells, _cell(of_items), year))
    columns = zip(*(row.cells for row in drawn), strict=True)
    total = ExpenseRow(
        tuple(_sum_of(column) for column in columns),
        _sum_of(row.total for row in drawn),
    )
    return ExpenseTable(tuple(drawn), total)


@dataclass(frozen=True)
class SmallChart:
    item: PickerItem
    series: tuple[int, ...]
    total: int


@dataclass(frozen=True)
class SmallCharts:
    years: tuple[int, ...]
    charts: tuple[SmallChart, ...]
    y_max: int

    @classmethod
    def load(cls, table: ExpenseTable, items: list[PickerItem]) -> "SmallCharts":
        """A Small chart per chosen item, its series the table's years oldest first,
        an empty cell a 0 (Q37); one y top, the largest column of them all."""
        rows = table.rows[::-1]
        charts = tuple(
            SmallChart(
                item,
                tuple(row.cells[at].cents for row in rows),
                table.total.cells[at].cents,
            )
            for at, item in enumerate(items)
        )
        heights = [cents for chart in charts for cents in chart.series]
        return cls(tuple(row.year for row in rows), charts, max(heights, default=0))

    @property
    def script_data(self) -> dict:
        """What the page's script draws, each chart named by its item's box, each
        year whether it spent, so the script prints its figure and compares none."""
        return {
            "years": list(self.years),
            # a top of 0 (expenses of 0 alone) is none: Highcharts' null, Avoid None 5
            "y_max": self.y_max or None,
            "charts": [
                {
                    "id": chart.item.box_id,
                    "series": list(chart.series),
                    "spent": [cents > 0 for cents in chart.series],
                    "total": chart.total,
                }
                for chart in self.charts
            ],
        }


def _sums(user: User, items: list[PickerItem]) -> list[dict]:
    """Each year's sum of each Expense name the chosen items hold."""
    service = ExpenseModelService(user)
    expenses = service.objects.filter(
        reduce(or_, (item.expense_filter for item in items))
    )
    return list(service.year_sum(expenses, "expense_type", "expense_name"))


def load_service(
    user: User, today: date, span: AnySpan, picker: Picker, chosen: list[str]
) -> dict:
    items = picker.items_of(chosen)
    rows = _sums(user, items) if items else []
    years = every_year([*(row["year"] for row in rows), *years_to_date(user, today)])
    shown = span.cut(years, today.year)
    table = expense_table(rows, items, shown)

    return {
        "picker": picker,
        "chosen": chosen,
        "chosen_items": items,
        # Q08.9: an expense in the years shown, not in any year
        "records": any(row["year"] in shown for row in rows),
        "expense_rows": table.rows,
        "expense_total": table.total,
        "small_charts": SmallCharts.load(table, items),
    }
