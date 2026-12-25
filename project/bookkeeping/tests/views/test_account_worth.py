import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ....accounts.tests.factories import AccountBalanceFactory, AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import element, select_year
from ..factories import AccountWorthFactory
from ..helper import tab_table

pytestmark = pytest.mark.django_db


def _accounts(client):
    return tab_table(client, "bookkeeping:tab_overview", "accounts")


def _two_checks():
    kasa = AccountFactory(title="Kasa")
    # the latest by its date, not by its place among the rows
    AccountWorthFactory(
        account=kasa, date=datetime(1999, 2, 2, tzinfo=ZoneInfo("UTC")), price=555
    )
    AccountWorthFactory(
        account=kasa, date=datetime(1999, 1, 1, tzinfo=ZoneInfo("UTC")), price=2
    )


def _no_check():
    AccountBalanceFactory(account=AccountFactory(title="Kasa"), year=1999, have=20)


# the name's tip, and Turiu: the row's sixth cell
NAME_TIP = element("span", "tip", "right") + (
    r'[^>]* tabindex="0" data-tip="([^"]*)" aria-description="\1">Kasa</span>\s*</td>'
)
HAVE = r">Kasa</span>\s*</td>(?:\s*<td[^>]*>[^<]*</td>){4}\s*<td[^>]*>([^<]*)</td>"


@pytest.mark.parametrize(
    "seed, read, shown",
    [
        pytest.param(_two_checks, NAME_TIP, "1999 m. vasario 2 d., 00:00", id="tip"),
        pytest.param(_two_checks, HAVE, "5,55", id="have"),
        # never counted: a Have the row holds is no Worth, so it is not drawn
        pytest.param(
            _no_check, NAME_TIP, "Nėra įrašo apie sąskaitos lėšas", id="no-check-tip"
        ),
        pytest.param(_no_check, HAVE, NOTHING, id="no-check-have"),
    ],
)
def test_accounts_row_reads_its_latest_worth(
    client_logged, main_user, seed, read, shown
):
    select_year(main_user, 1999)
    seed()

    assert re.findall(read, _accounts(client_logged)) == [shown]
