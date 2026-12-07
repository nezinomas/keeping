import re

import pytest

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import render_cotton, split_class

# the page's own values under the names a cell's options read
PAGE = {
    "value": 5678,
    "colspan": 3,
    "signed": True,
    "worth_check": "match",
    "percent": 12.5,
    "show": "open",
    "empty": True,
    "group": True,
}


@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-figure-cell :value="figure" />',
            (("main__figure",), ' data-cell=""', "12,34"),
            id="its-value",
        ),
        pytest.param(
            "<c-figure-cell />",
            (("main__figure",), ' data-cell="empty"', NOTHING),
            id="no-value",
        ),
        # a cell with no meaning is blank, the page's value unread
        pytest.param(
            "<c-figure-cell empty />",
            (("main__figure",), ' data-cell="empty"', ""),
            id="not-applicable",
        ),
    ],
)
def test_a_figure_cell_draws_nothing_it_is_not_given(source, cell):
    content = render_cotton(source, figure=1234, **PAGE)

    assert _cells(content) == [cell]


def _cells(content):
    return [
        (*split_class(attrs, "main__figure"), text)
        for attrs, text in re.findall(r"<td\b([^>]*)>([^<]*)</td>", content)
    ]


# a fund's percent wears its profit's sign, unless the figure or the percent reads 0;
# its own branch, ahead of `signed` and a Worth check's
@pytest.mark.parametrize(
    "source, figure, percent, cell",
    [
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" />',
            -1234,
            -2.5,
            ' data-sign="loss" data-cell=""',
            id="loss",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" />',
            -1234,
            2.5,
            ' data-sign="loss" data-cell=""',
            id="the-figure-signs-it",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" />',
            0,
            1.5,
            ' data-cell=""',
            id="the-figure-reads-0",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" signed />',
            -40,
            -0.004,
            ' data-cell="empty"',
            id="signed-reads-0",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" worth_check="mismatch" />',
            -40,
            -0.004,
            "",
            id="worth-check-reads-0",
        ),
    ],
)
def test_a_percent_cell_signs_itself(source, figure, percent, cell):
    content = render_cotton(source, figure=figure, percent=percent)

    assert [attrs for _, attrs, _ in _cells(content)] == [cell]
