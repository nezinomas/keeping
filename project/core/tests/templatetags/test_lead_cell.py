import re

import pytest

from ..utils import hook, render_cotton

# the page's own values under the names the cell's options read
PAGE = {"url": "/page/", "delete_url": "/page/delete/", "class": "page"}

LINK = (
    rf'<button type="button" {hook("lead-cell__link")} hx-get="/update/"'
    r' hx-target="#mainModal" hx-sync="this:drop" title="Redaguoti">Salary</button>'
)
BIN = (
    rf'<button type="button" {hook("lead-cell__bin")} hx-get="/delete/"'
    r' hx-target="#mainModal" hx-sync="this:drop" title="Trinti" aria-label="Trinti">'
    rf"<i {hook('bi-trash-fill')}></i></button>"
)


# a double click on the cell opens one form: each act drops its second click, and the
# row's own double-click never hears it
def _cell(td, acts):
    return (
        rf"{td}\s*<span {hook('lead-cell')}"
        r' hx-on:dblclick="event.stopPropagation\(\)">'
        rf"\s*{acts}\s*</span>\s*</td>"
    )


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
    ],
)
def test_a_lead_cell_draws_its_edit_link_and_any_bin(source, cell):
    actual = render_cotton(source, **PAGE).strip()

    assert re.fullmatch(cell, actual)
