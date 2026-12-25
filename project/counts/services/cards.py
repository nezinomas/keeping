from abc import ABC, abstractmethod
from dataclasses import dataclass
from statistics import median

from django.template.defaultfilters import floatformat
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from ...core.lib.stat_card import Card, EmptyStatCard, StatCard, no_records_card
from .counter_life import CounterLife


def _total(quantity: float) -> str:
    """One decimal when there is a fraction, none for a whole total. Rounded to a
    millionth first: 0.7 + 0.2 + 0.1 is 0.9999999999999999 in floats, and whole."""
    return floatformat(round(quantity, 6), "-1g")


def card_total_ever(life: CounterLife) -> Card:
    """On two Tabs on purpose: Overview reads the year against it, History is
    about it."""
    title = _("Total ever")

    if not life.records:
        return no_records_card(title)

    return StatCard(
        title=title,
        value=_total(life.total_ever),
        note=_("since %(year)s") % {"year": life.first_year},
    )


@dataclass(frozen=True)
class CounterCards(ABC):
    life: CounterLife

    @classmethod
    def build(cls, life: CounterLife) -> list[Card]:
        return cls(life)._cards()

    @abstractmethod
    def _cards(self) -> list[Card]:
        """The Tab's Cards, in the order it draws them."""

    def _no_gap_card(self, title: str) -> Card:
        if not self.life.records:
            return no_records_card(title)

        return EmptyStatCard(title, _("No gaps yet"))


class OverviewCards(CounterCards):
    def _cards(self) -> list[Card]:
        return [self._card_year(), card_total_ever(self.life), self._card_gap()]

    def _card_year(self) -> Card:
        title = pgettext("counts card", "This year")

        if self.life.boundary.year not in self.life.totals_by_year:
            note = _("No records in %(year)s.") % {"year": self.life.boundary.year}
            return EmptyStatCard(title, note)

        return StatCard(title=title, value=_total(self.life.year_total))

    def _card_gap(self) -> Card:
        title = _("Gap")
        rhythm = self.life.rhythm
        typical = rhythm.typical_gap
        note = ""

        if typical.has_data:
            note = _("typically %(days)s d.") % {
                "days": floatformat(typical.days, "0g")
            }

        if rhythm.has_current_gap:
            return StatCard(
                title=title,
                value=floatformat(rhythm.current_gap, "0g"),
                note=note,
                explanation=(_("Days since the last record"),),
            )

        if note:
            return EmptyStatCard(title, note)

        return self._no_gap_card(title)


class HistoryCards(CounterCards):
    def _cards(self) -> list[Card]:
        return [
            card_total_ever(self.life),
            self._card_years(),
            self._card_median_year(),
        ]

    def _card_years(self) -> Card:
        title = pgettext("counts card", "Years")

        if not self.life.records:
            return no_records_card(title)

        return StatCard(
            title=title,
            value=floatformat(len(self.life.totals_by_year), "0g"),
            note=self.life.span,
            explanation=(_("Years with at least one record"),),
        )

    def _card_median_year(self) -> Card:
        title = _("Median year")

        if not self.life.records:
            return no_records_card(title)

        running_year = self.life.boundary.today.year
        totals = [
            total
            for year, total in self.life.totals_by_year.items()
            if year < running_year
        ]

        if not totals:
            return EmptyStatCard(title, _("No finished year yet"))

        note = _("from %(low)s to %(high)s") % {
            "low": _total(min(totals)),
            "high": _total(max(totals)),
        }

        return StatCard(
            title=title,
            value=_total(median(totals)),
            note=note,
            explanation=(_("The median of the finished years' totals"),),
        )


class PeriodicityCards(CounterCards):
    def _cards(self) -> list[Card]:
        return [self._card_rate(), self._card_typical_gap(), self._card_longest_gap()]

    def _card_rate(self) -> Card:
        title = _("Per year")
        rhythm = self.life.rhythm

        if not self.life.records:
            return no_records_card(title)

        note = _("this year: %(value)s") % {
            "value": floatformat(rhythm.year_records, "0g")
        }

        if not rhythm.has_rate:
            return EmptyStatCard(title, note)

        return StatCard(
            title=title,
            value=floatformat(rhythm.rate, "1g"),
            note=note,
            explanation=(_("Records a year, at this year's pace"),),
        )

    def _card_typical_gap(self) -> Card:
        title = _("Typical gap")
        rhythm = self.life.rhythm
        typical = rhythm.typical_gap

        if not typical.has_data:
            return self._no_gap_card(title)

        note = ""
        if rhythm.year_median_gap.has_data:
            note = _("this year: %(days)s d.") % {
                "days": floatformat(rhythm.year_median_gap.days, "0g")
            }

        return StatCard(
            title=title,
            value=floatformat(typical.days, "0g"),
            note=note,
            explanation=(_("The median of every gap"),),
        )

    def _card_longest_gap(self) -> Card:
        title = _("Longest gap")
        longest = self.life.rhythm.longest_gap

        if not longest.has_data:
            return self._no_gap_card(title)

        return StatCard(
            title=title,
            value=floatformat(longest.days, "0g"),
            note=longest.label,
        )
