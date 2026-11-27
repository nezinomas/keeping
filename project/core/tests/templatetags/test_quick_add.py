import re

import pytest

from ..utils import hook, render_cotton

# a page's context may hold a `url`, a `tab` or a `phone`, which a pill without one
# never reads
PAGE = {"url": "/url/", "tab": "data", "phone": "hidden"}


@pytest.mark.parametrize(
    "marks, shown",
    [
        ("", ""),
        (' tab="types"', "x-show=\"tab === 'types'\" x-cloak "),
        (' phone="hidden"', 'data-phone="hidden" '),
    ],
    ids=["unmarked", "tab", "hidden-on-a-phone"],
)
@pytest.mark.parametrize(
    "component, label, element",
    [
        pytest.param(
            "pill",
            "Naujas",
            '<button type="button" {shown}class="quick-add__pill" hx-get="/url/"'
            ' hx-target="#mainModal">Naujas</button>',
            id="pill",
        ),
        pytest.param(
            "link",
            "Eiti",
            '<a {shown}class="quick-add__pill" href="/url/">Eiti</a>',
            id="link",
        ),
    ],
)
def test_a_quick_add_pill_or_link_draws_its_one_element(
    component, label, element, marks, shown
):
    source = (
        f'<c-quick-add.{component} :url="url"{marks}>{label}</c-quick-add.{component}>'
    )

    content = render_cotton(source, **PAGE)

    assert re.findall(r"<(?:button|a)\b.*?</(?:button|a)>", content, re.S) == [
        element.format(shown=shown)
    ]


@pytest.mark.parametrize("component", ["pill", "link"])
def test_a_quick_add_pill_or_link_without_a_url_fails_loudly(component):
    source = f"<c-quick-add.{component}>Naujas</c-quick-add.{component}>"

    with pytest.raises(ValueError, match="a required template value is empty"):
        render_cotton(source, **PAGE)


def test_the_attrs_land_on_the_bar_root():
    content = render_cotton('<c-quick-add id="x">slot</c-quick-add>')

    assert re.search(rf'<div {hook("quick-add")} id="x">', content)


def test_the_slot_follows_the_count_inside_the_pills():
    content = render_cotton("<c-quick-add><i>slot</i></c-quick-add>")

    assert re.search(
        rf"<div {hook('day-of-year')}>.*?</div>\s*"
        rf"<div {hook('quick-add__pills')}><i>slot</i></div>",
        content,
        re.S,
    )


@pytest.mark.parametrize(
    "source, expected",
    [
        pytest.param(
            '<c-quick-add><c-slot name="sheet"><form></form></c-slot></c-quick-add>',
            "<form></form>",
            id="sheet",
        ),
        pytest.param("<c-quick-add>slot</c-quick-add>", "", id="no_sheet"),
    ],
)
def test_the_sheet_slot_sits_above_the_bar(source, expected):
    content = render_cotton(source)
    above_the_bar = re.search(
        rf"<div {hook('quick-add')}[^>]*>(.*?)<div {hook('quick-add__bar')}>",
        content,
        re.S,
    )

    assert above_the_bar.group(1).strip() == expected
