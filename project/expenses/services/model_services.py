from collections.abc import Sequence
from datetime import date

from django.db.models import (
    BooleanField,
    Case,
    CharField,
    F,
    Func,
    Q,
    Sum,
    Value,
    When,
)
from django.db.models.functions import (
    Concat,
    ExtractYear,
    TruncDay,
    TruncMonth,
)

from ...core.lib.date import last_months_window
from ...core.lib.utils import add_fast_urls
from ...core.mixins.sum import SumMixin
from ...core.services.model_services import BaseModelService, DatedModelService
from ...core.services.span_sums import SpanReadsMixin
from .. import models


def with_row_urls(rows: list[dict]) -> list[dict]:
    """Expense rows with their update and delete links."""
    return add_fast_urls(rows, update="expenses:update", delete="expenses:delete")


class ExpenseTypeModelService(BaseModelService):
    def get_queryset(self):
        return (
            models.ExpenseType.objects.select_related("journal")
            .prefetch_related("expensename_set")
            .filter(journal=self.user.journal)
        )

    def items(self):
        return self.objects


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
        return self.objects.all()

    def sum_by_month(self, year: int):
        return self.month_sum(self.objects, year).annotate(title=Value("expenses"))

    def sum_by_month_and_type(self, year: int):
        """
        Sums expense_types by month

        return:
        list of dictionaries: {'date': datetime.date, 'sum': float, 'title': str}
        """
        return (
            self.objects.filter(date__year=year)
            .annotate(month=TruncMonth("date"))
            .values("month", "expense_type")
            .annotate(
                sum=Sum("price"),
                title=F("expense_type__title"),
                date=F("month"),
            )
            .order_by("month")
            .values("date", "sum", "title")
        )

    def sum_by_month_and_name(self, year: int):
        return (
            self.objects.filter(date__year=year)
            .annotate(month=TruncMonth("date"))
            .values("month", "expense_type", "expense_name")
            .annotate(
                sum=Sum("price"),
                title=F("expense_name__title"),
                type_title=F("expense_type__title"),
                type_slug=F("expense_type__slug"),
                date=F("month"),
            )
            .order_by("expense_name__title", "month")
            .values("date", "sum", "title", "type_title", "type_slug")
        )

    def sum_by_day_and_type(self, year: int, month: int):
        return (
            self.objects.filter(date__year=year, date__month=month)
            .annotate(day=TruncDay("date"))
            .values("day", "expense_type")
            .annotate(
                sum=Sum("price"),
                exception_sum=Sum(Case(When(exception=1, then="price"), default=0)),
                title=F("expense_type__title"),
                date=F("day"),
            )
            .order_by("day")
            .values("date", "sum", "exception_sum", "title")
        )

    def sum_by_year(self):
        return self.year_sum(self.objects)

    def sum_by_year_type(self, expense_type: Sequence[str] = ()):
        objects = (
            self.objects.filter(expense_type__in=expense_type)
            if expense_type
            else self.objects
        )

        return (
            objects.annotate(year=ExtractYear("date"))
            .values("year", "expense_type")
            .annotate(sum=Sum("price"), title=F("expense_type__title"))
            .order_by("year")
            .values("year", "sum", "title")
        )

    def sum_by_year_name(self, expense_name: Sequence[str] = ()):
        objects = (
            self.objects.filter(expense_name__in=expense_name)
            if expense_name
            else self.objects
        )

        return (
            objects.annotate(year=ExtractYear("date"))
            .values("year", "expense_name")
            .annotate(
                sum=Sum("price"),
                title=Concat(
                    "expense_name__parent__title", Value(" / "), "expense_name__title"
                ),
            )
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
        return (
            self.objects.annotate(year=ExtractYear(F("date")))
            .values("year", "account__title")
            .annotate(expenses=Sum("price"))
            .values("year", "expenses", category_id=F("account__pk"))
            .order_by("year", "category_id")
        )
