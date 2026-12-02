import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.template.defaultfilters import floatformat

from .convert_price import int_cents_to_float

NOTHING = "–"
# a signed money figure's `data-sign`, which the skin colours
GAIN = "gain"
LOSS = "loss"

_NONZERO_DIGIT = re.compile("[1-9]")

# a money figure's default: whole euros, rounded half away from zero; a Card that
# departs from it names its own places
CARD_PLACES = "0g"
# a per-day money Card's figure in one decimal, rounded half away from zero
PER_DAY_PLACES = "1g"


def euros(cents: float, places: str = CARD_PLACES) -> str:
    """Cents as euros at `places`; 0 stays a figure, where `amount` draws it "–"."""
    return floatformat(int_cents_to_float(cents), places)


def drawn_cents(cents: float, places: str) -> int:
    """The cents of the figure `euros` draws at `places` (`CARD_PLACES` or
    `PER_DAY_PLACES`), rounded as it rounds, so two drawn figures' difference is the
    one a reader works out."""
    step = Decimal(1).scaleb(-int(places.rstrip("g")))
    figure = Decimal(str(int_cents_to_float(cents))).quantize(step, ROUND_HALF_UP)
    return int(figure * 100)


def signed_euros(cents: float, places: str = CARD_PLACES) -> tuple[str, str]:
    """The figure `euros` draws, with the plus it never draws, and its sign; one that
    reads 0 wears neither."""
    figure = euros(cents, places)
    if not _NONZERO_DIGIT.search(figure):
        return figure, ""

    if cents < 0:
        return figure, LOSS

    return f"+{figure}", GAIN


def amount(cents: int, places: str = CARD_PLACES) -> str:
    return euros(cents, places) if cents else NOTHING


def rounds_to_zero(figure: float) -> bool:
    """A figure drawn in two decimals reads 0."""
    return round(figure, 2) == 0


def percent(figure: float) -> str:
    """A percent in one decimal, with its "%"."""
    return f"{floatformat(figure, '1g')}%"


def whole_percent(figure: float) -> str:
    """A percent in whole numbers, half rounded up, with no "%"."""
    return floatformat(figure, "0")


def day(when: date) -> str:
    return f"{when:%Y-%m-%d}"


def share(cents: int, total: int) -> str:
    if not cents or not total:
        return NOTHING

    if cents == total:
        return "100%"

    part = cents / total * 100

    if part < 0.5:
        return "< 1%"

    if part >= 99.5:
        return "> 99%"

    return f"{whole_percent(part)}%"
