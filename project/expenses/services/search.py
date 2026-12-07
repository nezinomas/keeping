from dataclasses import dataclass
from datetime import date

from django.db.models import Count, QuerySet, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.template.defaultfilters import floatformat
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from ...core.lib.convert_price import int_cents_to_float
from ...core.lib.money_cells import CELL_PLACES, NOTHING, amount, euros
from ...core.lib.search import generic_search
from ...core.lib.stat_card import Card, EmptyStatCard, StatCard
from ...core.lib.translation import month_names
from ...core.lib.year_boundary import YearBoundary
from ...core.mixins.search import SearchTotals
from .model_services import ExpenseModelService

# what a search's matches span: a chart's bar per year, per month, or no chart
YEARS = "years"
MONTHS = "months"
ONE_MONTH = "one month"
NO_MATCH = "no match"

# a charted span's (chart title, average title)
CHART_TITLES = {
    YEARS: (gettext_lazy("Sum per year"), gettext_lazy("Average per year")),
    MONTHS: (gettext_lazy("Sum per month"), gettext_lazy("Average per month")),
}


def search_expenses(user, search_str):
    service = ExpenseModelService(user)
    qs = generic_search(
        service.items(), search_str, ["expense_type__title", "expense_name__title"]
    )

    return service.expenses_list(qs)


class ExpenseTotals(SearchTotals):
    sum_price: int
    sum_quantity: int
    average: float


def search_totals(qs) -> ExpenseTotals:
    totals = qs.aggregate(
        count=Count("id"),
        sum_price=Coalesce(Sum("price"), 0),
        sum_quantity=Coalesce(Sum("quantity"), 0),
    )
    totals["average"] = 0.0
    if totals["sum_quantity"]:
        totals["average"] = totals["sum_price"] / totals["sum_quantity"]

    return totals


def _span(first: date, last: date) -> str:
    if first.year != last.year:
        return YEARS
    if first.month != last.month:
        return MONTHS
    return ONE_MONTH


@dataclass(frozen=True)
class SumSeries:
    """A search's sums: a bar per year when its matches span years, per month inside
    one year, none inside one month. A bar not read whole yet (a year from today's on,
    a month after today) is unfinished: drawn faded and left out of the average; a
    month after today with no match is a gap."""

    span: str
    categories: list[str]
    sums: list[int]
    unfinished: list[bool]
    gaps: list[bool]
    first: date
    last: date

    @classmethod
    def build(cls, qs: QuerySet, today: date) -> "SumSeries":
        months = {
            row["month"]: row["sum"]
            for row in qs.order_by()
            .annotate(month=TruncMonth("date"))
            .values("month")
            .annotate(sum=Sum("price"))
        }
        if not months:
            return cls(NO_MATCH, [], [], [], [], today, today)

        first, last = min(months), max(months)
        span = _span(first, last)
        if span == YEARS:
            return cls._years(months, first, last, today)
        if span == MONTHS:
            return cls._months(months, first, last, today)
        return cls(span, [], [], [], [], first, last)

    @classmethod
    def _years(cls, months: dict, first: date, last: date, today: date) -> "SumSeries":
        years = range(first.year, last.year + 1)
        sums = [
            sum(cents for month, cents in months.items() if month.year == year)
            for year in years
        ]
        boundaries = [YearBoundary(year, today) for year in years]
        unfinished = [
            boundary.is_current or boundary.is_coming for boundary in boundaries
        ]
        gaps = [False] * len(years)

        return cls(
            YEARS, [str(year) for year in years], sums, unfinished, gaps, first, last
        )

    @classmethod
    def _months(cls, months: dict, first: date, last: date, today: date) -> "SumSeries":
        reached = YearBoundary(first.year, today).months_elapsed
        days = [date(first.year, number, 1) for number in range(1, 13)]
        sums = [months.get(day, 0) for day in days]
        unfinished = [number > reached for number in range(1, 13)]
        gaps = [
            day not in months and late
            for day, late in zip(days, unfinished, strict=True)
        ]

        return cls(
            MONTHS, list(month_names().values()), sums, unfinished, gaps, first, last
        )

    @property
    def counted(self) -> list[int]:
        """The sums the average reads: every bar read whole, a finished year or a
        month up to today's."""
        return [
            cents
            for cents, late in zip(self.sums, self.unfinished, strict=True)
            if not late
        ]

    @property
    def average(self) -> float:
        counted = self.counted
        return sum(counted) / len(counted) if counted else 0.0

    @property
    def _titles(self) -> tuple[str, str]:
        return CHART_TITLES.get(self.span, ("", ""))

    @property
    def chart(self) -> dict:
        if not self.title:
            return {}

        chart = {
            "categories": self.categories,
            # a gap is Highcharts' null
            "data": [
                None if gap else int_cents_to_float(cents)
                for cents, gap in zip(self.sums, self.gaps, strict=True)
            ],
            "unfinished": self.unfinished,
            "text": {
                "sum": _("Sum"),
                "average": str(self.average_title),
                "unfinished": _("Not counted in the average"),
            },
        }
        # no bar read whole, no rule
        if self.counted:
            chart["average"] = int_cents_to_float(self.average)

        return chart

    @property
    def title(self) -> str:
        return str(self._titles[0])

    @property
    def average_title(self) -> str:
        return str(self._titles[1])

    @property
    def period(self) -> str:
        """What the matches span: years, a year, or a month."""
        return {
            YEARS: f"{self.first.year}–{self.last.year}",
            MONTHS: str(self.first.year),
        }.get(self.span, f"{self.first:%Y-%m}")

    @property
    def average_note(self) -> str:
        """The bars the average reads: its months, or its finished years."""
        count = len(self.counted)
        if self.span == MONTHS:
            return ngettext("%(count)s month", "%(count)s months", count) % {
                "count": count
            }

        finished = self.categories[:count]
        if count == 1:
            return finished[0]
        return f"{finished[0]}–{finished[-1]}"


def search_cards(totals: ExpenseTotals, series: SumSeries) -> list[Card]:
    """A search's Cards: every match counted, not only the page shown, and the chart's
    average when some bar is read whole (Q18.4)."""
    unit_title = _("Average unit price")
    # no quantity: the empty mark, as the foot draws it (Q18.11), and an empty
    # unit-price Card (Q18.13)
    quantity = NOTHING
    unit_price: Card = EmptyStatCard(unit_title)
    if totals["sum_quantity"]:
        quantity = floatformat(totals["sum_quantity"], "0g")
        # a unit's price keeps its cents (user, 2026-11-24, L6)
        unit_price = StatCard(
            unit_title,
            value=euros(totals["average"], CELL_PLACES),
            note=_("sum / quantity"),
        )

    cards: list[Card] = [
        StatCard(
            _("Quantity"),
            value=quantity,
            note=series.period,
        ),
        StatCard(
            _("Sum"),
            value=amount(totals["sum_price"]),
            note=ngettext("%(count)s record", "%(count)s records", totals["count"])
            % {"count": totals["count"]},
        ),
        unit_price,
    ]
    if series.counted:
        cards.append(
            StatCard(
                series.average_title,
                value=euros(series.average),
                note=series.average_note,
            )
        )

    return cards
