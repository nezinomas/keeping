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


def test_view_load_form(client_logged):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory()

    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.get(url)
    html = response.content.decode("utf-8")

    assert f'<option value="{t.pk}">Expense Type</option>' in html
    assert f'<option value="{t.pk}:{n.pk}">Expense Name</option>' in html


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
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory()
    ExpenseFactory()

    data = {"types": [t.pk, f"{t.pk}:{n.pk}"]}

    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.post(url, data)
    actual = response.content.decode("utf-8")

    chart = script_json(actual, "chart-data")
    assert 'id="chart-container">' in actual
    assert chart["categories"] == [1999]
    assert [row["data"] for row in chart["data"]] == [[112.0], [112.0]]
    assert '<table class="main' in actual
    assert re.search(rf"<td {hook('text-left')}>Expense Type</td>", actual)
    assert actual.count('<th data-cell="">2,24</th>') == 2
    assert re.findall(r"<tfoot>\s*<tr>\s*<th\b[^>]*>([^<]*)</th>", actual) == ["Viso"]


def test_view_no_records_for_selected_expense_name(client_logged):
    obj = ExpenseNameFactory()

    data = {"types": [obj.pk]}

    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.post(url, data)
    actual = response.content.decode("utf-8")

    assert 'id="chart-container">' not in actual
    assert '<table class="main' not in actual


def test_view_no_data(client_logged):
    data = {"types": []}

    url = reverse("bookkeeping:summary_expenses")
    response = client_logged.post(url, data)
    actual = response.content.decode("utf-8")

    assert 'id="chart-container">' not in actual
    assert '<table class="main' not in actual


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
