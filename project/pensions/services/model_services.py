from django.db.models import Sum

from ...core.services.model_services import (
    BaseModelService,
    DatedModelService,
    yearly_sums,
)
from .. import models


class PensionTypeModelService(BaseModelService):
    def get_queryset(self):
        return models.PensionType.objects.filter(journal=self.user.journal)

    def items(self):
        return self.objects

    def all(self):
        return self.objects.all()


class PensionModelService(DatedModelService):
    def get_queryset(self):
        return models.Pension.objects.select_related("pension_type").filter(
            pension_type__journal=self.user.journal
        )

    def year(self, year: int):
        return self.objects.filter(date__year=year)

    def items(self):
        return self.objects

    def incomes(self):
        return yearly_sums(
            self.objects, "pension_type", incomes=Sum("price"), fee=Sum("fee")
        )


class PensionBalanceModelService(DatedModelService):
    def get_queryset(self):
        return models.PensionBalance.objects.select_related("pension_type").filter(
            pension_type__journal=self.user.journal
        )

    def year(self, year: int):
        return self.objects.filter(year=year)

    def items(self):
        return self.objects

    def sum_by_year(self):
        """Per year, summed over the rows that show a profit."""
        return (
            self.objects.filter(models.PensionBalance.shows_profit_q())
            .values("year")
            .annotate(
                incomes=Sum("incomes"),
                profit=Sum("profit_sum"),
                total=Sum("market_value"),
                fee=Sum("fee"),
            )
            .order_by("year")
            .values("year", "incomes", "profit", "total", "fee")
        )
