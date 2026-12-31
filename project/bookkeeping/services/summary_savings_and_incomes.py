from dataclasses import dataclass, field
from datetime import date

from django.utils.translation import gettext as _

from ...core.lib.date import years_to_date
from ...core.lib.money_cells import percent, share_percent
from ...core.lib.stat_card import Card, EmptyStatCard, StatCard
from ...core.templatetags.cell_format import percentformat
from ...incomes.services.model_services import IncomeModelService
from ...savings.services.model_services import SavingModelService
from ...users.models import User
from ..lib.span import AnySpan, every_year, sums_by_year
from .savings import saved_percent, saved_share


@dataclass
class Data:
    user: User
    incomes: list = field(init=False, default_factory=list)
    savings: list = field(init=False, default_factory=list)

    def __post_init__(self):
        self.incomes = IncomeModelService(self.user).sum_by_year()
        self.savings = SavingModelService(self.user).sum_by_year()


@dataclass(frozen=True)
class SavedYear:
    """A year's incomes and Savings and the Saved share; a year with no incomes has
    no share: `NO_BASE_PERCENT` (Q39)."""

    year: int
    incomes: int
    savings: int

    @property
    def share(self) -> float:
        return saved_percent(self.savings, self.incomes)

    @property
    def has_incomes(self) -> bool:
        return self.incomes != 0

    @property
    def has_share(self) -> bool:
        return self.has_incomes and self.savings != 0

    @property
    def share_label(self) -> str:
        """The share in whole numbers, as the chart prints it on the bar."""
        return f"{share_percent(self.share)}%" if self.has_share else ""

    @property
    def share_figure(self) -> str:
        """The share to one decimal, as the chart's tooltip says it."""
        return percent(self.share) if self.has_share else ""


def _years_note(years: list[int]) -> str:
    if len(years) == 1:
        return str(years[0])
    return f"{years[0]}–{years[-1]}"


class Service:
    def __init__(self, data: Data, to_date: list[int]):
        """A row for each year from the first record to the running one, widened to
        the rows: a Coming year's (Q04.6), a Saving's before the first record."""
        incomes, savings = sums_by_year(data.incomes), sums_by_year(data.savings)
        self.records = bool(incomes or savings)
        self._rows = [
            SavedYear(year, incomes.get(year, 0), savings.get(year, 0))
            for year in every_year([*incomes, *savings, *to_date])
        ]

    def chart_data(self, span: AnySpan, running: int) -> list[SavedYear]:
        """Each year's row as every Span computes it, only the years `span` keeps."""
        kept = span.cut([row.year for row in self._rows], running)
        return [row for row in self._rows if row.year in kept]

    def cards(self, span: AnySpan, running: int) -> list[Card]:
        """The running year's Saved share, the average of the years `span` keeps
        and the largest of every year; no Card reads a Coming year (Q34,
        Q06.20)."""
        title = _("Saved in %(year)s") % {"year": running}
        largest_title = _("Largest share")
        if not self.records:
            return [
                EmptyStatCard(title),
                EmptyStatCard(span.average_title),
                EmptyStatCard(largest_title),
            ]

        running_row = next(row for row in self._rows if row.year == running)
        lived = [row for row in self._rows if row.year <= running]
        return [
            saved_share(running_row.savings, running_row.incomes, title),
            self._average_card(span, lived, running),
            self._largest_card(largest_title, lived),
        ]

    @staticmethod
    def _average_card(span: AnySpan, lived: list[SavedYear], running: int) -> Card:
        """The years `span` keeps, a sum over a sum, never a mean of shares; a year
        with no incomes adds its Savings."""
        kept = span.cut([row.year for row in lived], running)
        rows = [row for row in lived if row.year in kept]
        share = saved_percent(
            sum(row.savings for row in rows), sum(row.incomes for row in rows)
        )
        return StatCard(
            span.average_title,
            value=percentformat(share),
            note=_years_note([row.year for row in rows]),
        )

    @staticmethod
    def _largest_card(title: str, lived: list[SavedYear]) -> Card:
        """A year with no incomes has no share; of two alike, the later year."""
        earned = [row for row in lived if row.has_incomes]
        if not earned:
            return EmptyStatCard(title)

        largest = max(earned, key=lambda row: (row.share, row.year))
        return StatCard(
            title, value=percentformat(largest.share), note=str(largest.year)
        )


def _chart(rows: list[SavedYear]) -> dict:
    return {
        "categories": [row.year for row in rows],
        "incomes": [row.incomes for row in rows],
        "savings": [row.savings for row in rows],
        "share_labels": [row.share_label for row in rows],
        "share_figures": [row.share_figure for row in rows],
        "incomes_title": _("Incomes"),
        "savings_title": _("Savings"),
        "share_title": _("Share"),
        "amounts_title": _("€ a year"),
    }


def load_service(user: User, today: date, span: AnySpan) -> dict:
    service = Service(Data(user), years_to_date(user, today))
    rows = service.chart_data(span, today.year)

    return {
        "records": service.records,
        "cards": service.cards(span, today.year),
        "chart_saved": _chart(rows),
    }
