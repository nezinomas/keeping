import re

import pytest
from django.utils import translation
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.money_cells import NOTHING
from ..utils import flat_figure_cells, render_cotton, split_class

# the page's own values under the names a cell's options read
PAGE = {
    "value": 5678,
    "colspan": 3,
    "signed": True,
    "worth_check": "match",
    "check": "mismatch",
    "percent": 12.5,
    "show": "open",
    "empty": True,
    "group": True,
    "fold": True,
    "number": 7.5,
    "live": "pageTotal",
    "places": "whole",
    "class": "page-class",
    "column": "total",
    "drawn": "9.999",
}


@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-figure-cell :value="figure" />',
            (("main__figure",), ' data-cell=""', "12,34"),
            id="its-value",
        ),
        # a figure that is no money at a table's two decimals, the page's places unread
        pytest.param(
            '<c-figure-cell :number="figure" />',
            (("main__figure",), ' data-cell=""', "1.234,00"),
            id="its-number",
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
    content = _drawn(source, figure=1234, **PAGE)

    hooks = (PAGE["class"], "month-table__total", "main__group-start", "main__fold")
    assert _cells(content, *hooks) == [cell]


# a check's state lands on the cell; an empty one draws none (Q08.6)
@pytest.mark.parametrize(
    "check, cell",
    [
        pytest.param("mismatch", ' data-cell="" data-check="mismatch"', id="mismatch"),
        pytest.param("", ' data-cell=""', id="empty"),
    ],
)
def test_a_figure_cell_carries_the_check_it_is_given(check, cell):
    content = _drawn('<c-figure-cell :value="1234" check="{{ check }}" />', check=check)

    assert _cells(content) == [(("main__figure",), cell, "12,34")]


# money in cents, drawn with its cents; a month with nothing the empty mark
@pytest.mark.parametrize(
    "figure, cell",
    [
        pytest.param(1234, (' data-cell=""', "12,34"), id="cents"),
        pytest.param(0, (' data-cell="empty"', NOTHING), id="zero"),
    ],
)
def test_a_value_draws_as_money(figure, cell):
    content = _drawn('<c-figure-cell :value="figure" />', figure=figure)

    assert [(attrs, text) for _, attrs, text in _cells(content)] == [cell]


# a Month table's Total column by its state, as `<c-sort-th>` marks its header; an
# app's own class beside `main__figure`, as core names no app's; an empty one, none
@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-figure-cell :value="figure" column="total" />',
            (("main__figure", "month-table__total"), ' data-cell=""', "12,34"),
            id="total-column",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" class="plans-table__over" />',
            (("main__figure", "plans-table__over"), ' data-cell=""', "12,34"),
            id="its-class",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" class="" />',
            (("main__figure",), ' data-cell=""', "12,34"),
            id="no-class",
        ),
    ],
)
def test_a_figure_cell_wears_the_class_its_caller_names(source, cell):
    content = _drawn(source, figure=1234)

    assert _cells(content, "month-table__total", "plans-table__over") == [cell]


def _drawn(source, **context):
    return flat_figure_cells(render_cotton(source, **context))


def _cells(content, *also):
    """Each cell's (hooks of `main__figure` and `also` its class holds, its other
    attributes, its text)."""
    return [
        (*split_class(attrs, "main__figure", *also), text)
        for attrs, text in re.findall(r"<td\b([^>]*)>([^<]*)</td>", content)
    ]


# a fund's percent in one decimal (Q44.1), wearing its profit's sign unless the figure
# or the percent reads 0, where the cell is the empty mark
@pytest.mark.parametrize(
    "figure, percent, cell",
    [
        pytest.param(
            -1234, -0.05, (' data-sign="loss" data-cell=""', "-0,1%"), id="loss"
        ),
        pytest.param(
            -1234, 2.5, (' data-sign="loss" data-cell=""', "2,5%"), id="figure-signs"
        ),
        pytest.param(
            1234, 0.05, (' data-sign="gain" data-cell=""', "0,1%"), id="reads-0,1"
        ),
        pytest.param(
            1234, 12.46, (' data-sign="gain" data-cell=""', "12,5%"), id="rounded"
        ),
        pytest.param(1234, 0.04, (' data-cell="empty"', NOTHING), id="reads-0"),
    ],
)
def test_a_percent_cell_signs_itself(figure, percent, cell):
    content = _percent_cell(figure, percent)

    assert [(attrs, text) for _, attrs, text in _cells(content)] == [cell]


# any percent: an empty-mark cell is `empty` and unsigned, a drawn one ends in "%",
# and a figure of 0 signs nothing
@given(
    figure=st.integers(-(10**6), 10**6),
    percent=st.floats(-1000, 1000, allow_nan=False).map(lambda p: round(p, 3)),
)
@example(figure=1234, percent=0.05)
@example(figure=-1234, percent=-0.05)
@example(figure=0, percent=-0.049)
def test_a_percent_cell_is_the_empty_mark_or_its_percent(figure, percent):
    [(_, attrs, text)] = _cells(_percent_cell(figure, percent))
    empty = text == NOTHING

    assert (
        attrs.endswith(f'data-cell="{"empty" if empty else ""}"'),
        "data-sign" in attrs and (empty or figure == 0),
        empty or text.endswith("%"),
    ) == (True, False, True)


def _percent_cell(figure, percent):
    return _drawn(
        '<c-figure-cell :value="figure" :percent="percent" />',
        figure=figure,
        percent=percent,
    )


# `signed` and a Worth check's sign give way to the percent's: one that reads 0 is
# the empty mark, unsigned
@pytest.mark.parametrize(
    "source, cell",
    [
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" signed />',
            (' data-cell="empty"', NOTHING),
            id="signed",
        ),
        pytest.param(
            '<c-figure-cell :value="figure" :percent="percent" worth_check="mismatch" />',
            ("", NOTHING),
            id="worth-check",
        ),
    ],
)
def test_a_percent_that_reads_0_drops_the_cells_sign(source, cell):
    content = _drawn(source, figure=-40, percent=-0.004)

    assert [(attrs, text) for _, attrs, text in _cells(content)] == [cell]


# a fee folds away on a phone (`main__fold`), as the column's header does
def test_a_figure_cell_folds_when_told():
    content = _drawn('<c-figure-cell :value="figure" fold />', figure=1234)

    assert [(hooks, text) for hooks, _, text in _cells(content, "main__fold")] == [
        (("main__figure", "main__fold"), "12,34")
    ]


# a figure that is no money (Drinks' servings) in two decimals, read as it is
@pytest.mark.parametrize(
    "number, cell",
    [
        pytest.param(1.0, (' data-cell=""', "1,00"), id="whole"),
        pytest.param(1234.567, (' data-cell=""', "1.234,57"), id="rounded"),
        pytest.param(0.004, (' data-cell="empty"', NOTHING), id="reads-0"),
    ],
)
def test_a_number_cell_draws_its_figure_as_it_is(number, cell):
    content = _drawn('<c-figure-cell :number="n" />', n=number)

    assert [(attrs, text) for _, attrs, text in _cells(content)] == [cell]


# a total the page's Alpine keeps (the import review's Lines total): drawn as the
# server sums it, then as the expression, in cents, reads on the page
@pytest.mark.parametrize(
    "language, figure, locale, text",
    [
        pytest.param("lt", 1234, "de-DE", "12,34", id="figure"),
        pytest.param("lt", 0, "de-DE", NOTHING, id="reads-0"),
        pytest.param("en", 123450, "en", "1,234.50", id="english"),
    ],
)
def test_a_live_cell_hands_its_figure_to_the_page(language, figure, locale, text):
    with translation.override(language):
        content = _drawn(
            '<c-figure-cell :value="figure" live="linesTotal" />', figure=figure
        )

    assert re.findall(
        r'<td\b[^>]* :data-cell="([^"]*)" data-cell="[^"]*">'
        r'<span x-text="([^"]*)">([^<]*)</span></td>',
        content,
    ) == [
        (
            "linesTotal ? '' : 'empty'",
            # the attribute's own line break, valid between the call's arguments
            f"linesTotal ? (linesTotal / 100).toLocaleString('{locale}',\n "
            "{minimumFractionDigits: 2, maximumFractionDigits: 2}) : "
            f"'{NOTHING}'",
            text,
        )
    ]


# a figure Python already drew as text (a Type table's sums and share)
@pytest.mark.parametrize(
    "text, cell",
    [
        pytest.param("1.234", (' data-cell=""', "1.234"), id="figure"),
        pytest.param(NOTHING, (' data-cell="empty"', NOTHING), id="empty-mark"),
    ],
)
def test_a_drawn_cell_shows_its_text_and_its_empty_mark(text, cell):
    content = _drawn('<c-figure-cell :drawn="text" />', text=text)

    assert [(attrs, text) for _, attrs, text in _cells(content)] == [cell]
