import re

import pytest
from django.utils.translation import override

from ....accounts.forms import AccountForm
from ....books.forms import BookTargetForm
from ....drinks.forms import DrinkTargetForm
from ....expenses.forms import ExpenseNameForm
from ....plans.forms import CopyPlanForm, DayPlanForm
from ....savings.forms import SavingTypeForm
from ...lib.form_widgets import (
    DatePickerWidget,
    DecimalCommaWidget,
    YearPickerWidget,
)

DATE = {"class": "date-picker", "placeholder": " "}
YEAR = {
    "class": "year-picker",
    "placeholder": " ",
    "data-min-year": 1974,
    "data-max-year": 2050,
}
KEYUP = "$el.value = $el.value.replace(/,/g, '.').replace(/[^0-9.]/g, '')"
DECIMAL = {
    "inputmode": "decimal",
    "autocomplete": "off",
    "spellcheck": "false",
    "@keyup": KEYUP,
}


@pytest.mark.parametrize(
    "attrs, expect",
    [
        pytest.param(None, DATE, id="default"),
        pytest.param({}, DATE, id="empty"),
        pytest.param({"id": "date-input"}, {**DATE, "id": "date-input"}, id="added"),
        pytest.param(
            {"data-test": "123", "class": "custom-class"},
            {**DATE, "class": "custom-class", "data-test": "123"},
            id="overridden",
        ),
    ],
)
def test_date_picker_widget_attrs(attrs, expect):
    widget = DatePickerWidget(attrs=attrs)

    assert (widget.attrs, widget.format) == (expect, "%Y-%m-%d")


@pytest.mark.parametrize(
    "attrs, expect",
    [
        pytest.param(None, YEAR, id="default"),
        pytest.param(
            {"data-year": "2025", "class": "my-year"},
            {**YEAR, "class": "my-year", "data-year": "2025"},
            id="overridden",
        ),
    ],
)
def test_year_picker_widget_attrs(attrs, expect):
    assert YearPickerWidget(attrs=attrs).attrs == expect


@pytest.mark.parametrize(
    "form_class, field",
    [
        pytest.param(DayPlanForm, "year", id="plan"),
        pytest.param(CopyPlanForm, "year_from", id="copy_from"),
        pytest.param(CopyPlanForm, "year_to", id="copy_to"),
        pytest.param(AccountForm, "closed", id="account_closed"),
        pytest.param(SavingTypeForm, "closed", id="fund_closed"),
        pytest.param(BookTargetForm, "year", id="book_target"),
        pytest.param(DrinkTargetForm, "year", id="drink_target"),
        pytest.param(ExpenseNameForm, "valid_for", id="expense_name"),
    ],
)
def test_a_year_field_draws_the_years_its_picker_offers(form_class, field):
    drawn = form_class.base_fields[field].widget.render(field, None)

    assert re.findall(r'\sdata-(min|max)-year="([^"]*)"', drawn) == [
        ("min", "1974"),
        ("max", "2050"),
    ]


@pytest.mark.parametrize(
    "attribute, words",
    [
        pytest.param("data-clear", "Išvalyti", id="clear"),
        pytest.param(
            "data-clear-selection", "Išvalyti pasirinkimą", id="clear_selection"
        ),
        pytest.param("data-previous", "Ankstesni metai", id="previous"),
        pytest.param("data-next", "Vėlesni metai", id="next"),
        pytest.param("data-year", "{year} metai", id="year"),
    ],
)
def test_the_year_picker_reads_its_words_in_the_pages_language(attribute, words):
    # built before the page's language is known, as a form class is
    with override("en"):
        widget = YearPickerWidget()

    drawn = widget.render("year", None)

    assert re.findall(rf'\s{attribute}="([^"]*)"', drawn) == [words]


@pytest.mark.parametrize(
    "attrs, expect",
    [
        pytest.param(None, DECIMAL, id="default"),
        pytest.param(
            {"autocomplete": "on", "class": "x"},
            {**DECIMAL, "autocomplete": "on", "class": "x"},
            id="overridden",
        ),
    ],
)
def test_decimal_comma_widget_attrs(attrs, expect):
    assert DecimalCommaWidget(attrs=attrs).attrs == expect
