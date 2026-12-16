from collections.abc import Sequence
from datetime import date

from django.db.models import (
    BooleanField,
    Case,
    CharField,
    F,
    Func,
    Q,
    QuerySet,
    Sum,
    Value,
    When,
)
from django.db.models.functions import (
    Concat,
    TruncDay,
    TruncMonth,
)

from ...core.lib.date import last_months_window
from ...core.lib.table_columns import EXPENSES
from ...core.lib.utils import add_fast_urls
from ...core.mixins.sum import SumMixin
from ...core.services.model_services import (
    DatedModelService,
    JournalTypeModelService,
    period_sums,
    sums_by_type,
    yearly_sums,
)
from ...core.services.span_sums import SpanReadsMixin
from .. import models


def with_row_urls(rows: list[dict]) -> list[dict]:
    """Expense rows with their update and delete links."""
    return add_fast_urls(rows, update="expenses:update", delete="expenses:delete")


class ExpenseTypeModelService(JournalTypeModelService):
    model = models.ExpenseType


class ExpenseNameModelService(DatedModelService):
    def get_queryset(self):
        return models.ExpenseName.objects.select_related("parent").filter(
            parent__journal=self.user.journal
        )

    def year(self, year: int):
        return self.objects.filter(Q(valid_for__isnull=True) | Q(valid_for=year))

    def items(self):
        return self.objects

    def none(self):
        return self.objects.none()


class ExpenseKeywordModelService(DatedModelService):
    def get_queryset(self):
        return models.ExpenseKeyword.objects.select_related(
            "expense_name", "expense_name__parent"
        ).filter(journal=self.user.journal)

    def year(self, year: int):
        return self.objects.filter(
            expense_name__in=ExpenseNameModelService(self.user).year(year)
        )

    def items(self):
        return self.objects


class ExpenseModelService(SpanReadsMixin, SumMixin, DatedModelService):
    def get_queryset(self):
        return models.Expense.objects.select_related(
            "expense_type", "expense_name", "account"
        ).filter(expense_type__journal=self.user.journal)

    def year(self, year: int):
        return self.objects.filter(date__year=year)

    def items(self):
        return self.objects

    def sum_by_month(self, year: int):
        return self.month_sum(self.objects, year).annotate(title=Value(EXPENSES))

    def sum_by_month_and_type(self, year: int):
        return sums_by_type(self.year(year), TruncMonth, "expense_type")

    def sum_by_month_and_name(self, year: int):
        return (
            period_sums(
                self.year(year),
                TruncMonth,
                "expense_type",
                "expense_name",
                sum=Sum("price"),
            )
            .annotate(
                title=F("expense_name__title"),
                type_title=F("expense_type__title"),
                type_slug=F("expense_type__slug"),
                date=F("period"),
            )
            .order_by("expense_name__title", "date")
            .values("date", "sum", "title", "type_title", "type_slug")
        )

    def sum_by_day_of_month_and_type(self, year: int, month: int):
        return (
            period_sums(
                self.objects.filter(date__year=year, date__month=month),
                TruncDay,
                "expense_type",
                sum=Sum("price"),
                exception_sum=Sum(Case(When(exception=1, then="price"), default=0)),
            )
            .annotate(title=F("expense_type__title"), date=F("period"))
            .values("date", "sum", "exception_sum", "title")
        )

    def sum_by_year(self):
        return self.year_sum(self.objects)

    def sum_by_year_of_types(self, types: Sequence[int]):
        """Per year, the sums of each of the Expense types `types` (their ids)."""
        return self._year_sums(
            self.objects.filter(expense_type__in=types),
            "expense_type",
            F("expense_type__title"),
        )

    def sum_by_year_of_names(self, names: Sequence[int]):
        """Per year, the sums of each of the Expense names `names` (their ids)."""
        return self._year_sums(
            self.objects.filter(expense_name__in=names),
            "expense_name",
            Concat("expense_name__parent__title", Value(" / "), "expense_name__title"),
        )

    def _year_sums(self, expenses, owner: str, title) -> QuerySet:
        return (
            self.year_sum(expenses, owner)
            .annotate(title=title)
            .values("year", "sum", "title")
        )

    def last_months(self, today: date, months: int = 6):
        """Per expense type, the `months` whole months before `today`'s."""
        return (
            self.objects.filter(date__range=last_months_window(today, months))
            .values("expense_type")
            .annotate(sum=Sum("price"))
            .values("sum", title=F("expense_type__title"))
        )

    def expenses_list(self, qs):
        """The expense list's rows from any filtered queryset: year, month or search."""

        # MariaDB's FORMAT takes a full locale, not the journal's two-letter code
        locale_map = {
            "lt": "lt_LT",
            "en": "en_US",
        }
        db_locale = locale_map.get(self.user.journal.lang, "lt_LT")

        return (
            qs.annotate(
                price_str=Func(
                    F("price") / Value(100.0),
                    Value(2),
                    Value(db_locale),
                    function="FORMAT",
                    output_field=CharField(),
                ),
                is_pdf=Case(
                    When(attachment__endswith=".pdf", then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField(),
                ),
            )
            .order_by("-date", "expense_type__title", F("expense_name__title").asc())
            .values(
                "id",
                "date",
                "account__title",
                "expense_type__pk",
                "expense_type__title",
                "expense_name__title",
                "quantity",
                "price",
                "remark",
                "attachment",
                "exception",
                "price_str",
                "is_pdf",
            )
        )

    def expenses(self):
        return yearly_sums(self.objects, "account", expenses=Sum("price"))
