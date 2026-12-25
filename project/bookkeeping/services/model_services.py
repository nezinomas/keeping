from functools import reduce
from operator import or_

from django.db.models import F, Max, Model, Q
from django.db.models.functions import ExtractYear

from ...core.services.model_services import BaseModelService
from .. import models


class WorthModelService(BaseModelService):
    """A Worth's service: the journal's own worths of `owner`, and each year's latest
    Have of each Owner."""

    model: type[Model]
    owner: str

    def get_queryset(self):
        return self.model.objects.select_related(self.owner).filter(
            **{f"{self.owner}__journal": self.user.journal}
        )

    def have(self):
        fld = f"{self.owner}_id"
        qs = [
            *(
                self.objects.annotate(year=ExtractYear(F("date")))
                .values("year", fld)
                .annotate(latest_date=Max("date"))
                .order_by("year")
            )
        ]

        items = [Q(date=x["latest_date"]) & Q(**{fld: x[fld]}) for x in qs]
        if not items:
            return []

        rows = (
            self.objects.filter(reduce(or_, items))
            .order_by("pk")
            .annotate(year=ExtractYear(F("date")))
            .values(
                "year",
                latest_check=F("date"),
                category_id=F(f"{self.owner}__id"),
                have=F("price"),
            )
        )
        # two worths may share a second: the one entered last counts
        return [*{(row["category_id"], row["year"]): row for row in rows}.values()]


class AccountWorthModelService(WorthModelService):
    model = models.AccountWorth
    owner = "account"


class SavingWorthModelService(WorthModelService):
    model = models.SavingWorth
    owner = "saving_type"


class PensionWorthModelService(WorthModelService):
    model = models.PensionWorth
    owner = "pension_type"
