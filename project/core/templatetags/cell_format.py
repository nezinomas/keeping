from django import template
from django.template.defaultfilters import floatformat

from ..lib.money_cells import GAIN, LOSS, NOTHING, rounds_to_zero

register = template.Library()


def _figure(value):
    """The figure a cell draws: a number as it is, no value as 0, and text read as a
    number, which raises when the text is no number."""
    if isinstance(value, str) and value:
        return float(value.replace(",", "."))

    return value or 0.0


@register.filter
def cellformat(value, mark: str = NOTHING):
    """A figure that reads 0 draws `mark`: the empty mark, or a legacy page's "-"."""
    figure = _figure(value)
    if rounds_to_zero(figure):
        return mark

    return floatformat(figure, "2g")


@register.filter
def cell_state(value):
    """The state "empty" for a figure `cellformat` draws as the empty mark."""
    state = ""
    if rounds_to_zero(_figure(value)):
        state = "empty"

    return state


@register.simple_tag
def empty_mark():
    """The empty mark, for a cell that knows it has no figure to draw."""
    return NOTHING


@register.filter
def empty_mark_state(text: str):
    """The state "empty" for a cell whose text Python drew as the empty mark."""
    state = ""
    if text == NOTHING:
        state = "empty"

    return state


@register.filter
def legacy_cell_state(value):
    """The legacy Summary pages' state, frozen with their look: any falsy value is
    empty, a figure under half a cent is not."""
    state = ""
    if not value:
        state = "empty"

    return state


@register.filter
def sign(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return ""

    if value == 0:
        return ""

    state = GAIN
    if value < 0:
        state = LOSS

    return state
