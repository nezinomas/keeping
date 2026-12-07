from django import template
from django.template.defaultfilters import floatformat

from ..lib.money_cells import (
    CELL_PLACES,
    GAIN,
    LOSS,
    NOTHING,
    PERCENT_PLACES,
    percent,
    rounds_to_zero,
)

register = template.Library()


def _figure(value):
    """The figure a cell draws: a number as it is, no value as 0, and text read as a
    number, which raises when the text is no number."""
    if isinstance(value, str) and value:
        return float(value.replace(",", "."))

    return value or 0.0


def _state(value, places: str) -> str:
    """The state "empty" for a figure that reads 0 at `places`."""
    state = ""
    if rounds_to_zero(_figure(value), places):
        state = "empty"

    return state


@register.filter
def cellformat(value, mark: str = NOTHING):
    """A figure that reads 0 draws `mark`: the empty mark, or a legacy page's "-"."""
    figure = _figure(value)
    if rounds_to_zero(figure, CELL_PLACES):
        return mark

    return floatformat(figure, CELL_PLACES)


@register.filter
def cell_state(value):
    """The state "empty" for a figure `cellformat` draws as the empty mark."""
    return _state(value, CELL_PLACES)


@register.filter
def percentformat(value):
    """A percent as `money_cells.percent` draws it; one that reads 0 draws the empty
    mark."""
    figure = _figure(value)
    if rounds_to_zero(figure, PERCENT_PLACES):
        return NOTHING

    return percent(figure)


@register.filter
def percent_state(value):
    """The state "empty" for a percent `percentformat` draws as the empty mark."""
    return _state(value, PERCENT_PLACES)


@register.filter
def tenthsformat(value):
    """A figure that is no money (No incomes' months) in one decimal; one that reads 0
    draws the empty mark."""
    figure = _figure(value)
    if rounds_to_zero(figure, PERCENT_PLACES):
        return NOTHING

    return floatformat(figure, PERCENT_PLACES)


@register.filter
def tenths_state(value):
    """The state "empty" for a figure `tenthsformat` draws as the empty mark."""
    return _state(value, PERCENT_PLACES)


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
    """A figure's `data-sign`: none for a zero or no value; text that is no number
    raises, as `cellformat` does."""
    figure = _figure(value)
    if figure == 0:
        return ""

    state = GAIN
    if figure < 0:
        state = LOSS

    return state
