from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from django.db.models import Count, F, QuerySet, Sum
from django.db.models.expressions import CombinedExpression
from django.db.models.functions import ExtractMonth, ExtractYear, TruncDay

from ...core.lib.day_stats import NoPastRecord, PastRecord
from ...core.mixins.sum import SumMixin
from ...core.services.model_services import DatedModelService, YearRowModelService
from .. import models
from ..lib.daily_limit import DailyLimit, NoDailyLimit
from ..lib.drink_quantity import DrinkQuantity
from ..lib.drinks_options import DrinkConverter


@dataclass(frozen=True)
class DrinkTargetDTO:
    """A year's Drink Target, in the drink type the user is currently viewing in.

    A target is stored in Std Av, so it can be re-expressed in any drink type.
    That makes this a different reading from `DrinkTarget.amount`, which is the
    volume the user actually typed, in the drink type they chose at the time.
    """

    target_id: int
    amount: DrinkQuantity
    has_data = True

    @property
    def qty(self) -> float:
        """The daily volume, in the viewing drink type."""
        return self.amount.value

    @property
    def limit(self) -> DailyLimit | NoDailyLimit:
        """The target as a chart draws it: a stored 0 or less draws none."""
        if self.qty <= 0:
            return NoDailyLimit()

        return DailyLimit(self.qty)


@dataclass(frozen=True)
class NoDrinkTarget:
    """No Drink Target set for the year."""

    has_data = False
    qty = 0.0
    limit = NoDailyLimit()


class DrinkModelService(SumMixin, DatedModelService):
    def get_queryset(self):
        return models.Drink.objects.filter(user=self.user).order_by("-date")

    @property
    def servings_per_stdav(self) -> float:
        return DrinkConverter(self.user.drink_type).servings_per_stdav

    @property
    def _qty(self) -> CombinedExpression:
        """A row's Std Av in servings of the viewing drink type."""
        return F("stdav") * self.servings_per_stdav

    def _reached(self, today: date) -> QuerySet:
        """The Drinks a figure may count: one dated ahead waits for its day."""
        return self.objects.filter(date__lte=today)

    def years(self, today: date) -> list[int]:
        """Every calendar year with a Drink dated `today` or before, oldest first."""
        return sorted(
            self._reached(today)
            .values_list("date__year", flat=True)
            .order_by()
            .distinct()
        )

    def latest_record(self, through: date) -> PastRecord | NoPastRecord:
        """The last Drink on or before `through`, or NoPastRecord."""
        return self._past_record(self._reached(through))

    def latest_record_before(self, year: int) -> PastRecord | NoPastRecord:
        """The last Drink in any year before `year`, or NoPastRecord."""
        return self._past_record(self.objects.filter(date__year__lt=year))

    @staticmethod
    def _past_record(newest_first: QuerySet) -> PastRecord | NoPastRecord:
        latest = newest_first.values_list("date", flat=True).first()
        if latest is None:
            return NoPastRecord()

        return PastRecord(latest)

    def sum_by_year(self, today: date) -> QuerySet:
        """
        Returns rows of: {'year': int, 'stdav': float}
        """
        return self.year_sum(
            self._reached(today), sum_annotation="stdav", sum_column="stdav"
        )

    def sum_by_month(self, year: int, today: date) -> QuerySet:
        """
        Returns rows of: {'date': datetime.date, 'stdav': float, 'qty': float}
        """
        return self.month_sum(
            self._reached(today),
            year=year,
            sum_annotation="stdav",
            sum_column="stdav",
        ).annotate(qty=self._qty)

    def sum_by_year_month(self, year_from: int, year_to: int, today: date) -> QuerySet:
        """`sum_by_year_month_of_every_year` over the years `year_from` to `year_to`."""
        return self._year_month_sum(
            self._reached(today)
            .filter(date__year__gte=year_from)
            .filter(date__year__lte=year_to)
        )

    def sum_by_year_month_of_every_year(self, today: date) -> QuerySet:
        """Every month the user has Drinks in, across years, in one query.

        Returns rows of:
        {'year': int, 'month': int, 'stdav': float, 'drinking_days': int}

        The day count is why this is not `sum_by_month` over a loop of years: a
        pooled monthly rate divides by the days a month reached, so it needs the
        days a Drink was recorded on, and no sum of amounts can give them.

        Canonical Std Av, with no `qty` annotation: what this feeds is a ratio
        and a Std Av harm metric, neither of which follows the drink type.
        """
        return self._year_month_sum(self._reached(today))

    @staticmethod
    def _year_month_sum(qs: QuerySet) -> QuerySet:
        return (
            qs.values(year=ExtractYear("date"), month=ExtractMonth("date"))
            .annotate(stdav=Sum("stdav"), drinking_days=Count("date", distinct=True))
            .order_by("year", "month")
        )

    def sum_by_day(self, year: int, today: date) -> QuerySet:
        """
        Returns rows of: {'date': datetime.date, 'stdav': float, 'qty': float}
        """
        return self.day_sum(
            self._reached(today),
            year=year,
            sum_annotation="stdav",
            sum_column="stdav",
        ).annotate(qty=self._qty)

    def sum_by_days(self, days: Sequence[date], today: date) -> QuerySet:
        """`sum_by_day` over the given days, in whichever years they fall."""
        return self._dated_sum(
            self._reached(today).filter(date__in=days),
            TruncDay,
            sum_annotation="stdav",
            sum_column="stdav",
        ).annotate(qty=self._qty)


class DrinkTargetModelService(YearRowModelService):
    def get_queryset(self):
        return models.DrinkTarget.objects.filter(user=self.user)

    def get_target(self, year: int) -> DrinkTargetDTO | NoDrinkTarget:
        if not (row := self.year(year).first()):
            return NoDrinkTarget()

        return DrinkTargetDTO(
            target_id=row.id,
            amount=DrinkQuantity.from_stdav(
                row.quantity, self.user.drink_type, is_volume=True
            ),
        )
