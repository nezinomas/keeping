from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.template.defaultfilters import floatformat

from .convert_price import int_cents_to_float

NOTHING = "–"
# a signed money figure's `data-sign`, which the skin colours
GAIN = "gain"
LOSS = "loss"

# a money figure's default: whole euros, rounded half away from zero; a Card that
# departs from it names its own places
CARD_PLACES = "0g"
# a per-day money Card's figure in one decimal, rounded half away from zero
PER_DAY_PLACES = "1g"
# a percent in one decimal, a Card's and a fund's profit's alike (Q44.1)
PERCENT_PLACES = "1g"
# a count that is no money in one decimal, as No incomes' months
TENTH_PLACES = "1g"
# a table's figure in two decimals, money with its cents
CELL_PLACES = "2g"


def euros(cents: float, places: str = CARD_PLACES) -> str:
    """Cents as euros at `places`; 0 stays a figure, where `amount` draws it "–"."""
    return floatformat(rounded(int_cents_to_float(cents), places), places)


def drawn_cents(cents: float, places: str) -> int:
    """The cents of the figure `euros` draws at `places` (`CARD_PLACES` or
    `PER_DAY_PLACES`), rounded as it rounds, so two drawn figures' difference is the
    one a reader works out."""
    return int(rounded(int_cents_to_float(cents), places) * 100)


def rounded(figure: float, places: str) -> Decimal:
    """`figure` rounded to `places` half away from zero, as `floatformat` rounds; a
    float too small for `floatformat` to round is drawn as 0, not as its repr."""
    step = Decimal(1).scaleb(-int(places.rstrip("g")))
    return Decimal(str(figure)).quantize(step, ROUND_HALF_UP)


def signed_euros(cents: float, places: str = CARD_PLACES) -> tuple[str, str]:
    """The figure `euros` draws, with the plus it never draws, and its sign; one that
    reads 0 wears neither."""
    figure = euros(cents, places)
    if rounds_to_zero(int_cents_to_float(cents), places):
        return figure, ""

    if cents < 0:
        return figure, LOSS

    return f"+{figure}", GAIN


def amount(cents: int, places: str = CARD_PLACES) -> str:
    return euros(cents, places) if cents else NOTHING


def rounds_to_zero(figure: float, places: str = CELL_PLACES) -> bool:
    """A figure drawn at `places` reads 0."""
    return not rounded(figure, places)


def percent(figure: float) -> str:
    """A percent in one decimal, with its "%"."""
    return f"{floatformat(rounded(figure, PERCENT_PLACES), PERCENT_PLACES)}%"


def whole_percent(figure: float) -> str:
    """A percent in whole numbers, half rounded up, with no "%"."""
    return floatformat(figure, "0")


def share_percent(part: float) -> str:
    """A part's percent in whole numbers, with no "%": one that is not nothing never
    reads 0, nor one short of the whole 100."""
    if part < 0.5:
        return "< 1"

    if 99.5 <= part < 100:
        return "> 99"

    return whole_percent(part)


def day(when: date) -> str:
    return f"{when:%Y-%m-%d}"


def share(cents: int, total: int) -> str:
    if not cents or not total:
        return NOTHING

    # multiplied first: 2300 / 4000 * 100 falls a hair short of its half
    part = cents * 100 / total

    if part > 100:
        return "> 99%"

    return f"{share_percent(part)}%"
