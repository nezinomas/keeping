import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import element
from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingTypeFactory
from ..factories import PensionWorthFactory
from ..helper import quiet_build, script_json
from ..signals.helpers import buy, worth

pytestmark = pytest.mark.django_db

CHART_TITLES = {
    "funds": "Fondai",
    "shares": "Akcijos",
    "pensions": "Pensijos III",
    "pensions2": "Pensijos II",
    "funds_shares": "Fondai, Akcijos",
    "funds_shares_pensions": "Fondai, Akcijos, Pensijos III",
}

ROW_DATE = date(1999, 1, 1)
WORTH_DATE = datetime(1999, 1, 1, 2, 3, 4, tzinfo=ZoneInfo("Europe/Vilnius"))
ROW_YEAR = ROW_DATE.year


# a year after the view's today is not drawn
@pytest.mark.parametrize(
    "today, years",
    [
        pytest.param("2000-06-01", [ROW_YEAR, ROW_YEAR + 1], id="both_years"),
        pytest.param("1999-06-01", [ROW_YEAR], id="next_year_not_yet"),
        pytest.param(
            "2000-01-15", [ROW_YEAR, ROW_YEAR + 1], id="a_new_year_drawn_at_once"
        ),
    ],
)
def test_view_summary_savings_renders_its_charts(
    main_user, client_logged, today, years
):
    with quiet_build(main_user):
        pension = PensionFactory(date=ROW_DATE)
        PensionWorthFactory(pension_type=pension.pension_type, date=WORTH_DATE)
        for title, kind in (("x", "shares"), ("y", "funds"), ("z", "pensions")):
            fund = SavingTypeFactory(title=title, type=kind)
            buy(fund, 150, when=ROW_DATE)
            worth(fund, 150, month=1, day=1, year=ROW_YEAR)

    url = reverse("bookkeeping:summary_savings")
    # the travel stays behind the session's date, so the login holds
    with time_machine.travel(today, tick=False):
        content = client_logged.get(url).content.decode("utf-8")

    charts = {
        pointer: (
            f'<div id="{pointer}"></div>' in content,
            script_json(content, f"{pointer}_data")["title"],
            script_json(content, f"{pointer}_data")["categories"],
        )
        for pointer in CHART_TITLES
    }
    assert charts == {
        pointer: (True, title, years) for pointer, title in CHART_TITLES.items()
    }


def test_the_charts_load_their_script(client_logged):
    url = reverse("bookkeeping:summary_savings")
    content = client_logged.get(url).content.decode("utf-8")

    assert re.findall(
        r'<script\b[^>]*src="[^"]*/(chart_summary_\w+\.js)"', content
    ) == ["chart_summary_savings.js"]


def test_view_summary_savings_no_records(client_logged):
    url = reverse("bookkeeping:summary_savings")
    content = client_logged.get(url).content.decode("utf-8")

    drawn = [
        pointer
        for pointer in CHART_TITLES
        if f'<div id="{pointer}"></div>' in content
        or f'<script id="{pointer}_data"' in content
    ]
    assert (
        bool(re.search(element("div", "alert", "alert-warning"), content)),
        drawn,
    ) == (True, [])
