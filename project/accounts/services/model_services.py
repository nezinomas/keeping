from django.db.models.functions import ExtractYear

from ...core.services.model_services import (
    ClosableOwnerModelService,
    YearRowModelService,
    max_year,
)
from .. import models


class AccountModelService(ClosableOwnerModelService):
    model = models.Account
    order = ("closed", "title")

    def latest_row_year(self, account: models.Account) -> int:
        if not account.pk:
            return 0

        year = ExtractYear("date")
        return max_year(
            (account.incomes, year),
            (account.expenses, year),
            (account.savings, year),
            (account.savings_close_to, year),
            (account.transactions_from, year),
            (account.transactions_to, year),
            (account.debt_from_account, year),
            (account.debt_return_account, year),
            (account.accounts_worth, year),
        )


class AccountBalanceModelService(YearRowModelService):
    def get_queryset(self):
        return models.AccountBalance.objects.select_related("account").filter(
            account__journal=self.user.journal
        )

    def year(self, year: int):
        return super().year(year).order_by("account__title")
