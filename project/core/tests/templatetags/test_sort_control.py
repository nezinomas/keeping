import re

import pytest

from ..utils import SORT_PICK, hook, render_cotton

# a pick reads a column's key and label
PICKS = ({"key": "title", "label": "Vardas"}, {"key": "7", "label": "Liepa"})
MONTHS = ({"key": "1", "label": "Sausis"}, {"key": "2", "label": "Vasaris"})

OPTION = re.compile(r'<option value="([^"]*)"([^>]*)>([^<]*)</option>')
MONTH_LIST = re.compile(r"<select\b([^>]*)>(.*?)</select>", re.S)
SOURCE = (
    '<c-sort-control :picks="picks" :months="months" :active="active" url="/t/"'
    ' target="#t" prefix="p" />'
)


def _list(options):
    """The month list's id, url, aria-label, the query key it sends a month under
    and its options, as the test reads them."""
    return (["p-months"], ["/t/"], ["Kitas mėnuo"], ["order"], options)


def _control(source=SOURCE, **context):
    return render_cotton(source, **{"picks": PICKS, "months": (), **context})


def test_each_pick_loads_its_order_and_only_the_shown_one_is_pressed():
    content = _control(active="7")

    assert SORT_PICK.findall(content) == [
        ("p-pick-title", "false", "/t/?order=title", "#t", "Vardas"),
        ("p-pick-7", "true", "/t/?order=7", "#t", "Liepa"),
    ]


@pytest.mark.parametrize(
    "active, months, expected",
    [
        pytest.param("title", (), [], id="no_months_no_list"),
        pytest.param(
            "title",
            MONTHS[:1],
            [_list([("", " disabled selected", "Kitas mėnuo"), ("1", "", "Sausis")])],
            id="label_shown",
        ),
        # a later selected option wins, so the chosen month shows in the list
        pytest.param(
            "1",
            MONTHS[:1],
            [
                _list(
                    [
                        ("", " disabled selected", "Kitas mėnuo"),
                        ("1", " selected", "Sausis"),
                    ]
                )
            ],
            id="month_shown",
        ),
    ],
)
def test_the_other_months_list_its_label_then_each_month(active, months, expected):
    content = _control(active=active, months=months)

    assert [
        (
            re.findall(r'id="([^"]*)"', select),
            re.findall(r'hx-get="([^"]*)" hx-trigger="change"', select),
            re.findall(r'aria-label="([^"]*)"', select),
            re.findall(r'\bname="([^"]*)"', select),
            OPTION.findall(options),
        )
        for select, options in MONTH_LIST.findall(content)
    ] == expected


@pytest.mark.parametrize(
    "push, expected",
    [
        pytest.param('push="true"', [' hx-push-url:inherited="true"'], id="pushed"),
        pytest.param("", [""], id="not_pushed"),
    ],
)
def test_a_control_pushes_its_order_only_when_told(push, expected):
    content = _control(SOURCE.replace("/>", f"{push} />"))

    assert re.findall(rf"<div {hook('sort-control')}([^>]*)>", content) == expected


# htmx gives the focus back by id after the swap (Q375)
@pytest.mark.parametrize(
    "prefix, expected",
    [
        pytest.param("p", ["p-pick-title", "p-pick-7", "p-months"], id="named"),
        pytest.param("", [], id="no_prefix"),
    ],
)
def test_a_control_s_ids_name_its_table(prefix, expected):
    content = _control(
        '<c-sort-control :picks="picks" :months="months" url="/t/" :prefix="prefix" />',
        months=MONTHS,
        prefix=prefix,
    )

    assert re.findall(r'\bid="([^"]*)"', content) == expected


def test_a_control_is_labelled_sort():
    content = _control(active="title")

    assert re.findall(
        rf"<span {hook('sort-control__label')}>([^<]*)</span>", content
    ) == ["Rūšiuoti:"]


@pytest.mark.parametrize(
    "picks, months",
    [
        pytest.param(PICKS, (), id="a_pick"),
        pytest.param((), MONTHS, id="the_month_list"),
    ],
)
def test_a_control_without_a_url_fails_loudly(picks, months):
    source = '<c-sort-control :picks="picks" :months="months" />'

    # the page's own url does not stand in for the control's
    with pytest.raises(ValueError, match="the template value url is empty"):
        render_cotton(source, picks=picks, months=months, url="/puslapio/")


# a value the caller leaves out is empty, never the page's own of that name; the
# picks row shows a leaked active, target, prefix or push
@pytest.mark.parametrize(
    "source, emptied",
    [
        pytest.param(
            '<c-sort-control url="/t/" />',
            '<c-sort-control picks="" months="" active="" url="/t/" target="" prefix=""'
            ' push="" />',
            id="only_a_url_given",
        ),
        pytest.param(
            '<c-sort-control :picks="own" url="/t/" />',
            '<c-sort-control :picks="own" months="" active="" url="/t/" target=""'
            ' prefix="" push="" />',
            id="picks_given",
        ),
    ],
)
def test_a_control_draws_nothing_it_is_not_given(source, emptied):
    page = {
        "picks": PICKS,
        "months": MONTHS,
        "active": "7",
        "url": "/puslapio/",
        "target": "#puslapio",
        "prefix": "puslapio",
        "push": "true",
    }

    assert render_cotton(source, own=PICKS, **page) == render_cotton(emptied, own=PICKS)
