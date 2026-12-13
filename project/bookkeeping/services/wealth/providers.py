from django.db.models import QuerySet, Sum

from ....core.mixins.shows_profit import FRESH_WORTH
from ....pensions.services.model_services import PensionBalanceModelService
from ....savings.services.model_services import SavingBalanceModelService
from ....users.models import User
from .dtos import WealthDto


class WealthDataProvider:
    def __init__(self, user: User, year: int):
        self.user = user
        self.year = year

    def get_wealth_data(self, account_balance: int) -> WealthDto:
        return WealthDto(
            account_balance=account_balance,
            saving_balance=fresh_worth(
                SavingBalanceModelService(self.user).year(self.year)
            ),
            pension_balance=fresh_worth(
                PensionBalanceModelService(self.user).year(self.year)
            ),
        )


def fresh_worth(balances: QuerySet) -> int:
    """The balance rows' market value, a stale one counting none."""
    return balances.aggregate(total=Sum("market_value", filter=FRESH_WORTH, default=0))[
        "total"
    ]
