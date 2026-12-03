import re

import pytest

from ..utils import hook, render_cotton, split_class

# (the th's attributes, the button's) of each sort header
HEADER = re.compile(r"<th([^>]*)>\s*<button\b([^>]*)>([^<]*)</button>\s*</th>")


def _headers(source, **context):
    return HEADER.findall(render_cotton(source, **context))


@pytest.mark.parametrize(
    "url, expected",
    [
        pytest.param("/t/", "/t/?order=title", id="no_query"),
        pytest.param("/t/?scope=all", "/t/?scope=all&amp;order=title", id="query"),
    ],
)
def test_a_sort_header_adds_its_order_to_the_urls_query(url, expected):
    headers = _headers(
        '<c-sort-th key="title" active="share" :url="url" target="#t">T</c-sort-th>',
        url=url,
    )

    assert [
        (re.findall(r'hx-get="([^"]*)" hx-target="([^"]*)"', button), label)
        for _, button, label in headers
    ] == [([(expected, "#t")], "T")]


@pytest.mark.parametrize(
    "key, descending, active, expected",
    [
        pytest.param(
            "title", False, "title", ' aria-sort="ascending"', id="name_sorted"
        ),
        pytest.param("7", True, "7", ' aria-sort="descending"', id="figure_sorted"),
        pytest.param("7", True, "title", "", id="figure_not_sorted"),
        pytest.param("title", False, "7", "", id="name_not_sorted"),
    ],
)
def test_only_the_sorted_header_states_its_order(key, descending, active, expected):
    headers = _headers(
        '<c-sort-th :key="key" :descending="descending" :active="active" url="/t/">'
        "T</c-sort-th>",
        key=key,
        descending=descending,
        active=active,
    )

    assert [th for th, _, _ in headers] == [expected]


@pytest.mark.parametrize(
    "descending, expected",
    [
        pytest.param(False, "ascending", id="name_up"),
        pytest.param(True, "descending", id="figure_down"),
    ],
)
def test_every_header_is_a_button_pointing_the_way_its_column_sorts(
    descending, expected
):
    headers = _headers(
        '<c-sort-th key="7" :descending="descending" active="title" url="/t/">'
        "T</c-sort-th>",
        descending=descending,
    )

    # a button is in the Tab order and answers Enter, which a bare <a> is not
    assert [
        (
            bool(re.match(rf'\s*type="button" {hook("sort-th")}', button)),
            re.findall(r'data-sort="([^"]*)"', button),
        )
        for _, button, _ in headers
    ] == [(True, [expected])]


@pytest.mark.parametrize(
    "prefix, expected",
    [
        # htmx gives the focus back by id after the swap (Q382)
        pytest.param("detailed-t", ["detailed-t-sort-7"], id="named"),
        pytest.param("", [], id="no_prefix"),
    ],
)
def test_a_sort_header_s_id_names_its_table_and_column(prefix, expected):
    headers = _headers(
        '<c-sort-th key="7" active="title" url="/t/" :prefix="prefix">T</c-sort-th>',
        prefix=prefix,
    )

    assert [re.findall(r'\bid="([^"]*)"', button) for _, button, _ in headers] == [
        expected
    ]


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param(
            '<c-sort-th key="title" active="share" url="/t/"'
            ' align="left">T</c-sort-th>',
            (),
            id="align_is_gone",
        ),
        pytest.param(
            '<c-sort-th key="title" active="share" url="/t/"'
            ' column="total">T</c-sort-th>',
            ("month-table__total",),
            id="total_column",
        ),
        # a class given by the caller is dropped, as an attribute
        pytest.param(
            '<c-sort-th key="title" active="share" url="/t/" class="x">T</c-sort-th>',
            (),
            id="class_written",
        ),
        pytest.param(
            '<c-sort-th key="title" active="share" url="/t/"'
            ' :class="extra">T</c-sort-th>',
            (),
            id="class_passed",
        ),
    ],
)
def test_a_sort_header_maps_its_state_to_a_class(source, expected):
    content = render_cotton(source, extra="x")

    assert [
        split_class(th, "month-table__total", "x")
        for th in re.findall(r"<th([^>]*)>", content)
    ] == [(expected, "")]


def test_a_header_without_a_url_fails_loudly():
    # the page's own url does not stand in for the header's
    with pytest.raises(ValueError, match="the template value url is empty"):
        render_cotton('<c-sort-th key="title">T</c-sort-th>', url="/puslapio/")


@pytest.mark.parametrize(
    "source, emptied",
    [
        pytest.param(
            '<c-sort-th url="/t/">T</c-sort-th>',
            '<c-sort-th key="" descending="" active="" url="/t/" target="" column=""'
            ' prefix="">T</c-sort-th>',
            id="sorted",
        ),
        # a given key draws an unsorted header, where a leaked target, active, state
        # or direction shows
        pytest.param(
            '<c-sort-th key="title" url="/t/">T</c-sort-th>',
            '<c-sort-th key="title" descending="" active="" url="/t/" target=""'
            ' column="" prefix="">T</c-sort-th>',
            id="unsorted",
        ),
    ],
)
def test_a_sort_header_draws_nothing_it_is_not_given(source, emptied):
    page = {
        "key": "Puslapio",
        "active": "title",
        "url": "/puslapio/",
        "target": "#puslapio",
        "column": "total",
        "descending": True,
        "prefix": "puslapio",
    }

    assert render_cotton(source, **page) == render_cotton(emptied)
