import re

import pytest
from django.utils.translation import override

from ...lib.form_widgets import (
    DatePickerWidget,
    DecimalCommaWidget,
    YearPickerWidget,
)

DATE = {"class": "date-picker", "placeholder": " "}
YEAR = {"class": "year-picker", "placeholder": " "}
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
