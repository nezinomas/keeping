from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property

from ...core.lib.date import ydays
from ...core.lib.money_cells import PERCENT_PLACES, rounded
from ...core.lib.year_boundary import YearBoundary
from .daily_limit import DailyLimit, NoDailyLimit
from .drinks_options import DrinkConverter
from .drinks_stats import DataRow, no_higher


@dataclass(frozen=True)
class RecentPeriodComparison:
    current_period_average: float  # std av in the most recent window
    previous_period_average: float  # std av in the equal-length window right before it
    # magnitude of the change, 0.0 when there is no prior baseline
    percentage_change: float
    improving: bool
    has_data: bool = True


@dataclass(frozen=True)
class EmptyRecentPeriodComparison:
    current_period_average: float = 0.0
    previous_period_average: float = 0.0
    percentage_change: float = 0.0
    improving: bool = False
    has_data: bool = False


@dataclass(frozen=True)
class YearToDateComparison:
    current_year_average: float  # std av consumed year-to-date
    previous_year_average: float  # std av consumed to the same month and day last year
    percentage_change: float
    improving: bool
    has_past: bool = True


@dataclass(frozen=True)
class EmptyYearToDateComparison:
    current_year_average: float
    previous_year_average: float = 0.0
    percentage_change: float = 0.0
    improving: bool = False
    has_past: bool = False


@dataclass(frozen=True)
class YearEndProjection:
    # by year-end at the current pace, in the unit a yearly total is read in
    projected_total: float
    # allowed for the whole year, in that same unit
    target_total: float
    percentage_difference: float  # % over (+) or under (-) the yearly target
    over: bool
    has_target: bool = True


@dataclass(frozen=True)
class EmptyYearEndProjection:
    projected_total: float
    target_total: float = 0.0
    percentage_difference: float = 0.0
    over: bool = False
    has_target: bool = False


class TrendStats:
    """Behaviour-change metrics derived from the daily (date, stdav) series."""

    def __init__(
        self,
        converter: DrinkConverter,
        current_daily: Sequence[DataRow] = (),
        past_daily: Sequence[DataRow] = (),
        limit: DailyLimit | NoDailyLimit = NoDailyLimit(),
        *,
        year: int,
        today: date,
    ):
        self._converter = converter
        self.limit = limit

        self._current_year_records = list(current_daily)
        self._past_year_records = list(past_daily)
        self._year = YearBoundary(year=year, today=today)
        self.current_year = self._year.year

    @staticmethod
    def _date_range(start: date, end: date) -> list[date]:
        return [start + timedelta(days=i) for i in range((end - start).days + 1)]

    @staticmethod
    def _percent_over(figure: float, base: float) -> float:
        """How far `figure` stands over (+) or under (-) `base`, in one decimal."""
        if not base:
            return 0.0

        # 1.7 against 1.6 is 6.249999999999991 in floats, a hair short of its half
        percent = round((figure - base) * 100 / base, 9)
        return float(rounded(percent, PERCENT_PLACES))

    @property
    def days_elapsed(self) -> int:
        return self._year.days_elapsed

    @property
    def unit(self) -> str:
        return self._converter.display_unit

    @property
    def decimals(self) -> int:
        return self._converter.display_decimals

    @cached_property
    def daily_volume(self) -> list[float]:
        """Dense day-by-day amount in the unit it is shown in (0 on days
        without records)."""
        by_date = self._current_by_date
        start = date(self.current_year, 1, 1)

        return [
            self._converter.stdav_to_display(by_date.get(day, 0.0))
            for day in self._date_range(start, self._year.last_day_reached)
        ]

    @cached_property
    def date_labels(self) -> list[str]:
        start = date(self.current_year, 1, 1)
        return [day.isoformat() for day in self._date_range(start, self._year.end_date)]

    @cached_property
    def cumulative_categories(self) -> list[str]:
        start = date(self.current_year, 1, 1)
        end = date(self.current_year, 12, 31)
        return [day.isoformat() for day in self._date_range(start, end)]

    @property
    def total_unit(self) -> str:
        return self._converter.total_unit

    def as_total(self, stdav: float) -> float:
        """A Std Av figure in the unit a total is read in, so a card never
        reports Std Av under a dropdown set to beer."""
        return self._converter.stdav_to_total(stdav)

    def _running_total(self, by_date: dict[date, float], end: date) -> list[float]:
        """Day-by-day running total in ``total_unit``, Jan 1 to ``end``."""
        cum = 0.0
        series = []
        for day in self._date_range(date(self.current_year, 1, 1), end):
            cum += self._converter.stdav_to_total(by_date.get(day, 0.0))
            series.append(cum)
        return series

    @cached_property
    def cumulative_current_year(self) -> list[float]:
        return self._running_total(self._current_by_date, self._year.last_day_reached)

    @cached_property
    def cumulative_past_year(self) -> list[float]:
        by_date: dict[date, float] = defaultdict(float)
        for row in self._past_year_records:
            by_date[self._year.this_years_day(row.date)] += row.stdav

        # under a Coming year last year is still running, and its line ends today
        last_year = YearBoundary(year=self.current_year - 1, today=self._year.today)
        end = self._year.this_years_day(last_year.last_day_reached)
        return self._running_total(by_date, end)

    @cached_property
    def cumulative_target(self) -> list[float]:
        days = ydays(self.current_year)
        if not self.limit.is_set:
            return [0.0] * days

        # the target is already a daily amount in the shown unit, so the pace is
        # just that amount accumulated — only the total scale still applies
        pace = self._converter.display_to_total(self.limit.amount)
        return [pace * i for i in range(1, days + 1)]

    def calculate_rolling_average(self, window: int) -> list[float]:
        """Trailing mean per day in ``unit``, aligned to ``date_labels``.

        The window is seeded with the ``window - 1`` days before Jan 1 (pulled
        from the previous year) and always divided by the full window, so the
        line doesn't spike at the year start when only a day or two would
        otherwise be available to average.
        """
        lookup = self._stdav_by_date
        start = date(self.current_year, 1, 1) - timedelta(days=window - 1)

        series = [
            self._converter.stdav_to_display(lookup.get(day, 0.0))
            for day in self._date_range(start, self._year.last_day_reached)
        ]

        return [
            sum(series[i - window + 1 : i + 1]) / window
            for i in range(window - 1, len(series))
        ]

    def compare_recent_period(
        self, days: int
    ) -> RecentPeriodComparison | EmptyRecentPeriodComparison:
        """Most recent ``days`` vs the equal-length window right before it."""
        end = self._year.end_date
        current_start = end - timedelta(days=days)
        previous_start = end - timedelta(days=2 * days)
        lookup = self._stdav_by_date

        recent_avg = sum(v for d, v in lookup.items() if current_start < d <= end)
        previous_avg = sum(
            v for d, v in lookup.items() if previous_start < d <= current_start
        )

        if not recent_avg and not previous_avg:
            return EmptyRecentPeriodComparison()

        return RecentPeriodComparison(
            recent_avg,
            previous_avg,
            abs(self._percent_over(recent_avg, previous_avg)),
            improving=no_higher(recent_avg, previous_avg),
        )

    def compare_year_to_date(self) -> YearToDateComparison | EmptyYearToDateComparison:
        current = sum(row.stdav for row in self._current_year_records)

        if not self._past_year_records:
            return EmptyYearToDateComparison(current)

        past = sum(row.stdav for row in self._year.clip(self._past_year_records))

        return YearToDateComparison(
            current,
            past,
            abs(self._percent_over(current, past)),
            improving=no_higher(current, past),
        )

    def calculate_projection(self) -> YearEndProjection | EmptyYearEndProjection:
        # the target is a daily amount in the shown unit, so the pace is taken
        # there too and only then scaled to a year
        days_passed = len(self.daily_volume)
        pace = sum(self.daily_volume) / days_passed if days_passed else 0.0
        days = ydays(self.current_year)

        projected = self._converter.display_to_total(pace * days)

        if not self.limit.is_set:
            return EmptyYearEndProjection(projected)

        allowed = self._converter.display_to_total(self.limit.amount * days)

        return YearEndProjection(
            projected,
            allowed,
            self._percent_over(projected, allowed),
            over=projected > allowed,
        )

    @cached_property
    def _stdav_by_date(self) -> dict[date, float]:
        """Date -> std av across the current and previous year (for windows
        that straddle the year boundary)."""
        lookup = {row.date: row.stdav for row in self._past_year_records}
        lookup.update(self._current_by_date)
        return lookup

    @cached_property
    def _current_by_date(self) -> dict[date, float]:
        return {row.date: row.stdav for row in self._current_year_records}
