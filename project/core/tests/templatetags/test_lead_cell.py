import re

import pytest

from ..utils import hook, render_cotton

# the page's own values under the names the cells' options read
PAGE = {"url": "/page/", "class": "page"}

# a double click on an act opens one form: the act drops its second click, and the
# row's own double-click never hears it; one on the cell's free area is the row's
ONE_FORM = r' hx-sync="this:drop" hx-on:dblclick="event.stopPropagation\(\)"'
LINK = (
    rf'<button type="button" {hook("lead-cell__link")} hx-get="/update/"'
    rf' hx-target="#mainModal"{ONE_FORM} title="Redaguoti">Salary</button>'
)
BIN = (
    rf'<button type="button" {hook("bin-cell__bin")} hx-get="/delete/"'
    rf' hx-target="#mainModal"{ONE_FORM} title="Trinti" aria-label="Trinti">'
    rf"<i {hook('bi-trash-fill')}></i></button>"
)


def _cell(td, acts):
    return rf"{td}\s*{acts}\s*</td>"


@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-lead-cell url="/update/" class="main__name">Salary</c-lead-cell>',
            _cell(f"<td {hook('main__name')}>", LINK),
            id="class",
        ),
        pytest.param(
            '<c-lead-cell url="/update/">Salary</c-lead-cell>',
            _cell("<td>", LINK),
            id="no-class",
        ),
    ],
)
def test_a_lead_cell_draws_its_edit_link(source, cell):
    actual = render_cotton(source, **PAGE).strip()

    assert re.fullmatch(cell, actual)


def test_a_lead_cell_without_a_url_fails_loudly():
    # a cell with no url would hx-get the page itself into the modal; the page's own
    # url does not stand in for the cell's
    with pytest.raises(ValueError, match="the template value url is empty"):
        render_cotton("<c-lead-cell>Salary</c-lead-cell>", url="/page/")


@pytest.mark.parametrize(
    "source, content",
    [
        pytest.param('<c-bin-cell url="/delete/" />', BIN, id="bin"),
        # the page's own url does not stand in for the cell's
        pytest.param("<c-bin-cell />", "", id="empty"),
    ],
)
def test_a_bin_cell_draws_its_bin_or_an_empty_cell(source, content):
    actual = render_cotton(source, **PAGE).strip()

    assert re.fullmatch(rf"<td {hook('bin-cell')}>\s*{content}\s*</td>", actual)
