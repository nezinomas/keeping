from django.db.models import QuerySet

from ...core.mixins.sum import SumMixin
from ...core.services.model_services import BaseModelService, DatedModelService
from .. import models


class CountModelService(SumMixin, DatedModelService):
    def get_queryset(self):
        return models.Count.objects.filter(user=self.user).order_by("-date")

    def year(self, year, slug=""):
        return self.items(slug).filter(date__year=year)

    def items(self, slug=""):
        if not slug:
            return self.objects

        return self.objects.filter(count_type__slug=slug)

    def sum_by_day(self, year, slug="", month=0) -> QuerySet:
        return self.day_sum(
            self.items(slug),
            year=year,
            month=month,
            sum_annotation="qty",
            sum_column="quantity",
        ).order_by("date")


class CountTypeModelService(BaseModelService):
    def get_queryset(self):
        return models.CountType.objects.filter(user=self.user)

    def items(self):
        return self.objects
