from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ...services.accounts import AccountsTotal, load_service
from ..helper import seed_account_balances

pytestmark = pytest.mark.django_db

FIELDS = ("past", "incomes", "expenses", "balance", "have", "delta")
# a Worth check on each seeded row, so its Delta is counted
CHECKED = datetime(1999, 1, 1, tzinfo=ZoneInfo("Europe/Vilnius"))


@pytest.mark.parametrize(
    "seeded, expect",
    [
        pytest.param(
            [("A", 1999, 1, 2, 3, 4, 5, 6), ("B", 1999, 10, 20, 30, 40, 50, 60)],
            dict(zip(FIELDS, (11, 22, 33, 44, 55, 66))) | {"worth_check": "mismatch"},
            id="the_years_rows_summed",
        ),
        pytest.param(
            [("A", 2000, 1, 2, 3, 4, 5, 6)],
            dict.fromkeys(FIELDS, 0) | {"worth_check": "not_counted"},
            id="a_later_years_row_adds_nothing",
        ),
        pytest.param(
            [("A", 1998, 4, 0, 0, 4, 5, 6)],
            dict(zip(FIELDS, (4, 0, 0, 4, 5, 6))) | {"worth_check": "mismatch"},
            id="the_last_row_carried",
        ),
    ],
)
def test_total_row(main_user, seeded, expect):
    seed_account_balances(
        [
            (t, y, dict(zip(FIELDS, v)) | {"latest_check": CHECKED})
            for t, y, *v in seeded
        ]
    )

    actual = load_service(main_user, 1999).total_row

    assert actual == AccountsTotal(**expect)


def test_the_rows_read_by_account_title(main_user):
    seed_account_balances([("B", 1999, {}), ("A", 1999, {})])

    actual = load_service(main_user, 1999).items

    assert [row.account.title for row in actual] == ["A", "B"]
