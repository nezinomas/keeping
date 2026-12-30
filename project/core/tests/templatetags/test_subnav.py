import re

import pytest
from django.template.loader import render_to_string

from ...tabs import Tab
from ..utils import TAB_CONTENT_SYNC, WRITES, hook, hooks_of, render_cotton

# each Tab beside its url and whether it is open
TABS = [
    (Tab("index", "Apžvalga"), "/t/index/", False),
    (Tab("data", "Duomenys"), "/t/", True),
]
BUTTON = re.compile(r"<button\b([^>]*)>\s*([^<]*?)\s*</button>")
# what the subnav draws before its `.tabs` box and after it
AROUND_TABS = re.compile(
    rf"<nav {hook('subnav')} {TAB_CONTENT_SYNC}>"
    rf"(.*?)<div {hook('tabs')}[^>]*>.*?</div>(.*?)</nav>",
    re.S,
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
        # the three bindings the one x-bind replaced
        ":class": "",
        ":aria-selected": "",
        ":tabindex": "",
        "x-bind": f"marks('{name}')",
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
    content = render_to_string("cotton/subnav.html", {"tabs": TABS})

    # the attributes a Tab draws, read by name: one added beside them is no change
    actual = [
        (tab_reads(dict(re.findall(r'\s([^\s=]+)="([^"]*)"', attrs))), label)
        for attrs, label in BUTTON.findall(content)
    ]
    assert actual == [
        (tab_attributes("index", "/t/index/", "closed"), "Apžvalga"),
        (tab_attributes("data", "/t/", "open"), "Duomenys"),
    ]


@pytest.mark.parametrize(
    "scrolls",
    [
        pytest.param(
            "x-init=\"const open = $el.querySelector('[aria-selected=true]');"
            " $el.scrollLeft = open.offsetLeft - $el.offsetLeft"
            ' - ($el.clientWidth - open.offsetWidth) / 2"',
            id="on_load",
        ),
        pytest.param(
            '@click="$nextTick(() => $event.target.scrollIntoView('
            "{ block: 'nearest', inline: 'center' }))\"",
            id="on_press",
        ),
    ],
)
def test_the_subnav_scrolls_its_open_tab_into_view(scrolls):
    content = render_to_string("cotton/subnav.html", {"tabs": TABS})

    # a quoted value is read whole: the press handler's own holds a `>`
    row = re.search(
        rf'<div\b(?=[^>]*\s{hook("tabs")})(?=[^>]*\srole="tablist")'
        r'(?:"[^"]*"|[^">])*>',
        content,
    ).group()
    assert scrolls in row


@pytest.mark.parametrize(
    "slots, expected",
    [
        pytest.param(
            '<c-slot name="before"><a id="step-before">Spalis</a></c-slot>'
            '<c-slot name="after"><a id="step-after">Gruodis</a></c-slot>',
            ('<a id="step-before">Spalis</a>', '<a id="step-after">Gruodis</a>'),
            id="both",
        ),
        pytest.param(
            '<c-slot name="before"><a id="step-before">Spalis</a></c-slot>',
            ('<a id="step-before">Spalis</a>', ""),
            id="before_only",
        ),
        pytest.param(
            '<c-slot name="after"><a id="step-after">Gruodis</a></c-slot>',
            ("", '<a id="step-after">Gruodis</a>'),
            id="after_only",
        ),
        # the nav opens onto its tabs and closes after them
        pytest.param("", ("", ""), id="neither"),
    ],
)
def test_the_subnav_draws_only_the_controls_it_is_given_around_its_tabs(
    slots, expected
):
    # a page's own `before` and `after` must not leak into a subnav given none
    content = render_cotton(
        f'<c-subnav :tabs="tabs">{slots}</c-subnav>',
        tabs=TABS,
        before="the page's before",
        after="the page's after",
    )

    assert [
        tuple(part.strip() for part in parts) for parts in AROUND_TABS.findall(content)
    ] == [expected]


def test_nothing_the_subnav_draws_writes_under_its_sync():
    # a write under the nav would join the GETs' queue and be aborted by the next
    content = render_to_string("cotton/subnav.html", {"tabs": TABS})

    assert WRITES.findall(content) == []
