from dataclasses import dataclass, field
from datetime import date as dt_date
from functools import cached_property

from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils.translation import gettext as _

from ...core.lib.calendar_grid import CalendarGrid
from ...core.lib.date import ydays
from ...core.lib.day_stats import NoPastRecord, PastRecord
from ...core.lib.stat_card import (
    HIGH,
    LOW,
    Card,
    ComparisonStatCard,
    EmptyStatCard,
    LevelStatCard,
    StatCard,
)
from ...core.lib.translation import month_names
from ...core.lib.year_boundary import YearBoundary
from ..lib.chart_view_model import ChartViewModel
from ..lib.daily_limit import DailyLimit, NoDailyLimit
from ..lib.drink_types import DrinkType
from ..lib.drinks_frequency import FrequencyStats
from ..lib.drinks_options import DrinkConverter
from ..lib.drinks_risk import CALENDAR_LEVELS
from ..lib.drinks_stats import (
    DrinkStats,
    EmptyYearOverYear,
    YearOverYear,
    YearOverYearReading,
)
from ..tabs import TABS
from .consumption_year import ConsumptionYear
from .model_services import DrinkTargetDTO, NoDrinkTarget


@dataclass(frozen=True)
class QuantityChartViewModel(ChartViewModel):
    categories: list[str]
    data: list[float]
    text: dict[str, str]


@dataclass(frozen=True)
class ConsumptionChartViewModel(ChartViewModel):
    categories: list[str]
    data: list[float]
    text: dict[str, str]
    limit: DailyLimit | NoDailyLimit
    avg: float
    has_avg: bool
    decimals: int


@dataclass(frozen=True)
class DryDaysViewModel:
    date: dt_date
    delta: int

    has_data = True


@dataclass(frozen=True)
class NoDryDaysViewModel:
    has_data = False


@dataclass(frozen=True)
class ConversionRowViewModel:
    title: str
    total: float
    per_day: float
    per_week: float
    per_month: float
    is_total: bool


@dataclass(frozen=True)
class StdAvViewModel:
    items: list[ConversionRowViewModel] = field(default_factory=list)


class IndexTab:
    @classmethod
    def build(cls, user, year: int, today: dt_date) -> dict:
        records = ConsumptionYear(user, year, today)
        boundary = YearBoundary(year, today)

        builder = IndexBuilder(
            converter=records.converter,
            drink_stats=DrinkStats(
                records.converter, records.monthly, year=year, today=boundary.today
            ),
            previous_stats=DrinkStats(
                records.converter,
                records.previous.daily,
                year=year - 1,
                today=boundary.previous_end_date,
            ),
            frequency_stats=FrequencyStats(
                current_daily=records.daily,
                past_daily=records.previous.daily,
                year=year,
                today=boundary.today,
            ),
            limit=records.limit,
            target=records.target,
            latest=records.latest,
            today=boundary.today,
        )

        return {
            "chart_quantity": builder.chart_quantity(),
            "chart_consumption": builder.chart_consumption(),
            "tbl_std_av": builder.tbl_std_av(),
            "cards": builder.get_cards(),
            "calendar": CalendarGrid.build(
                boundary,
                daily_data=records.daily_rows,
                earlier=records.earlier,
                unit="Std Av",
                thresholds=CALENDAR_LEVELS,
                value_key="stdav",
                empty_title=_("No drink"),
                low_title=_("No drink"),
                high_title=_("Heavy day"),
            ),
        }


class IndexBuilder:
    def __init__(
        self,
        converter: DrinkConverter,
        drink_stats: DrinkStats,
        today: dt_date,
        previous_stats: DrinkStats,
        frequency_stats: FrequencyStats,
        limit: DailyLimit | NoDailyLimit = NoDailyLimit(),
        target: DrinkTargetDTO | NoDrinkTarget = NoDrinkTarget(),
        latest: PastRecord | NoPastRecord = NoPastRecord(),
    ):
        self._limit = limit
        self._target = target
        self._latest = latest
        self._today = today
        self._drink_stats = drink_stats
        self._previous_stats = previous_stats
        self._frequency_stats = frequency_stats
        self._converter = converter

    def chart_quantity(self) -> QuantityChartViewModel:
        return QuantityChartViewModel(
            categories=list(month_names().values()),
            data=self._drink_stats.monthly.total_quantity,
            text={"quantity": _("Quantity")},
        )

    def chart_consumption(self) -> ConsumptionChartViewModel:
        unit = self._converter.display_unit
        return ConsumptionChartViewModel(
            categories=list(month_names().values()),
            data=self._drink_stats.monthly.avg_daily_volume,
            limit=self._limit,
            avg=self._drink_stats.yearly.avg_daily_volume,
            has_avg=not self._boundary.is_coming,
            decimals=self._converter.display_decimals,
            text={
                "limit": _("Limit"),
                "alcohol": f"{_('Alcohol consumption per day')}, {unit}",
                "unit": unit,
            },
        )

    def tbl_dry_days(self) -> DryDaysViewModel | NoDryDaysViewModel:
        if not self._latest.has_record:
            return NoDryDaysViewModel()

        return DryDaysViewModel(self._latest.date, self._latest.days_to(self._today))

    def get_cards(self) -> list[Card]:
        return [
            self._card_dry_days(),
            self._card_drinking_days(),
            self._card_std_drinks(),
            self._card_avg_per_day(),
            self._card_pure_alcohol(),
            self._card_limit(),
        ]

    @staticmethod
    def _last_year(value: str) -> str:
        return f"{_('Last year')} {value}"

    @staticmethod
    def _arrow_note() -> str:
        return _("The arrow compares with last year, up to the same date.")

    def _against_last_year(
        self, current: float, previous: float
    ) -> YearOverYearReading:
        if not self._previous_stats.yearly.total_quantity:
            return EmptyYearOverYear(current)

        return YearOverYear(current, previous)

    @property
    def _no_drinks_this_year(self) -> bool:
        return not self._drink_stats.yearly.total_quantity

    @staticmethod
    def _no_data(title: str) -> Card:
        return EmptyStatCard(title, _("No data"))

    def _card_dry_days(self) -> Card:
        title = _("Days dry")
        dry = self.tbl_dry_days()

        if not dry.has_data:
            return self._no_data(title)

        return StatCard(
            title=title,
            value=str(dry.delta),
            note=dry.date.strftime("%Y-%m-%d"),
        )

    def _card_drinking_days(self) -> Card:
        title = _("Drinking days")
        frequency = self._frequency_stats

        if not frequency.drinking_days:
            return self._no_data(title)

        value = str(frequency.drinking_days)
        definition = _("Calendar days with at least one Drink recorded.")
        share = self._share_of_year(frequency)
        explanation = (share, definition) if share else (definition,)
        comparison = frequency.compare_frequency()

        if not comparison.has_past:
            return StatCard(
                title=title,
                value=value,
                note=share or definition,
                explanation=explanation,
            )

        return ComparisonStatCard(
            title,
            improving=comparison.improving,
            value=value,
            note=self._last_year(f"{comparison.previous:.0f}"),
            explanation=(*explanation, self._arrow_note()),
        )

    @staticmethod
    def _share_of_year(frequency: FrequencyStats) -> str:
        """Nothing for a Coming year: a share of no days gone is no share."""
        if not frequency.days_elapsed:
            return ""

        share = (
            _("%(share)s%% of the year so far")
            if frequency.is_current_year
            else _("%(share)s%% of the year")
        )
        return share % {"share": f"{frequency.drinking_day_share * 100:.0f}"}

    def _card_std_drinks(self) -> Card:
        title = _("Std drinks")

        if self._no_drinks_this_year:
            return self._no_data(title)

        stdav = self._drink_stats.yearly.stdav
        value = f"{stdav:.0f}"
        comparison = self._against_last_year(stdav, self._previous_stats.yearly.stdav)

        if not comparison.has_past:
            return StatCard(title=title, value=value, note=_("Std Av this year"))

        return ComparisonStatCard(
            title,
            improving=comparison.improving,
            value=value,
            note=self._last_year(f"{comparison.previous:.0f}"),
            explanation=(self._arrow_note(),),
        )

    def _card_avg_per_day(self) -> Card:
        title = _("Avg per day")

        if self._no_drinks_this_year or not self._boundary.days_elapsed:
            return self._no_data(title)

        avg = self._avg_daily(self._drink_stats)
        comparison = self._against_last_year(avg, self._avg_daily(self._previous_stats))
        figure = {
            "value": self._per_day(avg),
            "unit": self._converter.figure_unit,
            "note": self._avg_per_day_note(avg, comparison),
            "explanation": self._avg_per_day_explanation(comparison),
        }

        # the Drink Target colours the card; last year only points its arrow
        if self._limit.is_set:
            return LevelStatCard(
                title,
                state=LOW if self._is_under_limit(avg) else HIGH,
                show_icon=comparison.has_past,
                improving=comparison.improving,
                **figure,
            )

        if comparison.has_past:
            return ComparisonStatCard(title, improving=comparison.improving, **figure)

        return StatCard(title=title, **figure)

    def _avg_per_day_note(self, avg: float, comparison: YearOverYearReading) -> str:
        if comparison.has_past:
            return self._last_year(self._per_day(comparison.previous))

        if not self._limit.is_set:
            return _("No limit set")

        diff = self._per_day(abs(self._limit.amount - avg))
        if self._is_under_limit(avg):
            return f"{diff} {_('under the limit')}"

        return f"{diff} {_('over the limit')}"

    def _avg_per_day_explanation(
        self, comparison: YearOverYearReading
    ) -> tuple[str, ...]:
        explanation = (f"{self._converter.display_unit} {_('per calendar day')}",)

        if comparison.has_past:
            explanation += (self._arrow_note(),)

        return explanation

    def _is_under_limit(self, avg: float) -> bool:
        return avg <= self._limit.amount

    def _per_day(self, amount: float) -> str:
        return f"{amount:.{self._converter.display_decimals}f}"

    def _avg_daily(self, stats: DrinkStats) -> float:
        if self._converter.is_canonical:
            return stats.yearly.avg_daily_stdav

        return stats.yearly.avg_daily_volume

    def _card_pure_alcohol(self) -> Card:
        title = _("Pure alcohol")

        if self._no_drinks_this_year:
            return self._no_data(title)

        liters = self._drink_stats.yearly.pure_alcohol_liters
        value = f"{liters:.1f}"
        comparison = self._against_last_year(
            liters, self._previous_stats.yearly.pure_alcohol_liters
        )

        if not comparison.has_past:
            return StatCard(title=title, value=value, unit="L", note=_("this year"))

        return ComparisonStatCard(
            title,
            improving=comparison.improving,
            value=value,
            unit="L",
            note=self._last_year(f"{comparison.previous:.1f}"),
            explanation=(self._arrow_note(),),
        )

    def _card_limit(self) -> Card:
        title = _("Daily limit")
        label = _("Goal for the year")

        if not self._limit.is_set:
            return EmptyStatCard(
                title=title,
                note=_("No limit set"),
                edit_url=TABS["index"].form_url("drinks:target_new"),
                edit_label=label,
            )

        decimals = self._converter.display_decimals

        return StatCard(
            title=title,
            value=f"{self._limit.amount:.{decimals}f}",
            unit=self._converter.figure_unit,
            note=_("%(amount)s per year") % {"amount": self._target_a_year()},
            edit_url=reverse(
                "drinks:target_update", kwargs={"pk": self._target.target_id}
            ),
            edit_label=label,
        )

    def _target_a_year(self) -> str:
        """A daily limit as the year it adds up to, in the unit a total takes."""
        days = ydays(self._drink_stats.year)
        total = self._converter.display_to_total(self._limit.amount * days)

        return f"{floatformat(total, 1)} {self._converter.total_unit}"

    def tbl_std_av(self) -> StdAvViewModel:
        return StdAvViewModel(
            items=self._build_conversion_rows(self._drink_stats.yearly.total_quantity)
        )

    def _build_conversion_rows(self, qty: float) -> list[ConversionRowViewModel]:
        if not qty or not self._boundary.days_elapsed:
            return []

        day, week, month = self._get_period_counts()

        base = (qty, qty / day, qty / week, qty / month)

        return [self._create_conversion_row(t, base) for t in DrinkType]

    def _create_conversion_row(
        self, drink_type: DrinkType, base: tuple[float, ...]
    ) -> ConversionRowViewModel:
        converter = DrinkConverter(drink_type)
        title = drink_type.label

        if not converter.is_canonical:
            one_serving = converter.stdav_to_total(converter.servings_to_stdav(1))
            title = f"{title}, {one_serving:g}{converter.total_unit}"

        total, per_day, per_week, per_month = (
            converter.stdav_to_servings(self._converter.servings_to_stdav(value))
            for value in base
        )

        return ConversionRowViewModel(
            title=title,
            total=total,
            per_day=per_day,
            per_week=per_week,
            per_month=per_month,
            is_total=converter.is_canonical,
        )

    @cached_property
    def _boundary(self) -> YearBoundary:
        return YearBoundary(self._drink_stats.year, self._today)

    def _get_period_counts(self) -> tuple[int, int, int]:
        return (
            self._boundary.days_elapsed,
            self._boundary.weeks_elapsed,
            self._boundary.months_elapsed,
        )
