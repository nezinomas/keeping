import re

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.money_cells import NOTHING, PER_DAY_PLACES, euros, share


# a money Card's whole euros: half a euro rounds away from zero, and under it reads 0,
# never -0
@pytest.mark.parametrize(
    "cents, figure",
    [
        pytest.param(123_456, "1.235", id="thousands"),
        pytest.param(50, "1", id="half-a-euro"),
        pytest.param(49, "0", id="under-half-a-euro"),
        pytest.param(-50, "-1", id="half-a-euro-loss"),
        pytest.param(-49, "0", id="under-half-a-euro-loss"),
    ],
)
def test_a_money_card_figure_reads_whole_euros(cents, figure):
    assert euros(cents) == figure


@pytest.mark.parametrize(
    "cents, figure",
    [
        pytest.param(123_456, "1.234,6", id="thousands"),
        pytest.param(5000, "50,0", id="whole-euros"),
    ],
)
def test_a_per_day_card_figure_reads_one_decimal(cents, figure):
    assert euros(cents, PER_DAY_PLACES) == figure


# one decimal, thousands by ".", and no -0,0
ONE_DECIMAL_FIGURE = r"-?[1-9]\d{0,2}(?:\.\d{3})*,\d|-?0,[1-9]|0,0"


def _drawn_cents(figure):
    return int(figure.replace(".", "").replace(",", "")) * 10


# -0,0 reads as 0 cents, so only the figure's own shape rules it out
@given(cents=st.integers(min_value=-(10**8), max_value=10**8))
@example(cents=5)
@example(cents=-5)
@example(cents=4)
@example(cents=-4)
def test_a_per_day_card_figure_rounds_half_a_tenth_away_from_zero(cents):
    figure = euros(cents, PER_DAY_PLACES)
    drawn = _drawn_cents(figure)

    gap = abs(drawn - cents)
    assert gap < 5 or (gap == 5 and abs(drawn) > abs(cents))
    assert re.fullmatch(ONE_DECIMAL_FIGURE, figure)


@st.composite
def cents_of_a_total(draw):
    total = draw(st.integers(min_value=0, max_value=10**9))

    return draw(st.integers(min_value=0, max_value=total)), total


@given(cents_of_a_total())
@example((0, 0))
@example((500, 0))
@example((1, 100_000))
@example((499, 100_000))
@example((500, 100_000))
@example((99_499, 100_000))
@example((99_500, 100_000))
@example((99_999, 100_000))
@example((100_000, 100_000))
def test_a_share_rounds_to_nothing_or_the_whole_only_when_it_is(cents_and_total):
    cents, total = cents_and_total
    percent = cents / total * 100 if total else 0.0

    actual = share(cents, total)

    if not cents or not total:
        assert actual == NOTHING
    elif cents == total:
        assert actual == "100%"
    elif percent < 0.5:
        assert actual == "< 1%"
    elif percent >= 99.5:
        assert actual == "> 99%"
    else:
        rounded = int(actual.removesuffix("%"))
        assert 1 <= rounded <= 99
        assert abs(rounded - percent) <= 0.5
