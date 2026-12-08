from django.db.models import Case, Value, When

from ...accounts.services.model_services import AccountBalanceModelService
from ...users.models import User
from ..lib.total_rows import total_row

# the Worth check's states: a Have equal to its Balance, one that is not, and an
# account with no Worth to read (`latest_check` empty)
MATCH = "match"
MISMATCH = "mismatch"
NOT_COUNTED = "not_counted"


def load_service(user: User, year: int) -> dict:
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
    fields = ["past", "incomes", "expenses", "balance", "have"]

    return {
        "items": data,
        "total_row": total_row(data, fields) | _total_worth_check(data),
    }


def _total_worth_check(rows) -> dict:
    """The Total's Delta sums the counted rows; its check mark needs each to match."""
    counted = [row for row in rows if row.worth_check != NOT_COUNTED]
    worth_check = MISMATCH
    if not counted:
        worth_check = NOT_COUNTED
    elif all(row.worth_check == MATCH for row in counted):
        worth_check = MATCH

    return {"delta": sum(row.delta for row in counted), "worth_check": worth_check}
