from django.db.models import F, Sum
from django.db.models.functions import ExtractYear, TruncDay, TruncMonth, TruncYear


class SumMixin:
    def year_sum(self, qs, sum_annotation="sum", sum_column="price"):
        return (
            self._sum_by(qs, TruncYear, sum_annotation, sum_column)
            .annotate(year=ExtractYear("period"))
            .values("year", sum_annotation)
        )

    def month_sum(self, qs, year, sum_annotation="sum", sum_column="price"):
        qs = qs.filter(date__year=year)
        return self._dated_sum(qs, TruncMonth, sum_annotation, sum_column)

    def day_sum(self, qs, year, sum_annotation="sum", sum_column="price"):
        qs = qs.filter(date__year=year)
        return self._dated_sum(qs, TruncDay, sum_annotation, sum_column)

    def day_sum_of_month(
        self, qs, year, month, sum_annotation="sum", sum_column="price"
    ):
        qs = qs.filter(date__year=year).filter(date__month=month)
        return self._dated_sum(qs, TruncDay, sum_annotation, sum_column)

    def _dated_sum(self, qs, trunc, sum_annotation, sum_column):
        return (
            self._sum_by(qs, trunc, sum_annotation, sum_column)
            .annotate(date=F("period"))
            .values("date", sum_annotation)
        )

    def _sum_by(self, qs, trunc, sum_annotation, sum_column):
        # `date` names a model field, so the truncation groups under another name
        return (
            qs.annotate(period=trunc("date"))
            .values("period")
            .annotate(**{sum_annotation: Sum(sum_column)})
            .order_by("period")
        )
