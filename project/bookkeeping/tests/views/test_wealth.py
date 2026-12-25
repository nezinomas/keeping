from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import select_year, tab_fragment
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....pensions.tests.factories import PensionFactory, PensionTypeFactory
from ....savings.tests.factories import SavingTypeFactory
from ..factories import AccountWorthFactory, PensionWorthFactory
from ..helper import quiet_build, tab_cards
from ..signals.helpers import buy, worth, worth_date

pytestmark = pytest.mark.django_db


def _wealth_and_averages():
    """Each figure its own, so a Card that reads another's shows."""
    january = date(1999, 1, 1)
    # the accounts end at 4 800,00 - 1 000,00 = 3 800,00; their Worth is not read
    IncomeFactory(date=january, price=500000)
    ExpenseFactory(date=january, price=20000)
    # the next year's money and fund differ, so a figure read for the wrong year shows
    IncomeFactory(date=date(2000, 1, 1), price=7000)
    AccountWorthFactory(price=390000, date=worth_date(year=1999))
    fund = SavingTypeFactory()
    buy(fund, 100000, when=january)
    worth(fund, 130000, year=1999)
    worth(fund, 150000, year=2000)
    pension = PensionTypeFactory()
    PensionFactory(pension_type=pension, date=january, price=60000, fee=0)
    PensionWorthFactory(pension_type=pension, price=70000, date=worth_date(year=1999))


def _cards(client, user, today):
    """(label, figure) of each of Apžvalga's Cards for 1999."""
    select_year(user, 1999)
    with quiet_build(user):
        _wealth_and_averages()

    with time_machine.travel(today, tick=False):
        content = tab_fragment(client, reverse("bookkeeping:tab_overview"))
    return [card[:2] for card in tab_cards(content)]


def test_apzvalgas_first_cards_read_the_wealth(client_logged, main_user):
    assert _cards(client_logged, main_user, "1999-06-01")[:2] == [
        ("Pinigai", "5.100"),
        ("Turtas", "5.800"),
    ]


# one month holds the year's 5 000,00 in and 200,00 out; an average divides them by
# the months reached, and a year not started draws its averages empty
@pytest.mark.parametrize(
    "today, averages",
    [
        pytest.param("1999-06-01", ["833", "33"], id="running-of-six"),
        pytest.param("1998-06-01", ["&mdash;", "&mdash;"], id="not-started"),
    ],
)
def test_apzvalgas_last_cards_read_the_averages(
    client_logged, main_user, today, averages
):
    assert _cards(client_logged, main_user, today)[2:] == [
        ("Vidutinės pajamos", averages[0]),
        ("Vidutinės išlaidos", averages[1]),
    ]
