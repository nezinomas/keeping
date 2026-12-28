from dataclasses import replace

from django import template
from django.urls import reverse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from ..add_actions import ADD_ACTIONS, AddAction

register = template.Library()

LAUNCHER_GROUPS = {
    "entry": pgettext_lazy("add group", "Record"),
    "line": _("List line"),
}


@register.simple_tag
def add_action(
    key: str,
    pk: int | str = "",
    *,
    page: bool,
    short: bool = False,
    open_tab: bool = False,
    url: str = "",
) -> AddAction:
    """The row `key` with its url reversed: its own args, the page's object `pk`, then
    its Tab, `TAB` under `open_tab` for the open one's name. `page` is the kind the
    caller draws (a link or a pill), `short` asks for its short word. A `url`
    is refused: the row has its own."""
    action = ADD_ACTIONS[key]
    if url:
        raise ValueError(f"the add-action {key} has its own url: pass no other")

    if action.page and not page:
        raise ValueError(f"the add-action {key} opens a page: draw it as a link")

    if page and not action.page:
        raise ValueError(f"the add-action {key} opens a form: draw it as a pill")

    if short and not action.short:
        raise ValueError(f"the add-action {key} has no short word")

    tab = "TAB" if open_tab else action.tab
    args = [arg for arg in (*action.args, pk, tab) if arg != ""]
    return replace(action, url=reverse(action.url_name, args=args))


@register.simple_tag
def launcher_groups(
    open_tab: bool | str = "",
) -> list[tuple[str, Promise, list[tuple[AddAction, bool]]]]:
    """(key, title, rows) of each group, a row an Add-action and whether it opens for
    the page's open Tab: under `open_tab`, one whose url names a Tab."""
    return [
        (group, title, _launcher_rows(group, bool(open_tab)))
        for group, title in LAUNCHER_GROUPS.items()
    ]


def _launcher_rows(group: str, open_tab: bool) -> list[tuple[AddAction, bool]]:
    rows = []
    for key, action in ADD_ACTIONS.items():
        if action.group != group:
            continue

        on_open_tab = open_tab and action.tab != ""
        rows.append((add_action(key, page=False, open_tab=on_open_tab), on_open_tab))

    return rows
