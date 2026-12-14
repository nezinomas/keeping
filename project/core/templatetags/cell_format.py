from collections.abc import Callable

from django import template
from django.template.defaultfilters import floatformat

from ..lib.money_cells import (
    CELL_PLACES,
    GAIN,
    LOSS,
    NOTHING,
    PERCENT_PLACES,
    TENTH_PLACES,
    percent,
    rounds_to_zero,
)

register = template.Library()

# the places a figure that is no money is drawn at, by the name its cell gives: a
# table's two decimals when it names none (Drinks' servings)
NUMBER_PLACES = {"": CELL_PLACES, "whole": "0g", "tenths": TENTH_PLACES}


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


def _figure_text(
    value, places: str, draw: Callable[[float], str], mark: str = NOTHING
) -> str:
    """The figure as `draw` draws it; one that reads 0 at `places` draws `mark`."""
    figure = _figure(value)
    if rounds_to_zero(figure, places):
        return mark

    return draw(figure)


def _cell_text(value, places: str, mark: str = NOTHING) -> str:
    """The figure at `places`; one that reads 0 there draws `mark`."""
    return _figure_text(value, places, lambda figure: floatformat(figure, places), mark)


@register.filter
def cellformat(value, mark: str = NOTHING):
    """A figure that reads 0 draws `mark`: the empty mark, or a legacy page's "-"."""
    return _cell_text(value, CELL_PLACES, mark)


@register.filter
def cell_state(value):
    """The state "empty" for a figure `cellformat` draws as the empty mark."""
    return _state(value, CELL_PLACES)


@register.filter
def percentformat(value):
    """A percent as `money_cells.percent` draws it; one that reads 0 draws the empty
    mark."""
    return _figure_text(value, PERCENT_PLACES, percent)


@register.filter
def percent_state(value):
    """The state "empty" for a percent `percentformat` draws as the empty mark."""
    return _state(value, PERCENT_PLACES)


@register.filter
def numberformat(value, places: str = ""):
    """A figure that is no money (servings, a quantity, No incomes' months) at the
    places `NUMBER_PLACES` names; one that reads 0 draws the empty mark."""
    return _cell_text(value, NUMBER_PLACES[places])


@register.filter
def number_state(value, places: str = ""):
    """The state "empty" for a figure `numberformat` draws as the empty mark."""
    return _state(value, NUMBER_PLACES[places])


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
