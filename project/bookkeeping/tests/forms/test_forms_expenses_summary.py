from datetime import date

import pytest

from ....expenses.tests.factories import ExpenseNameFactory, ExpenseTypeFactory
from ...forms import SummaryExpensesForm

TODAY = date(1999, 2, 2)

pytestmark = pytest.mark.django_db


# -------------------------------------------------------------------------------------
#                                                                 Summary Expenses Form
# -------------------------------------------------------------------------------------
def test_form_fields(main_user):
    form = SummaryExpensesForm(user=main_user, today=TODAY).as_p()

    assert '<select name="types"' in form


def test_form_load(main_user):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory()

    form = SummaryExpensesForm(user=main_user, today=TODAY).as_p()

    assert f'<option value="{t.pk}">Expense Type</option>' in form
    assert f'<option value="{t.pk}:{n.pk}">Expense Name</option>' in form


def test_form_empty_error(main_user):
    form = SummaryExpensesForm(
        user=main_user, today=TODAY, data={"types": [], "names": []}
    )

    assert not form.is_valid()
    assert form.errors["__all__"] == ["Reikia pasirinkti bent vieną kategoriją."]


@pytest.mark.parametrize("types", [2, 6])
def test_form_reads_its_types_and_names_in_two_queries(
    main_user, types, django_assert_num_queries
):
    for number in range(types):
        ExpenseNameFactory(parent=ExpenseTypeFactory(title=f"T{number}"))

    with django_assert_num_queries(2):
        SummaryExpensesForm(user=main_user, today=TODAY)
