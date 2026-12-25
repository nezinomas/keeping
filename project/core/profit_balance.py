from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .lib.balance_rows import FIRST_ROW_YEAR, LAST_ROW_YEAR
from .lib.db_sync import SAVING_FIELDS
from .mixins.shows_profit import ShowsProfitMixin


class ShowsProfitManager(models.Manager):
    """Each row it reads carries `shows_profit`, worked out by `shows_profit_q`."""

    def get_queryset(self):
        return super().get_queryset().annotate(shows_profit=self.model.shows_profit_q())


class ProfitBalance(ShowsProfitMixin, models.Model):
    """An Owner's balance row for a year that can show a profit: a Fund's
    (`SavingBalance`) or a Pension fund's (`PensionBalance`).

    A subclass adds the Owner's foreign key, names it in `owner_field`, returns the
    Owner from `owner` and states `closed_in_year` (`ShowsProfitMixin`)."""

    owner_field: str
    sync_fields = SAVING_FIELDS

    year = models.PositiveIntegerField(
        validators=[MinValueValidator(FIRST_ROW_YEAR), MaxValueValidator(LAST_ROW_YEAR)]
    )
    latest_check = models.DateTimeField(null=True, blank=True)
    past_amount = models.IntegerField(default=0)
    past_fee = models.IntegerField(default=0)
    fee = models.IntegerField(default=0)
    per_year_incomes = models.IntegerField(default=0)
    per_year_fee = models.IntegerField(default=0)
    sold = models.IntegerField(default=0)
    sold_fee = models.IntegerField(default=0)
    incomes = models.IntegerField(default=0)
    market_value = models.IntegerField(default=0)
    profit_sum = models.IntegerField(default=0)
    profit_proc = models.FloatField(default=0.0)
    sold_since_check = models.IntegerField(default=0)

    objects = ShowsProfitManager()

    class Meta:
        abstract = True

    @property
    def owner(self):
        """The row's Owner, a Fund or a Pension fund; its model returns it."""
        raise NotImplementedError
