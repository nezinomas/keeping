from django.db.models import Sum, Value
from django.db.models.functions import TruncMonth, TruncYear

from ...core.lib.table_columns import INCOMES
from ...core.mixins.sum import SumMixin
from ...core.services.model_services import (
    DatedModelService,
    JournalTypeModelService,
    sums_by_type,
    yearly_sums,
)
from ...core.services.span_sums import SpanReadsMixin
from .. import models


class IncomeTypeModelService(JournalTypeModelService):
    model = models.IncomeType


class IncomeModelService(SpanReadsMixin, SumMixin, DatedModelService):
    def get_queryset(self):
        return models.Income.objects.select_related("account", "income_type").filter(
            income_type__journal=self.user.journal
        )

    def year(self, year: int):
        return self.objects.filter(date__year=year)

    def items(self):
        return self.objects

    def sum_by_year(self):
        return self.year_sum(self.objects)

    def sum_by_month(self, year: int):
        return self.month_sum(self.objects, year).annotate(title=Value(INCOMES))

    def total_of_month(self, year: int, month: int) -> int:
        return self.objects.filter(date__year=year, date__month=month).aggregate(
            Sum("price", default=0)
        )["price__sum"]

    def sum_by_month_and_type(self, year: int):
        return sums_by_type(self.year(year), TruncMonth, "income_type")

    def sum_by_year_and_type(self):
        return sums_by_type(self.objects, TruncYear, "income_type")

    def incomes(self):
        return yearly_sums(self.objects, "account", incomes=Sum("price"))
