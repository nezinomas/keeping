import re

import pytest

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import flat_figure_cells, render_cotton

# a month's row, each column its own figure in cents
ROW = {
    "incomes": 100,
    "expenses": 200,
    "balance": 300,
    "savings": 400,
    "savings_close": 500,
    "borrow": 600,
    "borrow_return": 700,
    "lend": 800,
    "lend_return": 900,
    "money_flow": 1000,
}


def test_a_month_row_draws_nothing_it_is_not_given():
    # the page's own values under the names the average row passes
    content = render_cotton(
        '<c-month-balance-row :row="row" />',
        row=ROW,
        blank_balance=True,
        end_label="page",
    )
    content = flat_figure_cells(content)

    assert re.findall(r"<td[^>]*>([^<]*)</td>", content) == [
        "1,00",
        "2,00",
        "3,00",
        "4,00",
        "5,00",
        "6,00",
        "7,00",
        "8,00",
        "9,00",
        "10,00",
    ]


# with a check, the last cell is the year-end flow carrying it; an empty check, or one
# the page holds but does not pass, is none: the row's own money flow (Q08.6)
@pytest.mark.parametrize(
    "source, last",
    [
        pytest.param(
            '<c-month-balance-row :row="row" :flow="2000" check="mismatch" />',
            (' data-sign="gain" data-cell="" data-check="mismatch"', "20,00"),
            id="mismatch",
        ),
        pytest.param(
            '<c-month-balance-row :row="row" check="mismatch" />',
            (' data-cell="empty" data-check="mismatch"', NOTHING),
            id="mismatch_without_flow",
        ),
        pytest.param(
            '<c-month-balance-row :row="row" :flow="2000" check="" />',
            (' data-cell=""', "10,00"),
            id="empty",
        ),
        pytest.param(
            '<c-month-balance-row :row="row" :flow="2000" />',
            (' data-cell=""', "10,00"),
            id="page-check",
        ),
    ],
)
def test_a_month_row_s_last_cell_reads_its_check(source, last):
    content = flat_figure_cells(render_cotton(source, row=ROW, check="mismatch"))

    cells = re.findall(
        r"<td\b[^>]*?((?: data-[a-z]+=\"[^\"]*\")*)>([^<]*)</td>", content
    )
    assert cells[-1] == last
