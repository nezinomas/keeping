import re

import pytest

from ..utils import hook, render_cotton

# the page's own values under the names the cell's options read
PAGE = {"url": "/page/", "delete_url": "/page/delete/", "class": "page"}

# a double click on an act opens one form: the act drops its second click, and the
# row's own double-click never hears it; one on the cell's free area is the row's
ONE_FORM = r' hx-sync="this:drop" hx-on:dblclick="event.stopPropagation\(\)"'
LINK = (
    rf'<button type="button" {hook("lead-cell__link")} hx-get="/update/"'
    rf' hx-target="#mainModal"{ONE_FORM} title="Redaguoti">Salary</button>'
)
BIN = (
    rf'<button type="button" {hook("lead-cell__bin")} hx-get="/delete/"'
    rf' hx-target="#mainModal"{ONE_FORM} title="Trinti" aria-label="Trinti">'
    rf"<i {hook('bi-trash-fill')}></i></button>"
)


def _cell(td, acts):
    return rf"{td}\s*<span {hook('lead-cell')}>\s*{acts}\s*</span>\s*</td>"


@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-lead-cell url="/update/" delete_url="/delete/" class="main__name">'
            "Salary</c-lead-cell>",
            _cell(f"<td {hook('main__name')}>", rf"{LINK}\s*{BIN}"),
            id="with-bin",
        ),
        pytest.param(
            '<c-lead-cell url="/update/" class="main__name">Salary</c-lead-cell>',
            _cell(f"<td {hook('main__name')}>", LINK),
            id="edit-only",
        ),
        pytest.param(
            '<c-lead-cell url="/update/">Salary</c-lead-cell>',
            _cell("<td>", LINK),
            id="no-class",
        ),
        pytest.param(
            '<c-lead-cell delete_url="/delete/">Salary</c-lead-cell>',
            _cell("<td>", rf"Salary\s*{BIN}"),
            id="bin-alone",
        ),
    ],
)
def test_a_lead_cell_draws_its_acts(source, cell):
    actual = render_cotton(source, **PAGE).strip()

    assert re.fullmatch(cell, actual)


def test_a_lead_cell_without_a_url_fails_loudly():
    # the page's own url does not stand in for the cell's
    with pytest.raises(ValueError, match="the template value url is empty"):
        render_cotton("<c-lead-cell>Salary</c-lead-cell>", url="/page/")
