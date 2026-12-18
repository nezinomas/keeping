from django.db.models import F, Sum
from django.db.models.functions import ExtractYear, TruncDay, TruncMonth, TruncYear

from ..services.model_services import of_month, of_year, period_sums


class SumMixin:
    def year_sum(self, qs, *by, sum_annotation="sum", sum_column="price"):
        return (
            period_sums(qs, TruncYear, *by, **{sum_annotation: Sum(sum_column)})
            .annotate(year=ExtractYear("period"))
            .values("year", *by, sum_annotation)
        )

    def month_sum(self, qs, year, sum_annotation="sum", sum_column="price"):
        return self._dated_sum(
            of_year(qs, year), TruncMonth, sum_annotation, sum_column
        )

    def day_sum(self, qs, year, sum_annotation="sum", sum_column="price"):
        return self._dated_sum(of_year(qs, year), TruncDay, sum_annotation, sum_column)

    def day_sum_of_month(
        self, qs, year, month, sum_annotation="sum", sum_column="price"
    ):
        qs = of_month(qs, year, month)
        return self._dated_sum(qs, TruncDay, sum_annotation, sum_column)

    def _dated_sum(self, qs, trunc, sum_annotation, sum_column):
        return (
            period_sums(qs, trunc, **{sum_annotation: Sum(sum_column)})
            .annotate(date=F("period"))
            .values("date", sum_annotation)
        )
