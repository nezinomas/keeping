from collections import Counter
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from django.db.models import F

from ...core.lib.day_stats import NoPastRecord, PastRecord
from ...core.lib.year_boundary import YearBoundary
from ...users.models import User
from ..lib.rhythm import Rhythm
from .model_services import CountModelService


@dataclass
class CounterLife:
    """Every Record a Counter holds, read once and shared by everything a Tab
    draws — the Cards and the charts read the same list or they disagree."""

    records: list[dict]
    boundary: YearBoundary

    @classmethod
    def read(cls, user: User, slug: str, year: int, today: date) -> "CounterLife":
        return cls(
            records=list(
                CountModelService(user)
                .counter_items(slug)
                .values("date", qty=F("quantity"))
            ),
            boundary=YearBoundary(year, today),
        )

    @cached_property
    def rhythm(self) -> Rhythm:
        return Rhythm(self.records, self.boundary)

    @cached_property
    def year_total(self) -> float:
        return self.totals_by_year.get(self.boundary.year, 0.0)

    @property
    def total_ever(self) -> float:
        return float(sum(self.totals_by_year.values()))

    @cached_property
    def totals_by_year(self) -> dict[int, float]:
        totals: Counter[int] = Counter()
        for record in self.records:
            totals[record["date"].year] += record["qty"]

        return dict(sorted(totals.items()))

    @cached_property
    def days_of_year(self) -> list[dict]:
        """The year's Records summed by date, earliest first: the calendar's days."""
        totals: Counter[date] = Counter()
        for record in self.records:
            if record["date"].year == self.boundary.year:
                totals[record["date"]] += record["qty"]

        return [{"date": day, "qty": qty} for day, qty in sorted(totals.items())]

    @property
    def first_year(self) -> int:
        return min(self.totals_by_year, default=0)

    @property
    def span(self) -> str:
        """A chart that pools must caption the years it pooled."""
        years = list(self.totals_by_year)

        if not years:
            return str(self.boundary.year)

        return str(years[0]) if len(years) == 1 else f"{years[0]}–{years[-1]}"

    @cached_property
    def earlier(self) -> PastRecord | NoPastRecord:
        """The last Record before the year on view, so the year's first Gap
        reaches back into the year before it."""
        past = [
            record["date"]
            for record in self.records
            if record["date"].year < self.boundary.year
        ]

        if not past:
            return NoPastRecord()

        return PastRecord(max(past))
