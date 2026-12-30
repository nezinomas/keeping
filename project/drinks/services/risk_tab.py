from dataclasses import dataclass
from datetime import date

from django.template.defaultfilters import floatformat
from django.utils.translation import gettext as _

from ...core.lib.stat_card import (
    Card,
    ComparisonStatCard,
    EmptyStatCard,
    LevelStatCard,
    StatCard,
)
from ...core.lib.translation import month_names
from ..lib.chart_view_model import ChartViewModel
from ..lib.drinks_risk import (
    HEAVY_DAY_STDAV,
    MONTHLY_HEAVY_HIGH_RISK,
    MONTHLY_HEAVY_LOW_RISK,
    WEEKLY_HIGH_RISK_STDAV,
    WEEKLY_LOW_RISK_STDAV,
    RiskStats,
    risk_band,
)
from ..lib.drinks_stats import YearOverYearReading
from .consumption_year import ConsumptionYear


@dataclass(frozen=True)
class WeeklyRiskChartViewModel(ChartViewModel):
    categories: list[str]
    week_ends: list[str]
    data: list[float]
    states: list[str]
    low_risk: float
    high_risk: float
    text: dict[str, str]


@dataclass(frozen=True)
class MonthlyHeavyDaysChartViewModel(ChartViewModel):
    categories: list[str]
    data: list[int]
    states: list[str]
    low_risk: float
    high_risk: float
    text: dict[str, str]


class RiskTab:
    @classmethod
    def build(cls, user, year: int, today: date) -> dict:
        records = ConsumptionYear(user, year, today)

        stats = RiskStats(
            current_daily=records.daily,
            past_daily=records.previous.daily,
            current_outside=records.outside,
            past_outside=records.previous.outside,
            year=year,
            today=today,
        )
        builder = RiskViewModelBuilder(drink_stats=stats)

        return {
            "cards": builder.get_cards(),
            "chart_weekly": builder.chart_weekly(),
            "chart_heavy": builder.chart_heavy_days(),
        }


class RiskViewModelBuilder:
    def __init__(self, drink_stats: RiskStats):
        self._stats = drink_stats

    def chart_weekly(self) -> WeeklyRiskChartViewModel:
        series = self._stats.weekly_series()
        return WeeklyRiskChartViewModel(
            categories=[week.label for week in series],
            week_ends=[week.end for week in series],
            data=[week.stdav for week in series],
            states=[week.state for week in series],
            low_risk=WEEKLY_LOW_RISK_STDAV,
            high_risk=WEEKLY_HIGH_RISK_STDAV,
            text={
                "unit": "Std Av",
                "weekly": _("Weekly units"),
                "guideline": _("Low-risk guideline"),
                "high_risk_guideline": _("High-risk threshold"),
            },
        )

    def chart_heavy_days(self) -> MonthlyHeavyDaysChartViewModel:
        counts = self._stats.monthly_heavy_days()
        return MonthlyHeavyDaysChartViewModel(
            categories=list(month_names().values()),
            data=counts,
            states=[
                risk_band(
                    count,
                    low_risk=MONTHLY_HEAVY_LOW_RISK,
                    high_risk=MONTHLY_HEAVY_HIGH_RISK,
                )
                for count in counts
            ],
            low_risk=MONTHLY_HEAVY_LOW_RISK,
            high_risk=MONTHLY_HEAVY_HIGH_RISK,
            text={
                "heavy": _("Heavy days"),
                "definition": f"{_('Heavy day')}: > {HEAVY_DAY_STDAV:g} Std Av",
                "guideline": _("Low-risk guideline"),
                "high_risk_guideline": _("High-risk threshold"),
            },
        )

    def get_cards(self) -> list[Card]:
        return [
            self._build_current_week_card(),
            self._build_worst_week_card(),
            self._build_weeks_over_guideline_card(),
            self._build_heavy_days_card(),
        ]

    def _build_current_week_card(self) -> Card:
        week = self._stats.current_week()
        title = _("This week")

        if not week.has_data:
            return EmptyStatCard(title, _("No data"))

        return LevelStatCard(
            title,
            state=week.state,
            value=floatformat(week.stdav, 1),
            note=(
                f"{_('Low-risk guideline')}: "
                f"{floatformat(WEEKLY_LOW_RISK_STDAV, 1)} Std Av"
            ),
        )

    def _build_worst_week_card(self) -> Card:
        week = self._stats.worst_week()
        title = _("Worst week")

        if not week.has_data:
            return EmptyStatCard(title, _("No data"))

        return LevelStatCard(
            title,
            state=week.state,
            value=floatformat(week.stdav, 1),
            note=f"{week.label} – {week.end}",
        )

    def _build_weeks_over_guideline_card(self) -> Card:
        definition = _(
            "Weeks whose total exceeds the low-risk guideline of %(threshold)s Std Av."
        ) % {"threshold": floatformat(WEEKLY_LOW_RISK_STDAV, 1)}
        return self._build_comparison_card(
            _("Weeks over guideline"), self._stats.weeks_over_guideline(), definition
        )

    def _build_heavy_days_card(self) -> Card:
        definition = _("Days with more than %(threshold)s Std Av in a single day.") % {
            "threshold": f"{HEAVY_DAY_STDAV:.0f}"
        }
        return self._build_comparison_card(
            _("Heavy days"), self._stats.heavy_days(), definition
        )

    def _build_comparison_card(
        self,
        title: str,
        stats: YearOverYearReading,
        definition: str,
    ) -> Card:
        # a Coming year has had no day to count
        if not self._stats.days_elapsed:
            return EmptyStatCard(title, _("No data"))

        if not stats.has_past:
            return StatCard(
                title=title,
                value=str(stats.current),
                note=_("No prior year"),
                explanation=(definition,),
            )

        comparison = _(
            "The two numbers are this year and last year, up to the same date."
        )

        return ComparisonStatCard(
            title,
            improving=stats.improving,
            value=str(stats.current),
            note=f"{stats.current} / {stats.previous}",
            explanation=(definition, comparison),
        )
