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
    listed: bool = False,
    url: str = "",
) -> AddAction:
    """The row `key` with its url reversed: its own args, then the page's object `pk`.
    `page` is the kind the caller draws (a link or a pill), `listed` asks for the
    launcher's word. A `url` is refused: the row has its own."""
    action = ADD_ACTIONS[key]
    if url:
        raise ValueError(f"the add-action {key} has its own url: pass no other")

    if action.page and not page:
        raise ValueError(f"the add-action {key} opens a page: draw it as a link")

    if page and not action.page:
        raise ValueError(f"the add-action {key} opens a form: draw it as a pill")

    if listed and not action.listed:
        raise ValueError(f"the add-action {key} has no listed word")

    args = [arg for arg in (*action.args, pk) if arg != ""]
    return replace(action, url=reverse(action.url_name, args=args))


@register.simple_tag
def launcher_groups() -> list[tuple[str, Promise, list[AddAction]]]:
    """(key, title, rows) of each group, a row an Add-action."""
    return [
        (group, title, _launcher_rows(group))
        for group, title in LAUNCHER_GROUPS.items()
    ]


def _launcher_rows(group: str) -> list[AddAction]:
    return [
        add_action(key, page=False)
        for key, action in ADD_ACTIONS.items()
        if action.group == group
    ]
