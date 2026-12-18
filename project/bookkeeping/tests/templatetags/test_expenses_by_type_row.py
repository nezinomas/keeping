import re

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import flat_figure_cells, render_cotton


def test_a_row_given_no_total_draws_its_total_empty():
    content = render_cotton(
        '<c-expenses-by-type-row :row="row" :categories="categories" />',
        row={"Food": 100},
        categories=["Food"],
    )

    assert re.findall(r"<td[^>]*>([^<]*)</td>", flat_figure_cells(content)) == [
        "1,00",
        NOTHING,
    ]
