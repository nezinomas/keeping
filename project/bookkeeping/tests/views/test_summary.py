import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import hook
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ..helper import script_json

pytestmark = pytest.mark.django_db


@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "script_id, expected",
    [
        pytest.param(
            "chart-balance-data",
            {"categories": [1999, 2000], "incomes": [1, 2], "expenses": [3, 4]},
            id="balance",
        ),
        pytest.param(
            "chart-incomes-data",
            {"categories": [1999, 2000], "incomes": [1 / 12, 2], "salary": [1 / 12, 2]},
            id="incomes",
        ),
    ],
)
def test_view_renders_the_data_of_its_charts(client_logged, script_id, expected):
    for year, income, expense in ((1999, 1, 3), (2000, 2, 4)):
        IncomeFactory(date=date(year, 1, 1), price=income)
        ExpenseFactory(date=date(year, 1, 1), price=expense)

    content = client_logged.get(reverse("bookkeeping:summary")).content.decode()
    data = script_json(content, script_id)

    assert {key: data[key] for key in expected} == expected


# each chart's container and the script that draws it there; balance and incomes need
# two years, incomes types draws from one
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "years, expected",
    [
        pytest.param(
            (1999, 2000),
            [
                ("chart-balance-container", "chart_summary_balance.js"),
                ("chart-incomes-container", "chart_summary_incomes.js"),
                ("chart-incomes-types-container", "chart_summary_incomes_types.js"),
            ],
            id="two_years",
        ),
        pytest.param(
            (2000,),
            [("chart-incomes-types-container", "chart_summary_incomes_types.js")],
            id="one_year",
        ),
    ],
)
def test_each_chart_loads_its_script_in_its_container(client_logged, years, expected):
    for year in years:
        IncomeFactory(date=date(year, 1, 1), price=1)
        ExpenseFactory(date=date(year, 1, 1), price=1)

    content = client_logged.get(reverse("bookkeeping:summary")).content.decode()

    assert (
        re.findall(
            r'<div id="(chart-[\w-]+-container)">\s*'
            r'<script\b[^>]*src="[^"]*/(chart_summary_\w+\.js)"',
            content,
        )
        == expected
    )


# the notice in place of the balance chart, then of the incomes chart
NOTICE = re.compile(rf"<div {hook('alert-warning')}>\s*([^<]*?)\s*</div>")
MISSING_YEARS = "Trūksta duomenų. Reikia bent dviejų metų duomenų."


@pytest.mark.parametrize(
    "years", [pytest.param(0, id="no_data"), pytest.param(1, id="one_year")]
)
def test_fewer_than_two_years_draw_the_missing_data_notice(client_logged, years):
    for _ in range(years):
        IncomeFactory()
        ExpenseFactory()

    url = reverse("bookkeeping:summary")
    response = client_logged.get(url)
    actual = response.content.decode("utf-8")

    assert re.findall(NOTICE, actual) == [MISSING_YEARS] * 2
