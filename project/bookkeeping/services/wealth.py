from dataclasses import dataclass

from django.db.models import QuerySet, Sum

from ...core.mixins.shows_profit import FRESH_WORTH
from ...pensions.services.model_services import PensionBalanceModelService
from ...savings.services.model_services import SavingBalanceModelService
from ...users.models import User
from .pensions import PENSION_TYPES
from .savings import FUND_TYPES


@dataclass(frozen=True)
class Wealth:
    """A year's money by where it stands. A Fund of kind Pensijos counts in
    `pension_kind_funds`, any other in `funds`."""

    accounts: int
    funds: int
    pension_kind_funds: int
    pension_funds: int

    @classmethod
    def load(cls, user: User, year: int, accounts: int) -> "Wealth":
        balances = SavingBalanceModelService(user)
        return cls(
            accounts=accounts,
            funds=_fresh_worth(balances.year_of_types(year, FUND_TYPES)),
            pension_kind_funds=_fresh_worth(
                balances.year_of_types(year, PENSION_TYPES)
            ),
            pension_funds=_fresh_worth(PensionBalanceModelService(user).year(year)),
        )

    @property
    def money(self) -> int:
        return self.accounts + self.funds + self.pension_kind_funds

    @property
    def wealth(self) -> int:
        return self.money + self.pension_funds


def _fresh_worth(balances: QuerySet) -> int:
    """The balance rows' market value, a stale one counting none."""
    return balances.aggregate(total=Sum("market_value", filter=FRESH_WORTH, default=0))[
        "total"
    ]
