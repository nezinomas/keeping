import re
from types import SimpleNamespace

import pytest

from .utils import (
    DELETE,
    EDIT,
    FOLD_SWITCH,
    OTHER_FILTER_LINE,
    OTHER_SWITCH,
    PAPER_TABLE_HOOKS,
    acts_both_ways,
    both_ways,
    closed_fold,
    form_posts_to,
    page_links,
    render_cotton,
)

FOLD_LABEL = "Closed ones"
FOLD_PAGE = (
    "<c-notice>No rows</c-notice>"
    '<c-filter-line :items="items" />'
    '<c-switch model="other">Other</c-switch>'
    "{% include 'core/closed_fold.html' %}"
)


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param(
            FOLD_PAGE,
            [
                "No rows",
                OTHER_FILTER_LINE,
                OTHER_SWITCH,
                ("", [(("main__name",), "Name")], [("Open", False, "")]),
                FOLD_SWITCH,
                (
                    ' x-show="shown" x-cloak',
                    [(("main__name",), "Name")],
                    [("Shut", True, "uždaryta 2020")],
                ),
            ],
            id="each_group_by_its_own_reader",
        ),
        pytest.param(
            '<div class="closed-fold" x-data="{ shown: false }"><p>More</p>'
            "<c-paper-table /></div>",
            # the markup as drawn: the blank lines `paper_table.html` opens with too
            ["<p>More</p>\n\n\n\n", ("", [], [])],
            id="a_head_holding_more_reads_as_its_markup",
        ),
    ],
)
def test_closed_fold_reads_each_group_in_page_order(source, expected):
    drawn = render_cotton(
        source,
        items=[],
        rows=[SimpleNamespace(pk=1, title="Open")],
        closed_rows=[SimpleNamespace(pk=2, title="Shut", closed=2020)],
        header="Name",
        url_name="savings:type_update",
        label=FOLD_LABEL,
    )

    assert closed_fold(drawn, FOLD_LABEL) == expected


@pytest.mark.parametrize(
    "form_id, content, expected",
    [
        pytest.param(
            "f",
            '<form method="POST" id="f" hx-post="/b/" data-hx-post="/a/">',
            "/b/",
            id="not_the_data_hx_post",
        ),
        pytest.param(
            "f",
            '<form method="POST" id="f" hx-post="/new/?x=1">',
            "/new/?x=1",
            id="the_whole_url",
        ),
        pytest.param(
            "f", '<form method="POST" id="g" hx-post="/b/">', "", id="no_form_of_its_id"
        ),
        pytest.param(
            "a.b",
            '<form method="POST" id="axb" hx-post="/x/">',
            "",
            id="its_id_read_as_text",
        ),
    ],
)
def test_form_posts_to_returns_the_hx_post_of_its_form(form_id, content, expected):
    assert form_posts_to(content, form_id) == expected


def test_page_links_reads_each_paging_link_once():
    # the middle page of three: both arrows, each beside a number of the same url
    drawn = render_cotton(
        '<a role="button" hx-get="/elsewhere/">Away</a>'
        '<c-paging url="/x/" search="a b" :paginator_object="paginator"'
        ' :page_obj="page" target="#t" />',
        paginator=SimpleNamespace(total_pages=3, page_range=[1, 2, 3], ELLIPSIS="…"),
        page=SimpleNamespace(
            current_page=2,
            has_previous=True,
            previous_page_number=1,
            has_next=True,
            next_page_number=3,
        ),
    )

    assert page_links(drawn) == [
        {
            "url": "/x/?page=1&search=a%20b",
            "text": "",
            "title": "Ankstesnis puslapis",
            "target": "#t",
            "hooks": ("bi-chevron-double-left",),
            "icon": (),
        },
        {
            "url": "/x/?page=1&search=a%20b",
            "text": "1",
            "title": "",
            "target": "#t",
            "hooks": (),
            "icon": (),
        },
        {
            "url": "/x/?page=3&search=a%20b",
            "text": "3",
            "title": "",
            "target": "#t",
            "hooks": (),
            "icon": (),
        },
        {
            "url": "/x/?page=3&search=a%20b",
            "text": "",
            "title": "Kitas puslapis",
            "target": "#t",
            "hooks": (),
            "icon": ("bi-chevron-double-right",),
        },
    ]


EDIT_ACT, DELETE_ACT = (
    f'<button type="button" class="{name}" hx-get="/{act}/" hx-target="#mainModal"'
    f' hx-sync="this:drop" hx-on:dblclick="event.stopPropagation()" title="{title}">'
    for name, act, title in (
        ("lead-cell__link", "edit", EDIT),
        ("bin-cell__bin", "delete", DELETE),
    )
)


@pytest.mark.parametrize(
    "cells, placed",
    [
        pytest.param(
            f'<td>{EDIT_ACT}</td><td>1</td><c-bin-cell url="/delete/" />',
            True,
            id="each_in_its_own_cell",
        ),
        pytest.param(
            f"<td>{EDIT_ACT}{DELETE_ACT}</td><c-bin-cell />",
            False,
            id="bin_in_the_lead_cell_beside_an_empty_bin_cell",
        ),
        pytest.param(
            f"<td>{EDIT_ACT}{DELETE_ACT}</td><td>1</td>",
            False,
            id="bin_in_the_lead_cell_and_no_bin_cell",
        ),
        pytest.param(
            f"<td>{EDIT_ACT}{DELETE_ACT}</td>",
            False,
            id="bin_in_the_lead_cell_alone",
        ),
        pytest.param(
            f"<td>{EDIT_ACT}</td><td>{DELETE_ACT}</td><c-bin-cell />",
            False,
            id="bin_in_a_cell_between",
        ),
    ],
)
def test_acts_read_both_ways_only_from_their_own_cells(cells, placed):
    row = render_cotton(f'<c-edit-row url="/edit/">{cells}</c-edit-row>')
    acts = [("/edit/", [("/edit/", EDIT), ("/delete/", DELETE)])]

    assert (acts_both_ways(row) == both_ways(acts)) is placed


def test_paper_table_hooks_are_its_default_class():
    drawn = render_cotton("<c-paper-table />")

    shells = re.findall(r'<table class="([^"]*)"', drawn)
    assert [tuple(sorted(shell.split())) for shell in shells] == [PAPER_TABLE_HOOKS]
