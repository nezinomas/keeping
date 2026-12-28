from dataclasses import replace

from django import template
from django.urls import reverse

from ..add_actions import ADD_ACTIONS, AddAction

register = template.Library()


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
