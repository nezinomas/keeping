import re

import pytest

from ..utils import hook, render_cotton, split_class

# a page's context may hold a `url`, a `tab` or a `phone`, which a pill without one
# never reads
PAGE = {"url": "/url/", "tab": "data", "phone": "hidden"}


@pytest.mark.parametrize(
    "marks, shown",
    [
        ("", ""),
        (' tab="types"', "x-show=\"tab === 'types'\" x-cloak "),
        (' phone="hidden"', 'data-phone="hidden" '),
        (
            ' tab="types" phone="hidden"',
            'x-show="tab === \'types\'" x-cloak data-phone="hidden" ',
        ),
    ],
    ids=["unmarked", "tab", "hidden-on-a-phone", "on-a-tab-and-hidden-on-a-phone"],
)
@pytest.mark.parametrize(
    "component, tag, label, attrs",
    [
        pytest.param(
            "pill",
            "button",
            "Naujas",
            'type="button" {shown}hx-get="/url/" hx-target="#mainModal" '
            'hx-sync="this:drop"',
            id="pill",
        ),
        pytest.param("link", "a", "Eiti", '{shown}href="/url/"', id="link"),
    ],
)
def test_a_quick_add_pill_or_link_draws_its_one_element(
    component, tag, label, attrs, marks, shown
):
    source = (
        f'<c-quick-add.{component} :url="url"{marks}>{label}</c-quick-add.{component}>'
    )

    content = render_cotton(source, **PAGE)

    assert [
        (found_tag, *split_class(found_attrs, "quick-add__pill"), text)
        for found_tag, found_attrs, text in re.findall(
            r"<(button|a)\b([^>]*)>(.*?)</\1>", content, re.S
        )
    ] == [(tag, ("quick-add__pill",), f" {attrs.format(shown=shown)}", label)]


@pytest.mark.parametrize("component", ["pill", "link"])
def test_a_quick_add_pill_or_link_without_a_url_fails_loudly(component):
    source = f"<c-quick-add.{component}>Naujas</c-quick-add.{component}>"

    with pytest.raises(ValueError, match="the template value url is empty"):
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
