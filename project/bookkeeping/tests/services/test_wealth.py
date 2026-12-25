from dataclasses import astuple

import pytest

from ....pensions.tests.factories import PensionBalanceFactory, PensionTypeFactory
from ....savings.tests.factories import SavingBalanceFactory, SavingTypeFactory
from ...services.wealth import Wealth
from ..helper import quiet_syncs

pytestmark = pytest.mark.django_db


def _worths_of_each_kind():
    """Two worths of each kind that count, a stale one and the next year's beside;
    the first Fund of a kind is closed in 1999, the year read."""
    rows = [(1999, 0), (1999, 0), (1999, 1), (2000, 0)]
    prices = {
        "funds": (1, 2, 1000, 5000),
        "shares": (10, 20, 1000, 5000),
        "pensions": (100, 200, 1000, 5000),
    }
    for kind, worths in prices.items():
        for i, ((year, sold), price) in enumerate(zip(rows, worths, strict=True)):
            SavingBalanceFactory(
                saving_type=SavingTypeFactory(
                    title=f"{kind} {i}", type=kind, closed=None if i else 1999
                ),
                year=year,
                market_value=price,
                sold_since_check=sold,
            )
    for i, ((year, sold), price) in enumerate(
        zip(rows, (30000, 40000, 1000, 5000), strict=True)
    ):
        PensionBalanceFactory(
            pension_type=PensionTypeFactory(title=f"Pension {i}"),
            year=year,
            market_value=price,
            sold_since_check=sold,
        )


def _another_journals_worths(journal):
    for kind in ("funds", "shares", "pensions"):
        fund = SavingTypeFactory(title=f"Their {kind}", type=kind, journal=journal)
        SavingBalanceFactory(saving_type=fund, sold_since_check=0)
    pension = PensionTypeFactory(title="Their pension", journal=journal)
    PensionBalanceFactory(pension_type=pension, sold_since_check=0)


@pytest.mark.parametrize(
    "seed, funds, pension_kind_funds, pension_funds",
    [
        # an empty year reads the database's default, an int zero
        pytest.param(lambda: None, 0, 0, 0, id="nothing"),
        pytest.param(_worths_of_each_kind, 33, 300, 70000, id="each-kind"),
    ],
)
def test_wealth_sums_each_kinds_fresh_worths_of_the_year(
    main_user, second_user, seed, funds, pension_kind_funds, pension_funds
):
    with quiet_syncs():
        seed()
        _another_journals_worths(second_user.journal)

    actual = Wealth.load(main_user, 1999, 7)

    assert (actual, {type(part) for part in astuple(actual)}) == (
        Wealth(
            accounts=7,
            funds=funds,
            pension_kind_funds=pension_kind_funds,
            pension_funds=pension_funds,
        ),
        {int},
    )
