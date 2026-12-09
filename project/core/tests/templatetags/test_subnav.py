import re

import pytest
from django.template.loader import render_to_string

from ...tabs import Tab
from ..utils import hook, hooks_of, render_cotton

TABS = [(Tab("index", "Apžvalga"), "/t/index/"), (Tab("data", "Duomenys"), "/t/")]
BUTTON = re.compile(r"<button\b([^>]*)>\s*([^<]*?)\s*</button>")
# what the subnav draws before its `.tabs` box and after it
AROUND_TABS = re.compile(
    rf"<nav {hook('subnav')}>(.*?)<div {hook('tabs')}[^>]*>.*?</div>(.*?)</nav>", re.S
)


def tab_attributes(name, url, state):
    """A Tab's button's attributes, its classes as the hooks it carries."""
    selected, tabindex = {"open": ("true", "0"), "closed": ("false", "-1")}[state]
    return {
        "id": f"tab-{name}",
        "class": ("active", "tab") if state == "open" else ("tab",),
        "role": "tab",
        "aria-controls": "tab_content",
        "aria-selected": selected,
        "tabindex": tabindex,
        ":class": f"{{ active: tab === '{name}' }}",
        ":aria-selected": f"tab === '{name}'",
        ":tabindex": f"tab === '{name}' ? 0 : -1",
        "@click": f"tab = '{name}'",
        "hx-get": url,
        "hx-push-url": "true",
        "hx-target": "#tab_content",
        "hx-indicator": "#indicator",
    }


def tab_reads(drawn):
    """A button's attributes of those a Tab draws, its classes as its hooks."""
    named = {name: drawn.get(name, "") for name in tab_attributes("", "", "open")}
    return named | {"class": hooks_of(named["class"], "active", "tab")}


def test_each_tab_is_a_button_that_loads_its_url_into_the_tab_content():
    content = render_to_string("cotton/subnav.html", {"tabs": TABS, "active": "data"})

    # the attributes a Tab draws, read by name: one added beside them is no change
    actual = [
        (tab_reads(dict(re.findall(r'\s([^\s=]+)="([^"]*)"', attrs))), label)
        for attrs, label in BUTTON.findall(content)
    ]
    assert actual == [
        (tab_attributes("index", "/t/index/", "closed"), "Apžvalga"),
        (tab_attributes("data", "/t/", "open"), "Duomenys"),
    ]


def test_the_subnav_scrolls_its_open_tab_into_view():
    content = render_to_string("cotton/subnav.html", {"tabs": TABS, "active": "data"})

    row = re.search(
        rf'<div\b(?=[^>]*\s{hook("tabs")})(?=[^>]*\srole="tablist")[^>]*>', content
    ).group()
    assert (
        "x-init=\"const open = $el.querySelector('[aria-selected=true]');"
        " $el.scrollLeft = open.offsetLeft - $el.offsetLeft"
        ' - ($el.clientWidth - open.offsetWidth) / 2"'
    ) in row


@pytest.mark.parametrize(
    "slots, expected",
    [
        pytest.param(
            '<c-slot name="before"><a id="step-before">Spalis</a></c-slot>'
            '<c-slot name="after"><a id="step-after">Gruodis</a></c-slot>',
            (
                '\n    <a id="step-before">Spalis</a>\n    ',
                '\n    <a id="step-after">Gruodis</a>\n',
            ),
            id="both",
        ),
        pytest.param(
            '<c-slot name="before"><a id="step-before">Spalis</a></c-slot>',
            ('\n    <a id="step-before">Spalis</a>\n    ', "\n"),
            id="before_only",
        ),
        pytest.param(
            '<c-slot name="after"><a id="step-after">Gruodis</a></c-slot>',
            ("\n    ", '\n    <a id="step-after">Gruodis</a>\n'),
            id="after_only",
        ),
        # today's markup, to the byte: the nav opens onto its tabs and closes after them
        pytest.param("", ("\n    ", "\n"), id="neither"),
    ],
)
def test_the_subnav_draws_only_the_controls_it_is_given_around_its_tabs(
    slots, expected
):
    # a page's own `before` and `after` must not leak into a subnav given none
    content = render_cotton(
        f'<c-subnav :tabs="tabs" active="data">{slots}</c-subnav>',
        tabs=TABS,
        before="the page's before",
        after="the page's after",
    )

    assert AROUND_TABS.search(content).groups() == expected
