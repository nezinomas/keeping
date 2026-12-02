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


@pytest.mark.parametrize(
    "cents, total",
    [
        pytest.param(0, 0, id="nothing-of-nothing"),
        pytest.param(500, 0, id="of-nothing"),
        pytest.param(0, 100_000, id="nothing"),
    ],
)
def test_a_share_of_nothing_reads_nothing(cents, total):
    assert share(cents, total) == NOTHING


@pytest.mark.parametrize(
    "cents, drawn",
    [
        pytest.param(499, "< 1%", id="under-half-a-percent"),
        pytest.param(500, "1%", id="half-a-percent"),
        pytest.param(99_499, "99%", id="under-the-whole-cut"),
        pytest.param(99_500, "> 99%", id="the-whole-cut"),
        pytest.param(100_000, "100%", id="the-whole"),
    ],
)
def test_a_share_reads_a_whole_percent(cents, drawn):
    assert share(cents, 100_000) == drawn


# a part strictly between nothing and the whole never reads 0% or 100%
PARTS = {"< 1%", "> 99%", *(f"{n}%" for n in range(1, 100))}


@st.composite
def a_part_of_a_total(draw):
    total = draw(st.integers(min_value=2, max_value=10**9))

    return draw(st.integers(min_value=1, max_value=total - 1)), total


@given(a_part_of_a_total())
@example((1, 100_000))
@example((499, 100_000))
@example((99_500, 100_000))
@example((99_999, 100_000))
def test_a_share_rounds_to_nothing_or_the_whole_only_when_it_is(cents_and_total):
    cents, total = cents_and_total

    assert share(cents, total) in PARTS
