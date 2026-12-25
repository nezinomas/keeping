from django.db import models

from .lib.balance_rows import YEAR_VALIDATORS


class BalanceRow(models.Model):
    """An Owner's money for one year: an account's (`AccountBalance`), or one that can
    show a profit (`ProfitBalance`)."""

    owner_field: str
    sync_fields: list[str]

    year = models.PositiveIntegerField(validators=YEAR_VALIDATORS)
    latest_check = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True
