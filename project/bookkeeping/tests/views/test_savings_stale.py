import pytest

from ....core.lib.money_cells import NOTHING
from ....users.models import User
from ..helper import (
    funds_table,
    quiet_build,
    row_cells,
    stale_fund,
)
from ..signals.helpers import YEAR, worth

pytestmark = pytest.mark.django_db


STALE_ROWS = [
    pytest.param(
        "savings",
        "funds",
        YEAR,
        [],
        "1.000,00",
        [NOTHING, NOTHING],
        id="funds",
    ),
    pytest.param(
        "pensions",
        "pensions",
        YEAR,
        [],
        "1.000,00",
        [NOTHING, NOTHING],
        id="pensions",
    ),
    pytest.param(
        "savings",
        "funds",
        YEAR + 1,
        [],
        "1.000,00",
        [NOTHING, NOTHING],
        id="next-year",
    ),
    pytest.param(
        "savings",
        "funds",
        YEAR,
        [70000],
        "700,00",
        ["100,00", "10,0%"],
        id="fresh",
    ),
]


def _stale_row(client, user, panel, kind, year, later_worths):
    with quiet_build(user):
        fund = stale_fund(kind=kind)
        for price in later_worths:
            worth(fund, price)
    User.objects.update(year=year)

    return row_cells(funds_table(client, panel), "Stale")


@pytest.mark.parametrize(
    "panel, kind, year, later_worths, shown, _profit_figure", STALE_ROWS
)
def test_a_fund_shows_its_latest_worth(
    client_logged, main_user, panel, kind, year, later_worths, shown, _profit_figure
):
    row = _stale_row(client_logged, main_user, panel, kind, year, later_worths)

    assert row[9] == shown


@pytest.mark.parametrize("panel, kind, year, later_worths, _shown, profit", STALE_ROWS)
def test_the_profit_reads_dashes_until_a_worth_after_the_sell(
    client_logged, main_user, panel, kind, year, later_worths, _shown, profit
):
    row = _stale_row(client_logged, main_user, panel, kind, year, later_worths)

    assert row[10:12] == profit
