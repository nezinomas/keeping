from datetime import date, timedelta

import pytest
from django.template import Context, Template
from django.utils import translation

from ...templatetags.weekdays import weekday_abbreviation

MONDAY = date(2026, 5, 4)


@pytest.mark.parametrize(
    "language, expected",
    [
        ("lt", ["Pr", "An", "Tr", "Kt", "Pn", "Št", "Sk"]),
        ("en", ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]),
    ],
)
def test_weekday_abbreviation_of_each_day_of_a_week(language, expected):
    template = Template("{% load weekdays %}{{ day|weekday_abbreviation }}")
    week = [MONDAY + timedelta(days=offset) for offset in range(7)]

    with translation.override(language):
        actual = [template.render(Context({"day": day})) for day in week]

    assert actual == expected


def test_weekday_abbreviation_is_a_plain_string():
    with translation.override("lt"):
        actual = weekday_abbreviation(MONDAY)

    assert (type(actual), actual) == (str, "Pr")
