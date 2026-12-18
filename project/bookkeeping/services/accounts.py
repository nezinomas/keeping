from dataclasses import dataclass, field

from django.db.models import Case, QuerySet, Value, When

from ...accounts.services.model_services import AccountBalanceModelService
from ...users.models import User
from ..lib.total_rows import NOT_SUMMED, summed_fields, total_row

# the Worth check's states: a Have equal to its Balance, one that is not, and an
# account with no Worth to read (`latest_check` empty)
MATCH = "match"
MISMATCH = "mismatch"
NOT_COUNTED = "not_counted"


@dataclass(frozen=True)
class AccountsTotal:
    """The Account balances table's total row: its columns summed, the Delta over the
    counted rows and the Worth check of them all."""

    past: int
    incomes: int
    expenses: int
    balance: int
    have: int
    delta: int = field(metadata=NOT_SUMMED)
    worth_check: str = field(metadata=NOT_SUMMED)


ACCOUNTS_TABLE_FIELDS = summed_fields(AccountsTotal)


@dataclass(frozen=True)
class AccountBalancesTable:
    """Apžvalga's Account balances table: a row per account, and its total row."""

    items: QuerySet
    total_row: AccountsTotal


def load_service(user: User, year: int) -> AccountBalancesTable:
    data = (
        AccountBalanceModelService(user)
        .year(year)
        .annotate(
            worth_check=Case(
                When(latest_check__isnull=True, then=Value(NOT_COUNTED)),
                When(delta=0, then=Value(MATCH)),
                default=Value(MISMATCH),
            )
        )
    )
    counted = [row for row in data if row.worth_check != NOT_COUNTED]

    return AccountBalancesTable(
        items=data,
        total_row=AccountsTotal(
            **total_row(data, ACCOUNTS_TABLE_FIELDS),
            delta=sum(row.delta for row in counted),
            worth_check=_total_worth_check(counted),
        ),
    )


def _total_worth_check(counted) -> str:
    """The Total's check mark needs each counted row to match."""
    if not counted:
        return NOT_COUNTED

    if all(row.worth_check == MATCH for row in counted):
        return MATCH

    return MISMATCH
