from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .lib.balance_rows import FIRST_ROW_YEAR, LAST_ROW_YEAR


class BalanceRow(models.Model):
    """An Owner's money for one year: an account's (`AccountBalance`), or one that can
    show a profit (`ProfitBalance`)."""

    owner_field: str
    sync_fields: list[str]

    year = models.PositiveIntegerField(
        validators=[MinValueValidator(FIRST_ROW_YEAR), MaxValueValidator(LAST_ROW_YEAR)]
    )
    latest_check = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True
