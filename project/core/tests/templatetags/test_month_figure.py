import re

import pytest

from ..utils import render_cotton, split_class


@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-month-figure :value="value" />',
            (("main__figure",), ' data-cell=""', "12,34"),
            id="a-figure",
        ),
        pytest.param(
            '<c-month-figure :value="zero" />',
            (("main__figure",), ' data-cell="empty"', "–"),
            id="zero",
        ),
        pytest.param(
            '<c-month-figure :value="value" class="month-table__total" />',
            (("main__figure", "month-table__total"), ' data-cell=""', "12,34"),
            id="its-class",
        ),
    ],
)
def test_a_month_figure_draws_its_cents_as_a_figure_cell(source, cell):
    content = render_cotton(source, value=1234, zero=0)

    actual = [
        (*split_class(attrs, "main__figure", "month-table__total"), text)
        for attrs, text in re.findall(r"<td\b([^>]*)>([^<]*)</td>", content)
    ]
    assert actual == [cell]
