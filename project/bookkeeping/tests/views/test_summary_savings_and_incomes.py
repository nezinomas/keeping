import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import element
from ....incomes.tests.factories import IncomeFactory
from ....savings.tests.factories import SavingTypeFactory
from ..helper import quiet_build, script_json
from ..signals.helpers import buy

pytestmark = pytest.mark.django_db


@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "incomes, savings, expected",
    [
        pytest.param(
            {2000: 1},
            {},
            {"categories": [1999, 2000]},
            id="categories",
        ),
        pytest.param(
            {1999: 1, 2000: 2},
            {},
            {"incomes": [1, 2]},
            id="incomes",
        ),
        pytest.param({1999: 1}, {}, {"incomes": [1, 0]}, id="incomes_one_empty_year"),
        pytest.param({}, {1999: 1, 2000: 2}, {"savings": [1, 2]}, id="savings"),
        pytest.param({}, {1999: 1}, {"savings": [1, 0]}, id="savings_one_empty_year"),
        pytest.param(
            {1999: 10},
            {1999: 1},
            {
                "categories": [1999, 2000],
                "incomes": [10, 0],
                "savings": [1, 0],
                "percents": [10, 0],
            },
            id="percents",
        ),
    ],
)
def test_view_renders_its_chart_data(
    main_user, client_logged, incomes, savings, expected
):
    with quiet_build(main_user):
        for year, price in incomes.items():
            IncomeFactory(date=date(year, 1, 1), price=price)
        fund = SavingTypeFactory(title="Fondas A")
        for year, price in savings.items():
            buy(fund, price, when=date(year, 1, 1))

    url = reverse("bookkeeping:summary_savings_and_incomes")
    content = client_logged.get(url).content.decode()
    data = script_json(content, "chart-data")

    assert {key: data[key] for key in expected} == expected
    (head,) = re.findall(r"<thead>(.*?)</thead>", content, re.S)
    assert re.findall(r"<th\b[^>]*>([^<]*)</th>", head) == ["Metai", "1999", "2000"]


def test_the_chart_draws_its_container_with_its_script(client_logged):
    url = reverse("bookkeeping:summary_savings_and_incomes")
    content = client_logged.get(url).content.decode()

    assert (
        re.findall(r'<div id="(chart-container)"></div>', content),
        re.findall(r'<script\b[^>]*src="[^"]*/(chart_summary_\w+\.js)"', content),
    ) == (["chart-container"], ["chart_summary_savings_and_incomes.js"])


# a legacy page, frozen: a year with nothing draws its "-", its state the raw figure's
@time_machine.travel("2000-1-1")
def test_a_year_with_nothing_draws_the_legacy_dash(client_logged):
    IncomeFactory(date=date(1999, 1, 1), price=300_000)
    buy(SavingTypeFactory(title="Fondas A"), 1, when=date(1999, 1, 1))

    url = reverse("bookkeeping:summary_savings_and_incomes")
    content = client_logged.get(url).content.decode()

    # incomes, savings, then the percent saved: 0,0003 % draws "-" but is no "empty"
    assert re.findall(r'<td data-cell="(\w*)">([^<]*)</td>', content) == [
        ("", "3.000,00"),
        ("empty", "-"),
        ("", "0,01"),
        ("empty", "-"),
        ("", "-"),
        ("empty", "-"),
    ]


# the page a webtest swaps a form beside: a pinned table, and no pin library to pin it
# (test_a_swap_beside_a_table_with_no_pin_library_throws_nothing)
def test_the_summary_draws_a_pinned_table_with_no_pin_library(client_logged):
    url = reverse("bookkeeping:summary_savings_and_incomes")
    content = client_logged.get(url).content.decode()

    assert {
        "pinned tables": len(re.findall(element("table", "sticky-table"), content)),
        "pin library": "sticky-table-headers.js" in content,
    } == {"pinned tables": 1, "pin library": False}
