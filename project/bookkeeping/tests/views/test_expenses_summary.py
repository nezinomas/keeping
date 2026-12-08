import re
from datetime import date

import pytest
from django.urls import reverse

from ....core.tests.utils import hook
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ..helper import script_json

pytestmark = pytest.mark.django_db

TYPE_TITLE = "Groceries"
NAME_TITLE = "Bread"
ROW_DATE = date(1999, 1, 1)
PRICE = 112


def test_view_load_form(client_logged):
    t = ExpenseTypeFactory(title=TYPE_TITLE)
    n = ExpenseNameFactory(title=NAME_TITLE, parent=t)

    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.get(url)
    html = response.content.decode("utf-8")

    assert f'<option value="{t.pk}">{TYPE_TITLE}</option>' in html
    assert f'<option value="{t.pk}:{n.pk}">{NAME_TITLE}</option>' in html


# the form's submit: its name and its label
def test_the_form_draws_its_filter_button(client_logged):
    url = reverse("bookkeeping:summary_expenses")
    html = client_logged.get(url).content.decode("utf-8")

    assert re.findall(
        r'<form\b[^>]*id="expenses-summary-form">(?:(?!</form>).)*?'
        r'<button type="submit" name="(\w+)"[^>]*>([^<]*)</button>',
        html,
        re.S,
    ) == [("search", "Filtruoti")]


def test_view(client_logged):
    t = ExpenseTypeFactory(title=TYPE_TITLE)
    n = ExpenseNameFactory(title=NAME_TITLE, parent=t)
    ExpenseFactory(expense_type=t, expense_name=n, date=ROW_DATE, price=PRICE)

    data = {"types": [t.pk, f"{t.pk}:{n.pk}"]}

    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.post(url, data)
    actual = response.content.decode("utf-8")

    chart = script_json(actual, "chart-data")
    assert re.findall(r'<div id="([\w-]+)">\s*<script id="chart-data"', actual) == [
        "chart-container"
    ]
    assert chart["categories"] == [ROW_DATE.year]
    assert [row["data"] for row in chart["data"]] == [[float(PRICE)], [float(PRICE)]]
    assert len(re.findall(rf"<table {hook('main')}>", actual)) == 1
    assert re.search(rf"<td {hook('text-left')}>{TYPE_TITLE}</td>", actual)
    assert actual.count('<th data-cell="">2,24</th>') == 2
    assert re.findall(r"<tfoot>\s*<tr>\s*<th\b[^>]*>([^<]*)</th>", actual) == ["Viso"]


# nothing found draws no chart and no table, anywhere on the page
@pytest.mark.parametrize(
    "types",
    [
        pytest.param(lambda: [ExpenseNameFactory().pk], id="a_name_with_no_records"),
        pytest.param(lambda: [], id="no_types"),
    ],
)
def test_a_filter_finding_nothing_draws_no_chart_or_table(client_logged, types):
    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.post(url, {"types": types()})
    actual = response.content.decode("utf-8")

    assert ("chart-container" in actual, "<table" in actual) == (False, False)


def test_a_types_year_with_nothing_draws_the_legacy_hyphen(client_logged):
    first = ExpenseTypeFactory(title="First")
    second = ExpenseTypeFactory(title="Second")
    ExpenseFactory(date=date(1999, 1, 1), expense_type=first, price=112)
    ExpenseFactory(date=date(2000, 1, 1), expense_type=second, price=224)

    url = reverse("bookkeeping:summary_expenses")
    data = {"types": [first.pk, second.pk]}
    content = client_logged.post(url, data).content.decode()

    # each type's two years, its year with nothing "-"; then the years' totals and the
    # total
    assert re.findall(r'<t[dh] data-cell="(\w*)">([^<]*)</t[dh]>', content) == [
        ("", "1,12"),
        ("empty", "-"),
        ("empty", "-"),
        ("", "2,24"),
        ("", "1,12"),
        ("", "2,24"),
        ("", "3,36"),
    ]
