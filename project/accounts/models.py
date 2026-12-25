from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from ..core.lib.balance_rows import FIRST_ROW_YEAR, LAST_ROW_YEAR
from ..core.lib.db_sync import ACCOUNT_FIELDS
from ..core.models import TitleAbstract
from ..journals.models import Journal


class Account(TitleAbstract):
    order = models.PositiveIntegerField(default=10)
    created = models.DateTimeField(auto_now_add=True)
    closed = models.PositiveIntegerField(
        blank=True,
        null=True,
    )
    journal = models.ForeignKey(
        Journal, on_delete=models.CASCADE, related_name="accounts"
    )

    class Meta:
        ordering = ["order", "title"]
        constraints = [
            models.UniqueConstraint(
                fields=["journal", "slug"], name="accounts_account_unique_slug"
            ),
        ]


class AccountBalance(models.Model):
    owner_field = "account"
    sync_fields = ACCOUNT_FIELDS

    account = models.ForeignKey(
        Account, on_delete=models.CASCADE, related_name="accounts_balance"
    )
    year = models.PositiveIntegerField(
        validators=[MinValueValidator(FIRST_ROW_YEAR), MaxValueValidator(LAST_ROW_YEAR)]
    )
    latest_check = models.DateTimeField(null=True, blank=True)
    past = models.IntegerField(default=0)
    incomes = models.IntegerField(default=0)
    expenses = models.IntegerField(default=0)
    balance = models.IntegerField(default=0)
    have = models.IntegerField(default=0)
    delta = models.IntegerField(default=0)

    class Meta:
        ordering = ["year", "account__pk"]

    def __str__(self):
        return f"{self.account.title}"
