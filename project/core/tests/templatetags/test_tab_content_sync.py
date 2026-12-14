import re

import pytest

from ..utils import WRITES, render_cotton

PICKS = [{"key": "title", "label": "Pavadinimas"}]
ITEMS = [{"label": "Sausis", "url": "/t/?month=1", "active": False}]
PAGES = {"total_pages": 2, "page_range": [1, 2], "ELLIPSIS": "…"}
PAGE = {
    "current_page": 1,
    "has_previous": False,
    "has_next": True,
    "next_page_number": 2,
}

# each component whose GETs swap the target its caller names
COMPONENTS = {
    "sort_th": '<c-sort-th key="title" url="/t/" target="{target}">T</c-sort-th>',
    "sort_control": '<c-sort-control :picks="picks" url="/t/" target="{target}" />',
    "filter_line": '<c-filter-line :items="items" target="{target}" />',
    "paging": (
        '<c-paging url="/t/" :paginator_object="pages" :page_obj="page"'
        ' target="{target}" />'
    ),
    "search_form": '<c-search-form url="/t/" reset_url="/t/" target="{target}" />',
}
SYNCED = re.compile(r'<(\w+)\b[^>]*?\s(hx-sync(?::inherited)?)="([^"]*)"')


@pytest.mark.parametrize(
    "component, carrier",
    [
        pytest.param("sort_th", ("button", "hx-sync"), id="sort_th"),
        pytest.param("sort_control", ("div", "hx-sync:inherited"), id="sort_control"),
        pytest.param("filter_line", ("nav", "hx-sync:inherited"), id="filter_line"),
        pytest.param("paging", ("ul", "hx-sync:inherited"), id="paging"),
        # its form and its Reset button are two GETs
        pytest.param("search_form", ("form", "hx-sync:inherited"), id="search_form"),
    ],
)
def test_a_get_into_the_tab_content_replaces_the_one_in_flight(component, carrier):
    # a late answer to an earlier control would draw over the last one's
    drawn = {
        target: _render(COMPONENTS[component].format(target=target))
        for target in ("#tab_content", "#data")
    }
    # a caller that names no target reads none from the page around it
    drawn["none"] = _render(
        re.sub(r' target="\{target\}"', "", COMPONENTS[component]),
        target="#tab_content",
    )

    assert {
        target: (SYNCED.findall(content), bool(WRITES.search(content)))
        for target, content in drawn.items()
    } == {
        # a write under the synced element would inherit the queue
        "#tab_content": ([(*carrier, "#tab_content:replace")], False),
        "#data": ([], False),
        "none": ([], False),
    }


def _render(source, **context):
    return render_cotton(
        source, picks=PICKS, items=ITEMS, pages=PAGES, page=PAGE, **context
    )
