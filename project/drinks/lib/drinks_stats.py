import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from ...core.lib.year_boundary import YearBoundary
from ..lib.drinks_options import DrinkConverter, stdav_to_alcohol


def days_dry_until(year: int, today: date) -> date:
    """The day a year's Days dry counts to: today, or a finished year's 31 December."""
    return min(today, date(year, 12, 31))


def no_higher(current: float, previous: float) -> bool:
    """One total split over other days sums to a float a hair apart: still equal."""
    return current - previous < 1e-9


@dataclass(frozen=True)
class DataRow:
    date: date
    qty: float
    stdav: float


@dataclass(frozen=True)
class MonthlyStatsDTO:
    # in the unit the selected drink type is shown in, not always ml
    # one value per month the year has reached
    total_volume: list[float]
    avg_daily_volume: list[float]
    total_quantity: list[float]
    total_stdav: list[float]


@dataclass(frozen=True)
class YearlyStatsDTO:
    avg_daily_volume: float
    total_quantity: float
    stdav: float
    pure_alcohol_liters: float


@dataclass(frozen=True)
class YearOverYear:
    """One figure this year beside the same figure last year, up to the same day."""

    current: float
    previous: float

    has_past = True

    @property
    def improving(self) -> bool:
        """Less is improving, so a figure where more is better needs its own
        rule. Equal improves: last year is not above itself."""
        return no_higher(self.current, self.previous)


@dataclass(frozen=True)
class EmptyYearOverYear:
    """The same reading with no year behind it: the figure stands alone."""

    current: float

    previous = 0.0
    improving = False
    has_past = False


YearOverYearReading = YearOverYear | EmptyYearOverYear


class DrinkStats:
    def __init__(
        self,
        converter: DrinkConverter,
        data: Sequence[DataRow] = (),
        *,
        year: int,
        today: date,
    ):
        self.converter = converter
        self.data = data
        self._year = YearBoundary(year=year, today=today)
        self.year = self._year.year

    @cached_property
    def monthly(self) -> MonthlyStatsDTO:
        # a running year's December drawn as 0.0 cannot be told apart from a
        # December with no Drink in it, so the series ends at the month reached
        month = self._year.months_elapsed
        months = self._whole_year

        return MonthlyStatsDTO(
            total_volume=months.total_volume[:month],
            avg_daily_volume=months.avg_daily_volume[:month],
            total_quantity=months.total_quantity[:month],
            total_stdav=months.total_stdav[:month],
        )

    @cached_property
    def _whole_year(self) -> MonthlyStatsDTO:
        monthly_stdav = [0.0] * 12
        monthly_qty = [0.0] * 12

        for row in self.data:
            m = row.date.month - 1
            monthly_stdav[m] += row.stdav
            monthly_qty[m] += row.qty

        # into the unit it is shown in, then daily averages
        total_volume = [self.converter.stdav_to_display(v) for v in monthly_stdav]
        avg_daily_volume = [
            self._avg(v, calendar.monthrange(self.year, i)[1])
            for i, v in enumerate(total_volume, 1)
        ]

        return MonthlyStatsDTO(
            total_volume=total_volume,
            avg_daily_volume=avg_daily_volume,
            total_quantity=monthly_qty,
            total_stdav=monthly_stdav,
        )

    @cached_property
    def yearly(self) -> YearlyStatsDTO:
        months = self.monthly
        days_passed = self._year.days_elapsed
        total_volume = sum(months.total_volume)
        total_quantity = sum(months.total_quantity)
        stdav = sum(months.total_stdav)
        pure_alcohol_liters = stdav_to_alcohol(stdav)

        return YearlyStatsDTO(
            avg_daily_volume=self._avg(total_volume, days_passed),
            total_quantity=total_quantity,
            stdav=stdav,
            pure_alcohol_liters=pure_alcohol_liters,
        )

    def _avg(self, total: float, days: int) -> float:
        return total / days if days else 0.0
