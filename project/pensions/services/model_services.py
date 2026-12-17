from django.db.models import Sum

from ...core.services.model_services import (
    BaseModelService,
    DatedModelService,
    YearRowModelService,
    profit_sums,
    yearly_sums,
)
from .. import models


class PensionTypeModelService(BaseModelService):
    # not a JournalTypeModelService: the funds list reads no journal, so none joins
    def get_queryset(self):
        return models.PensionType.objects.filter(journal=self.user.journal)


class PensionModelService(DatedModelService):
    def get_queryset(self):
        return models.Pension.objects.select_related("pension_type").filter(
            pension_type__journal=self.user.journal
        )

    def incomes(self):
        return yearly_sums(
            self.objects, "pension_type", incomes=Sum("price"), fee=Sum("fee")
        )


class PensionBalanceModelService(YearRowModelService):
    def get_queryset(self):
        return models.PensionBalance.objects.select_related("pension_type").filter(
            pension_type__journal=self.user.journal
        )

    def sum_by_year(self):
        """Per year, summed over the rows that show a profit."""
        return profit_sums(self.objects)
