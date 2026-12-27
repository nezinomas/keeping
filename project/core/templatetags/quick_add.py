from dataclasses import replace

from django import template
from django.urls import reverse

from ..add_actions import ADD_ACTIONS, AddAction

register = template.Library()


@register.simple_tag
def add_action(
    key: str, *args, page: bool, short: bool = False, url: str = ""
) -> AddAction:
    """The row `key` with its url reversed, `args` after its own; `page` is the kind the
    caller draws (a link or a pill), `short` asks for its short word, `url` is the one
    given beside the key."""
    action = ADD_ACTIONS[key]
    if url:
        raise ValueError(f"the add-action {key} has its own url: pass no other")

    if action.page and not page:
        raise ValueError(f"the add-action {key} opens a page: draw it as a link")

    if page and not action.page:
        raise ValueError(f"the add-action {key} opens a form: draw it as a pill")

    if short and not action.short:
        raise ValueError(f"the add-action {key} has no short word")

    return replace(action, url=reverse(action.url_name, args=(*action.args, *args)))
