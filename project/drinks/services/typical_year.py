import calendar
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from itertools import takewhile

from django.utils.translation import gettext as _

from ...core.lib.translation import month_names
from ...core.lib.year_boundary import YearBoundary
from ..lib.drinks_frequency import ProfilePoint
from ..lib.drinks_risk import HEAVY_DAY_STDAV
from .model_services import DrinkModelService
from .profile_chart import ProfileLayer, profile_chart_dict, profile_chart_text

MONTHS = 12


@dataclass(frozen=True)
class MonthTotal:
    """One month of one year as the DB aggregates it: the Std Av, and the Drinking
    days it was spread over. Neither implies the other."""

    year: int
    month: int  # 1 = January
    stdav: float
    drinking_days: int


@dataclass(frozen=True)
class MonthPoint(ProfilePoint):
    """One pooled month. ``calendar_days``, the rate's denominator, counts only the
    days of that month each pooled year has reached."""

    month: int  # 1 = January


@dataclass(frozen=True)
class TypicalYearProfile:
    """Twelve months pooled across a span of years. Pure: rows and ``today`` in."""

    points: list[MonthPoint]
    pooled_range: "PooledRange | NoPooledRange"

    @property
    def has_data(self) -> bool:
        return self.pooled_range.has_data

    @property
    def reached_points(self) -> list[MonthPoint]:
        """The months some pooled year has reached; only the running year stops."""
        return list(takewhile(lambda point: point.calendar_days, self.points))

    @classmethod
    def pool(cls, rows: Sequence[MonthTotal], today: date) -> "TypicalYearProfile":
        """Only years carrying a Drink add days: an unlogged year is not abstinence,
        and a Coming year has no days to add yet."""
        years = sorted(
            {row.year for row in rows if YearBoundary(row.year, today).days_elapsed}
        )
        by_month = {
            month: MonthPoint(
                month=month,
                stdav=0.0,
                drinking_days=0,
                calendar_days=sum(
                    cls._days_reached(year, month, today) for year in years
                ),
            )
            for month in range(1, MONTHS + 1)
        }

        for row in (row for row in rows if row.year in years):
            point = by_month[row.month]
            by_month[row.month] = replace(
                point,
                stdav=point.stdav + row.stdav,
                drinking_days=point.drinking_days + row.drinking_days,
            )

        return cls(
            points=list(by_month.values()), pooled_range=cls._pooled_range(years)
        )

    @staticmethod
    def _pooled_range(years: list[int]) -> "PooledRange | NoPooledRange":
        if not years:
            return NoPooledRange()

        return PooledRange(years[0], years[-1])

    @staticmethod
    def _days_reached(year: int, month: int, today: date) -> int:
        """The days of one month of one year the calendar has reached: a finished
        year runs to Dec 31, the running one only to today."""
        end = YearBoundary(year, today).end_date

        if month > end.month:
            return 0
        if month < end.month:
            return calendar.monthrange(year, month)[1]

        return end.day


@dataclass(frozen=True)
class PooledRange:
    """The years a pooled layer is drawn from: as an ask, the user's; on a profile,
    the first and last of them that held records."""

    year_from: int
    year_to: int
    has_data = True

    @classmethod
    def resolve(cls, year: int, qty: int) -> "PooledRange | EveryYearPooled":
        if not qty:
            return EveryYearPooled()

        return cls(year - qty + 1, year)

    def profile(self, service: DrinkModelService, today: date) -> TypicalYearProfile:
        """One query however many years are pooled: the DB groups, this pools."""
        rows = [
            MonthTotal(**row)
            for row in service.sum_by_year_month(self.year_from, self.year_to)
        ]

        return TypicalYearProfile.pool(rows, today)


@dataclass(frozen=True)
class EveryYearPooled:
    """Every year on record pooled, the range a count of 0 asks for."""

    def profile(self, service: DrinkModelService, today: date) -> TypicalYearProfile:
        rows = [MonthTotal(**row) for row in service.sum_by_year_month_of_every_year()]

        return TypicalYearProfile.pool(rows, today)


@dataclass(frozen=True)
class NoPooledRange:
    """Nothing pooled: as an ask, the chart opens on the header year alone, at no
    query; on a profile, no year asked for held records. Pooling a decade behind
    the year is a reading to ask for, not to be given."""

    has_data = False

    def profile(self, service: DrinkModelService, today: date) -> TypicalYearProfile:
        return TypicalYearProfile.pool([], today)


@dataclass(frozen=True)
class TypicalYearChartViewModel:
    categories: list[str]
    year: ProfileLayer  # the header year, always drawn, always in front
    pooled: ProfileLayer  # the range the user asked to pool, behind it
    heavy_threshold: float
    text: dict[str, str]
    # the range actually pooled, for the range boxes — not plotted, so `as_dict`
    # leaves it out
    pooled_range: PooledRange | NoPooledRange

    @property
    def has_data(self) -> bool:
        return bool(self.layers)

    @property
    def layers(self) -> list[ProfileLayer]:
        """Back to front: the pooled range is the backdrop the header year is read
        against."""
        return [layer for layer in (self.pooled, self.year) if layer.has_data]

    @property
    def as_dict(self) -> dict:
        return profile_chart_dict(self)


class TypicalYear:
    """The header year, in front of a pooled range the user chose to ask for.
    No converter: the rate is a ratio and the intensity a Std Av harm metric."""

    @classmethod
    def build(
        cls,
        user,
        year: int,
        today: date,
        pooled: PooledRange | EveryYearPooled | NoPooledRange = NoPooledRange(),
    ) -> TypicalYearChartViewModel:
        """The header year, and the pooled range behind it if one was asked for.
        A query a layer: the range may not contain the header year."""
        service = DrinkModelService(user)

        return TypicalYearBuilder(
            year=PooledRange(year, year).profile(service, today),
            pooled=pooled.profile(service, today),
        ).chart()


class TypicalYearBuilder:
    def __init__(self, year: TypicalYearProfile, pooled: TypicalYearProfile):
        self._year = year
        self._pooled = pooled

    def chart(self) -> TypicalYearChartViewModel:
        return TypicalYearChartViewModel(
            categories=list(month_names().values()),
            year=self._layer(self._year),
            pooled=self._layer(self._pooled),
            heavy_threshold=HEAVY_DAY_STDAV,
            pooled_range=self._pooled.pooled_range,
            text=profile_chart_text(),
        )

    @classmethod
    def _layer(cls, profile: TypicalYearProfile) -> ProfileLayer:
        if not profile.has_data:
            return ProfileLayer()

        return ProfileLayer.from_points(profile.reached_points, cls._label(profile))

    @staticmethod
    def _label(profile: TypicalYearProfile) -> str:
        """The span this layer was drawn from, so a narrowed range never reads as
        everything and neither of two layers reads as the other."""
        year_from, year_to = (
            profile.pooled_range.year_from,
            profile.pooled_range.year_to,
        )

        if year_from == year_to:
            return str(year_to)

        return _("Pooled %(year_from)s–%(year_to)s") % {
            "year_from": year_from,
            "year_to": year_to,
        }
