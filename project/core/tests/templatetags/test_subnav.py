import re

from django.template.loader import render_to_string

from ...tabs import Tab
from ..utils import hook, hooks_of

TABS = [(Tab("index", "Apžvalga"), "/t/index/"), (Tab("data", "Duomenys"), "/t/")]
BUTTON = re.compile(r"<button\b([^>]*)>\s*([^<]*?)\s*</button>")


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
    tabs = [(Tab("index", "Apžvalga"), "/t/index/"), (Tab("data", "Duomenys"), "/t/")]
    content = render_to_string("cotton/subnav.html", {"tabs": tabs, "active": "data"})

    row = re.search(
        rf'<div\b(?=[^>]*\s{hook("tabs")})(?=[^>]*\srole="tablist")[^>]*>', content
    ).group()
    assert (
        "x-init=\"const open = $el.querySelector('[aria-selected=true]');"
        " $el.scrollLeft = open.offsetLeft - $el.offsetLeft"
        ' - ($el.clientWidth - open.offsetWidth) / 2"'
    ) in row
