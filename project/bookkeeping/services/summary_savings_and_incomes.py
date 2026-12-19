from dataclasses import dataclass, field
from datetime import date

from django.utils.translation import gettext as _

from ...core.lib.date import years_to_date
from ...core.lib.stat_card import Card, EmptyStatCard, StatCard
from ...core.templatetags.cell_format import percentformat
from ...incomes.services.model_services import IncomeModelService
from ...savings.services.model_services import SavingModelService
from ...users.models import User
from ..lib.balance_rows import NO_BASE_PERCENT
from ..lib.span import FIVE, AnySpan, every_year
from .savings import saved_share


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
    """A year's incomes and Savings, the Saved share and which of them it holds:
    `saved` both, `no_savings` incomes alone, `no_incomes` Savings alone, `neither`.
    A year with no incomes has no share: `NO_BASE_PERCENT` (Q39)."""

    year: int
    incomes: int
    savings: int
    share: float
    state: str

    @property
    def has_incomes(self) -> bool:
        return self.state in ("saved", "no_savings")

    @property
    def has_savings(self) -> bool:
        return self.state in ("saved", "no_incomes")

    @property
    def has_share(self) -> bool:
        return self.state == "saved"


def _share(savings: int, incomes: int) -> float:
    if not incomes:
        return NO_BASE_PERCENT
    return savings / incomes * 100


def saved_year(year: int, incomes: int, savings: int) -> SavedYear:
    state = "neither"
    if incomes and savings:
        state = "saved"
    elif incomes:
        state = "no_savings"
    elif savings:
        state = "no_incomes"
    return SavedYear(year, incomes, savings, _share(savings, incomes), state)


def _sums(rows: list) -> dict:
    return {row["year"]: row["sum"] for row in rows}


def _years_note(years: list[int]) -> str:
    if len(years) == 1:
        return str(years[0])
    return f"{years[0]}–{years[-1]}"


class Service:
    def __init__(self, data: Data, to_date: list[int]):
        """A row for each year from the first record to the running one, widened to
        the rows: a Coming year's (Q04.6), a Saving's before the first record."""
        incomes, savings = _sums(data.incomes), _sums(data.savings)
        self.records = bool(incomes or savings)
        self._rows = [
            saved_year(year, incomes.get(year, 0), savings.get(year, 0))
            for year in every_year([*incomes, *savings, *to_date])
        ]

    def chart_data(self, span: AnySpan, running: int) -> list[SavedYear]:
        """Each year's row as every Span computes it, only the years `span` keeps."""
        kept = span.cut([row.year for row in self._rows], running)
        return [row for row in self._rows if row.year in kept]

    def cards(self, running: int) -> list[Card]:
        """The running year's Saved share, the five years' and the largest; no
        Card reads a Coming year, whatever the Span (Q34, Q06.20)."""
        title = _("Saved in %(year)s") % {"year": running}
        average_title, largest_title = _("5-year average"), _("Largest share")
        if not self.records:
            return [
                EmptyStatCard(title),
                EmptyStatCard(average_title),
                EmptyStatCard(largest_title),
            ]

        running_row = next(row for row in self._rows if row.year == running)
        lived = [row for row in self._rows if row.year <= running]
        return [
            saved_share(running_row.savings, running_row.incomes, title),
            self._average_card(average_title, lived, running),
            self._largest_card(largest_title, lived),
        ]

    @staticmethod
    def _average_card(title: str, lived: list[SavedYear], running: int) -> Card:
        """The five calendar years ending at the running year, a sum over a sum,
        never a mean of shares; a year with no incomes adds its Savings."""
        kept = FIVE.cut([row.year for row in lived], running)
        rows = [row for row in lived if row.year in kept]
        share = _share(
            sum(row.savings for row in rows), sum(row.incomes for row in rows)
        )
        return StatCard(
            title,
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


@dataclass(frozen=True)
class SavedTotal:
    """The rows shown summed, its share a sum over a sum (Q9)."""

    incomes: int
    savings: int
    share: float


def saved_total(rows: list[SavedYear]) -> SavedTotal:
    incomes = sum(row.incomes for row in rows)
    savings = sum(row.savings for row in rows)
    return SavedTotal(incomes, savings, _share(savings, incomes))


def _chart(rows: list[SavedYear]) -> dict:
    return {
        "categories": [row.year for row in rows],
        "incomes": [row.incomes for row in rows],
        "savings": [row.savings for row in rows],
        # a year with no incomes has no share: Highcharts' null gap (Avoid None 5)
        "shares": [row.share if row.has_incomes else None for row in rows],
        "states": [row.state for row in rows],
        "incomes_title": _("Incomes"),
        "savings_title": _("Savings"),
        "share_title": _("Share"),
        "amounts_title": _("€ a year"),
        "shares_title": _("Saved share of incomes, %"),
    }


def load_service(user: User, today: date, span: AnySpan) -> dict:
    service = Service(Data(user), years_to_date(user, today))
    rows = service.chart_data(span, today.year)

    return {
        "records": service.records,
        "cards": service.cards(today.year),
        "chart_saved": _chart(rows),
        "saved_rows": rows[::-1],
        "saved_total": saved_total(rows),
    }
