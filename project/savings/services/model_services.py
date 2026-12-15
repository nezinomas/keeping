from datetime import date

from django.db.models import (
    Case,
    F,
    IntegerField,
    Model,
    Q,
    QuerySet,
    Sum,
    Value,
    When,
)
from django.db.models.expressions import Combinable
from django.db.models.functions import Coalesce, ExtractYear, TruncMonth

from ...core.lib.date import last_months_window
from ...core.lib.table_columns import SAVINGS
from ...core.mixins.sum import SumMixin
from ...core.services.model_services import (
    DatedModelService,
    JournalTypeModelService,
    max_year,
    sums_by_type,
    yearly_sums,
)
from .. import models

CHARGED = Q(saving_type__fee_source=models.SavingType.FeeSource.ACCOUNT)
ACCOUNT_FEE = "savings_account_fee"
YearRows = tuple[tuple[QuerySet, Combinable], ...]


class SavingTypeModelService(JournalTypeModelService):
    # Fondai's two tables; NULL sorts first on SQLite and MariaDB, so never-closed lead
    ORDER = ("closed", "type", "title")
    model = models.SavingType

    def all(self):
        return self.objects.all()

    def none(self):
        return self.objects.none()

    def items(self):
        return self.items_in(self.user.selected_year())

    def items_in(self, year: int):
        return self.objects.filter(Q(closed__isnull=True) | Q(closed__gte=year))

    def closed_before(self, year: int):
        return self.objects.filter(closed__lt=year).order_by(*self.ORDER)

    def latest_row_year(self, fund: models.SavingType) -> int:
        if not fund.pk:
            return 0

        return max_year(*_rows_but_moves(fund), *_moves(fund))

    def latest_year_but_moves_without(
        self, fund: models.SavingType, move: Model
    ) -> int:
        return max_year(*_without(_rows_but_moves(fund), move))

    def last_move_year_without(self, fund: models.SavingType, move: Model) -> int:
        return max_year(*_without(_moves(fund), move))


def _rows_but_moves(fund: models.SavingType) -> YearRows:
    year = ExtractYear("date")
    return (
        (fund.saving_set.all(), year),
        (fund.savings_change_to.all(), year),
        (fund.savings_worth.all(), year),
        (fund.savingplan_set.all(), F("year")),
    )


def _moves(fund: models.SavingType) -> YearRows:
    year = ExtractYear("date")
    return (
        (fund.savings_close_from.all(), year),
        (fund.savings_change_from.all(), year),
    )


def _without(rows: YearRows, move: Model) -> YearRows:
    # a sell and a switch may share a pk: `move` leaves only its own model's rows
    return tuple(
        (qs.exclude(pk=move.pk) if qs.model is type(move) else qs, year)
        for qs, year in rows
    )


class SavingModelService(SumMixin, DatedModelService):
    def get_queryset(self):
        return models.Saving.objects.select_related("account", "saving_type").filter(
            saving_type__journal=self.user.journal
        )

    def year(self, year: int):
        return self.objects.filter(date__year=year)

    def items(self):
        return self.objects

    def sum_by_year(self):
        return self.year_sum(self.objects)

    def sum_by_month(self, year: int):
        return self.month_sum(self.objects, year).annotate(title=Value(SAVINGS))

    def cash_flow_by_month(self, year: int):
        """The savings series and the account fees on top of it, in one query."""
        return (
            self.sum_by_month(year)
            .order_by()
            .union(self.account_fees_by_month(year).order_by(), all=True)
            .order_by("date")
        )

    def account_fees_by_month(self, year: int):
        """Fees the accounts paid on top of the invested price, for the cash flow."""
        return self.month_sum(self._account_charged(), year, sum_column="fee").annotate(
            title=Value(ACCOUNT_FEE)
        )

    def account_fees_by_day(self, year: int, month: int):
        return self.day_sum_of_month(
            self._account_charged(), year, month, sum_column="fee"
        ).annotate(title=Value(ACCOUNT_FEE))

    def spent_last_months(self, today: date, months: int = 6):
        """The savings of the `months` whole months before `today`'s, with the
        account-charged fees, which leave on top of them."""
        return self._in_last_months(today, months).aggregate(
            sum=Coalesce(Sum(self._cash_out()), 0)
        )

    def _account_charged(self):
        return self.objects.filter(CHARGED, fee__gt=0)

    def _in_last_months(self, today: date, months: int):
        return self.objects.filter(date__range=last_months_window(today, months))

    def sum_by_month_and_type(self, year: int):
        return sums_by_type(self.year(year), TruncMonth, "saving_type")

    def sum_by_day_and_type(self, year: int, month: int):
        return self.day_sum_of_month(self.objects, year=year, month=month).values(
            "date", "sum", title=F("saving_type__title")
        )

    def sum_by_day_of_month(self, year: int, month: int):
        return self.day_sum_of_month(self.objects, year=year, month=month).annotate(
            title=Value(SAVINGS)
        )

    def incomes(self):
        return yearly_sums(
            self.objects, "saving_type", incomes=Sum("price"), fee=Sum("fee")
        )

    def expenses(self):
        return yearly_sums(self.objects, "account", expenses=Sum(self._cash_out()))

    @staticmethod
    def _cash_out():
        """What a purchase takes from its account."""
        return Case(
            When(CHARGED, then=F("price") + F("fee")),
            default=F("price"),
            output_field=IntegerField(),
        )


class SavingBalanceModelService(DatedModelService):
    def get_queryset(self):
        return models.SavingBalance.objects.select_related("saving_type").filter(
            saving_type__journal=self.user.journal
        )

    def items(self):
        return self.objects

    def year(self, year: int):
        return self._year_ordered(self.objects.filter(year=year))

    def year_of_types(self, year: int, types):
        return self._year_ordered(
            self.objects.filter(year=year, saving_type__type__in=types)
        )

    @staticmethod
    def _year_ordered(qs):
        return qs.order_by("saving_type__type", "saving_type__title")

    def sum_by_type(self):
        """Per year and type, summed over the rows that show a profit."""
        return (
            self.objects.filter(models.SavingBalance.shows_profit_q())
            .values("year", type=F("saving_type__type"))
            .annotate(
                incomes=Sum("incomes"),
                profit=Sum("profit_sum"),
                total=Sum("market_value"),
                fee=Sum("fee"),
            )
            .order_by("year")
            .values("year", "incomes", "profit", "total", "fee", "type")
        )

    def sum_by_year(self):
        return (
            self.objects.values("year")
            .annotate(incomes=Sum("incomes"), profit=Sum("profit_sum"))
            .order_by("year")
            .values("year", "incomes", "profit")
        )
