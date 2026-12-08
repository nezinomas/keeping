import re

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import element
from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ..factories import PensionWorthFactory, SavingWorthFactory
from ..helper import quiet_build, script_json

pytestmark = pytest.mark.django_db

CHART_TITLES = {
    "funds": "Fondai",
    "shares": "Akcijos",
    "pensions": "Pensijos III",
    "pensions2": "Pensijos II",
    "funds_shares": "Fondai, Akcijos",
    "funds_shares_pensions": "Fondai, Akcijos, Pensijos III",
}


# a year after the view's today is not drawn
@pytest.mark.parametrize(
    "today, years",
    [
        pytest.param("2000-06-01", [1999, 2000], id="both_years"),
        pytest.param("1999-06-01", [1999], id="next_year_not_yet"),
        pytest.param("2000-01-15", [1999, 2000], id="a_new_year_drawn_at_once"),
    ],
)
def test_view_summary_savings_renders_its_charts(
    main_user, client_logged, today, years
):
    with quiet_build(main_user):
        PensionWorthFactory(pension_type=PensionFactory().pension_type)
        for title, kind in (("x", "shares"), ("y", "funds"), ("z", "pensions")):
            fund = SavingTypeFactory(title=title, type=kind)
            SavingFactory(saving_type=fund)
            SavingWorthFactory(saving_type=fund)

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
