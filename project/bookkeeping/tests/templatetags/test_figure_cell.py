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

    assert [
        (*split_class(attrs, "main__figure"), text)
        for attrs, text in re.findall(r"<td\b([^>]*)>([^<]*)</td>", content)
    ] == [cell]
