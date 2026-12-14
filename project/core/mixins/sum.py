from django.db.models import F, Sum
from django.db.models.functions import ExtractYear, TruncDay, TruncMonth, TruncYear


class SumMixin:
    def year_filter(self, qs, year):
        return qs.filter(date__year=year) if year else qs

    def month_filter(self, qs, month):
        return qs.filter(date__month=month) if month else qs

    def year_sum(self, qs, year=0, sum_annotation="sum", sum_column="price"):
        qs = self.year_filter(qs, year)
        return (
            self._sum_by(qs, TruncYear, sum_annotation, sum_column)
            .annotate(year=ExtractYear("period"))
            .values("year", sum_annotation)
        )

    def month_sum(self, qs, year, month=0, sum_annotation="sum", sum_column="price"):
        return self._dated_sum(qs, year, month, TruncMonth, sum_annotation, sum_column)

    def day_sum(self, qs, year, month=0, sum_annotation="sum", sum_column="price"):
        return self._dated_sum(qs, year, month, TruncDay, sum_annotation, sum_column)

    def _dated_sum(self, qs, year, month, trunc, sum_annotation, sum_column):
        qs = self.month_filter(self.year_filter(qs, year), month)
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
