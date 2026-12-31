import re

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.money_cells import (
    CARD_PLACES,
    NOTHING,
    PER_DAY_PLACES,
    drawn_cents,
    euros,
    share,
)
from ..utils import DAY_FIGURE_CENTS, drawn_euros

# a money Card's figure steps by a euro, a per-day Card's by ten cents
STEP = {CARD_PLACES: 100, PER_DAY_PLACES: 10}


# half a step rounds away from zero, and under it toward zero: 0,50 reads 1, 0,49 reads
# 0, and 0,05 at one decimal reads 0,1
@given(
    cents=st.integers(min_value=-(10**8), max_value=10**8),
    places=st.sampled_from(list(STEP)),
)
@example(cents=50, places=CARD_PLACES)
@example(cents=-50, places=CARD_PLACES)
@example(cents=49, places=CARD_PLACES)
@example(cents=-49, places=CARD_PLACES)
@example(cents=5, places=PER_DAY_PLACES)
@example(cents=-5, places=PER_DAY_PLACES)
@example(cents=4, places=PER_DAY_PLACES)
@example(cents=-4, places=PER_DAY_PLACES)
def test_a_money_card_figure_rounds_half_a_step_away_from_zero(cents, places):
    drawn = drawn_euros(euros(cents, places)) * 100

    gap, half = abs(drawn - cents), STEP[places] / 2
    assert gap < half or (gap == half and abs(drawn) > abs(cents))


# whole euros or one decimal, thousands by ".", and no -0 or -0,0: 1.235, 1.234,6, 50,0
SHAPE = {
    CARD_PLACES: r"-?[1-9]\d{0,2}(?:\.\d{3})*|0",
    PER_DAY_PLACES: r"-?[1-9]\d{0,2}(?:\.\d{3})*,\d|-?0,[1-9]|0,0",
}


# -0 reads as 0 cents, so only the figure's own shape rules it out
@given(
    cents=st.integers(min_value=-(10**8), max_value=10**8),
    places=st.sampled_from(list(SHAPE)),
)
@example(cents=123_456, places=CARD_PLACES)
@example(cents=-49, places=CARD_PLACES)
@example(cents=123_456, places=PER_DAY_PLACES)
@example(cents=5000, places=PER_DAY_PLACES)
@example(cents=-4, places=PER_DAY_PLACES)
def test_a_money_card_figure_reads_its_places_shape(cents, places):
    assert re.fullmatch(SHAPE[places], euros(cents, places))


# no cents, or no total to take them of
@given(
    cents_and_total=st.one_of(
        st.tuples(st.just(0), st.integers(min_value=0, max_value=10**9)),
        st.tuples(st.integers(min_value=0, max_value=10**9), st.just(0)),
    )
)
@example(cents_and_total=(0, 0))
@example(cents_and_total=(500, 0))
@example(cents_and_total=(0, 100_000))
def test_a_share_of_nothing_reads_nothing(cents_and_total):
    assert share(*cents_and_total) == NOTHING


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


@given(
    total=st.integers(min_value=1, max_value=10**9),
    over=st.integers(min_value=1, max_value=10**9),
)
@example(total=100_000, over=1)
@example(total=100_000, over=400)
def test_a_share_over_the_whole_reads_no_number_of_its_own(total, over):
    assert share(total + over, total) == "> 99%"


# from half a percent to under 99,5 %, where a share draws its own number
@given(
    cents_and_total=st.integers(min_value=2, max_value=10**8).flatmap(
        lambda total: st.tuples(
            st.integers(min_value=-(-total // 200), max_value=(199 * total - 1) // 200),
            st.just(total),
        )
    )
)
# halves a float falls a hair short of: divided first, by a hundredth of the total,
# and times a hundred over it
@example(cents_and_total=(2300, 4000))
@example(cents_and_total=(7, 56))
@example(cents_and_total=(145, 232))
# a hair under a half
@example(cents_and_total=(57_499_999, 100_000_000))
# 14,5 %, the half over an even percent
@example(cents_and_total=(1450, 10_000))
def test_a_share_rounds_to_its_nearest_percent_a_half_up(cents_and_total):
    cents, total = cents_and_total

    half_steps_over = 200 * cents - 2 * int(share(cents, total)[:-1]) * total

    assert -total <= half_steps_over < total


@given(cents=DAY_FIGURE_CENTS, places=st.sampled_from([CARD_PLACES, PER_DAY_PLACES]))
@example(cents=50, places=CARD_PLACES)
@example(cents=-50, places=CARD_PLACES)
@example(cents=49, places=CARD_PLACES)
@example(cents=5, places=PER_DAY_PLACES)
@example(cents=-5, places=PER_DAY_PLACES)
@example(cents=4.999, places=PER_DAY_PLACES)
def test_drawn_cents_are_the_figure_euros_draws(cents, places):
    assert drawn_cents(cents, places) == drawn_euros(euros(cents, places)) * 100
