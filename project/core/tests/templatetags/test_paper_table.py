import re

import pytest

from ..utils import hooks_of, render_cotton


@pytest.mark.parametrize("name", ["caption", "body", "foot"])
def test_a_page_value_named_like_a_slot_stays_out_of_the_table(name):
    actual = render_cotton(
        '<c-paper-table><c-slot name="head"><tr></tr></c-slot>'
        "<tr><td>row</td></tr></c-paper-table>",
        **{name: "page value"},
    )

    assert "page value" not in actual
    assert re.search(r"<tbody>\s*<tr><td>row</td></tr>\s*</tbody>", actual)


@pytest.mark.parametrize(
    "passed, hooks",
    [
        pytest.param(
            ' caption_class="visually-hidden"', ("visually-hidden",), id="hidden"
        ),
        pytest.param("", (), id="shown"),
    ],
)
def test_a_caption_wears_the_class_its_table_passes(passed, hooks):
    actual = render_cotton(
        f'<c-paper-table caption="Pavadinimas"{passed}>'
        '<c-slot name="head"><tr></tr></c-slot></c-paper-table>'
    )

    found = re.findall(r'<caption(?: class="([^"]*)")?>Pavadinimas</caption>', actual)
    assert [hooks_of(classes, "visually-hidden") for classes in found] == [hooks]
