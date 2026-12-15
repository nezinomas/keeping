from ...core.services.model_services import BaseModelService, DatedModelService
from .. import models


class CountModelService(DatedModelService):
    def get_queryset(self):
        return models.Count.objects.filter(user=self.user).order_by("-date")

    def year(self, year: int):
        return self.objects.filter(date__year=year)

    def items(self):
        return self.objects

    def counter_year(self, year, slug):
        return self.counter_items(slug).filter(date__year=year)

    def counter_items(self, slug):
        return self.objects.filter(count_type__slug=slug)


class CountTypeModelService(BaseModelService):
    def get_queryset(self):
        return models.CountType.objects.filter(user=self.user)

    def items(self):
        return self.objects
