from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property

from ...core.lib.stat_card import HIGH, LOW, MEDIUM
from ...core.lib.year_boundary import YearBoundary
from .drinks_stats import (
    DataRow,
    EmptyYearOverYear,
    YearOverYear,
    YearOverYearReading,
)

# In std av (10 g pure alcohol). UK CMO low-risk is 14 UK units of 8 g a week,
# so 14 * 8 / 10; the high-risk edge (~35 units) is a cited marker, not a cutoff.
WEEKLY_LOW_RISK_STDAV = 11.2
WEEKLY_HIGH_RISK_STDAV = 28.0
# A heavy drinking day: ~60 g alcohol in a single day. This is a daily total,
# not a single-occasion "binge" (which guidance defines per drinking session).
HEAVY_DAY_STDAV = 6.0
MONTHLY_HEAVY_LOW_RISK = 3.0
MONTHLY_HEAVY_HIGH_RISK = 6.0
# The calendar's levels, in std av: the darkest one starts at the guideline.
CALENDAR_LEVELS = (2.0, 4.0, HEAVY_DAY_STDAV)


def risk_band(figure: float, *, low_risk: float, high_risk: float) -> str:
    """The Risk band of a figure as it is shown: a weekly total rounded to 1 dp."""
    if figure > high_risk:
        return HIGH
    if figure > low_risk:
        return MEDIUM
    return LOW


@dataclass(frozen=True)
class WeeklyRiskZone:
    stdav: float
    state: str  # "low" | "medium" | "high"
    label: str  # ISO date of the week-start (Monday)
    end: str  # ISO date of the week-end (Sunday)
    has_data: bool = True


@dataclass(frozen=True)
class EmptyWeeklyRiskZone:
    stdav: float = 0.0
    state: str = "empty"
    label: str = ""
    end: str = ""
    has_data: bool = False


class RiskStats:
    """Alcohol harm-framing metrics derived from the daily (date, std av) series.

    Everything is measured in std av (medical units) so the guidelines apply
    regardless of the drink type selected elsewhere in the app.
    """

    def __init__(
        self,
        current_daily: Sequence[DataRow] = (),
        past_daily: Sequence[DataRow] = (),
        *,
        year: int,
        today: date,
    ):
        self._current_daily_records = current_daily
        self._past_daily_records = past_daily
        self._year = YearBoundary(year=year, today=today)
        self.current_year = self._year.year

    @property
    def days_elapsed(self) -> int:
        return self._year.days_elapsed

    @staticmethod
    def _week_start(day: date) -> date:
        return day - timedelta(days=day.weekday())

    @staticmethod
    def _week_end(monday: date) -> date:
        return monday + timedelta(days=6)

    @staticmethod
    def _aggregate_weekly_units(records: Iterable[DataRow]) -> dict[date, float]:
        weekly_units: dict[date, float] = defaultdict(float)
        for row in records:
            monday = RiskStats._week_start(row.date)
            weekly_units[monday] += row.stdav
        return dict(weekly_units)

    @cached_property
    def _current_weekly_units(self) -> dict[date, float]:
        return self._aggregate_weekly_units(self._current_daily_records)

    @cached_property
    def _past_clipped_records(self) -> list[DataRow]:
        """Previous-year rows up to the same month and day as the year end."""
        return self._year.clip(self._past_daily_records)

    @cached_property
    def _past_clipped_weekly_units(self) -> dict[date, float]:
        return self._aggregate_weekly_units(self._past_clipped_records)

    @staticmethod
    def _week_mondays(start_monday: date, end_monday: date):
        current = start_monday
        while current <= end_monday:
            yield current
            current += timedelta(days=7)

    def weekly_series(self) -> list[WeeklyRiskZone]:
        """Dense weekly totals from the first week of the year to the current week."""
        if not self._year.days_elapsed:
            return []

        first_monday = self._week_start(date(self.current_year, 1, 1))
        last_monday = self._week_start(self._year.end_date)
        units_by_week = self._current_weekly_units

        return [
            self._make_weekly_risk_zone(monday, units_by_week.get(monday, 0.0))
            for monday in self._week_mondays(first_monday, last_monday)
        ]

    def _make_weekly_risk_zone(self, monday: date, raw_stdav: float) -> WeeklyRiskZone:
        stdav = round(raw_stdav, 1)
        return WeeklyRiskZone(
            stdav=stdav,
            state=risk_band(
                stdav,
                low_risk=WEEKLY_LOW_RISK_STDAV,
                high_risk=WEEKLY_HIGH_RISK_STDAV,
            ),
            label=monday.isoformat(),
            end=self._week_end(monday).isoformat(),
        )

    def current_week(self) -> WeeklyRiskZone | EmptyWeeklyRiskZone:
        if not self._year.days_elapsed:
            return EmptyWeeklyRiskZone()

        monday = self._week_start(self._year.end_date)
        return self._make_weekly_risk_zone(
            monday, self._current_weekly_units.get(monday, 0.0)
        )

    def worst_week(self) -> WeeklyRiskZone | EmptyWeeklyRiskZone:
        weekly_units = self._current_weekly_units
        if not weekly_units:
            return EmptyWeeklyRiskZone()

        monday, raw_stdav = max(weekly_units.items(), key=lambda item: item[1])
        return self._make_weekly_risk_zone(monday, raw_stdav)

    def _compare_year_over_year(
        self, current: int, previous: int
    ) -> YearOverYearReading:
        if not self._past_daily_records:
            return EmptyYearOverYear(current)

        return YearOverYear(current, previous)

    def heavy_days(self) -> YearOverYearReading:
        current = self._count_heavy_days(self._current_daily_records)
        previous = self._count_heavy_days(self._past_clipped_records)
        return self._compare_year_over_year(current, previous)

    def weeks_over_guideline(self) -> YearOverYearReading:
        current = self._count_weeks_exceeding_guideline(self._current_weekly_units)
        previous = self._count_weeks_exceeding_guideline(
            self._past_clipped_weekly_units
        )
        return self._compare_year_over_year(current, previous)

    def monthly_heavy_days(self) -> list[int]:
        counts = [0] * 12
        for row in self._current_daily_records:
            if row.stdav > HEAVY_DAY_STDAV:
                counts[row.date.month - 1] += 1
        return counts

    @staticmethod
    def _count_heavy_days(records: Iterable[DataRow]) -> int:
        return sum(1 for row in records if row.stdav > HEAVY_DAY_STDAV)

    @staticmethod
    def _count_weeks_exceeding_guideline(weekly_units: dict[date, float]) -> int:
        return sum(
            1
            for total in weekly_units.values()
            if round(total, 1) > WEEKLY_LOW_RISK_STDAV
        )
