from datetime import date

import pytest

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import select_year
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ...views import TabOverview
from ..helper import cell_texts, panels_titled, rendered_on

pytestmark = pytest.mark.django_db


def test_the_forecast_has_no_route_of_its_own(client_logged):
    assert client_logged.get("/bookkeeping/forecast/").status_code == 404


def test_a_running_years_forecast_stands_beside_its_year_strip(rf, main_user):
    select_year(main_user, 1999)
    IncomeFactory(price=1000, date=date(1999, 1, 5))
    ExpenseFactory(price=200, date=date(1999, 1, 6))
    ExpenseFactory(price=300, date=date(1999, 2, 6))
    content = rendered_on(rf, main_user, TabOverview, date(1999, 2, 10))

    (forecast,) = panels_titled(content, "Prognozė")
    (year_strip,) = panels_titled(content, "1999 metai")

    # the Year strip beside it reads the rows alone: the two Panels are not swapped
    assert (cell_texts(forecast)[1], cell_texts(year_strip)[1]) == (
        [NOTHING, "-15,00", "-15,00"],
        [NOTHING, "5,00", "5,00"],
    )
