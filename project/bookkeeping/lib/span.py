from collections.abc import Iterable
from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy


@dataclass(frozen=True)
class Span:
    """The years a Summary Tab draws: the last `length` calendar years ending at the
    running year, and every year after it (core's *Coming year*)."""

    path: str
    label: str
    average_title: str
    length: int

    def cut(self, years: Iterable[int], running: int) -> list[int]:
        return [year for year in years if year > running - self.length]


@dataclass(frozen=True)
class AllYears:
    """*Visi metai*: every year kept."""

    path: str
    label: str
    average_title: str

    def cut(self, years: Iterable[int], running: int) -> list[int]:
        return list(years)


AnySpan = Span | AllYears

FIVE = Span("5", pgettext_lazy("span", "5 years"), _("5-year average"), 5)
TEN = Span("10", _("10 years"), _("10-year average"), 10)
ALL = AllYears("all", _("All years"), _("All-years average"))
SPANS = (FIVE, TEN, ALL)


def sums_by_year(rows: Iterable[dict]) -> dict[int, int]:
    """A year sum's rows as the sum of each year."""
    return {row["year"]: row["sum"] for row in rows}


def every_year(years: list[int]) -> list[int]:
    """Each year from the first to the last, one with no rows too (Q05.14)."""
    if not years:
        return []

    return list(range(min(years), max(years) + 1))


def resolve(path: str) -> AnySpan:
    return {span.path: span for span in SPANS}[path]
