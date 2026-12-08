import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.money_cells import NOTHING
from ...templatetags.cell_format import (
    cell_state,
    cellformat,
    empty_mark_state,
    legacy_cell_state,
    number_state,
    numberformat,
    percentformat,
    sign,
)


@st.composite
def values_and_signs(draw):
    """Below zero is a loss, above it a gain, as a number or its text; a zero, and no
    figure at all, has no sign."""
    if draw(st.booleans()):
        return draw(st.sampled_from([None, ""])), ""

    below = st.integers(max_value=-1) | st.floats(max_value=-1e-9, min_value=-1e12)
    above = st.integers(min_value=1) | st.floats(min_value=1e-9, max_value=1e12)
    number, state = draw(
        st.tuples(below, st.just("loss"))
        | st.tuples(st.sampled_from([0, 0.0]), st.just(""))
        | st.tuples(above, st.just("gain"))
    )

    return draw(st.sampled_from([number, str(number)])), state


@given(values_and_signs())
@example((-12, "loss"))
@example((-12.2, "loss"))
@example(("-12.2", "loss"))
@example((0, ""))
@example(("0.00", ""))
@example((12, "gain"))
@example((12.2, "gain"))
@example(("12.2", "gain"))
@example(("1,5", "gain"))
@example(("", ""))
@example((None, ""))
def test_sign(case):
    value, state = case

    assert sign(value) == state


def lt_money(cents: int) -> str:
    whole, part = divmod(abs(cents), 100)
    minus = "-" * (cents < 0)

    return f"{minus}{whole:,}".replace(",", ".") + f",{part:02d}"


@st.composite
def numbers(draw):
    """A figure in euros near a whole cent, as a number or as its text."""
    cents = draw(st.integers(-2, 2) | st.integers(-(10**11), 10**11))
    noise = draw(st.floats(min_value=-0.4, max_value=0.4))
    number = (cents + noise) / 100
    forms = {
        "float": number,
        "string": repr(number),
        "comma": repr(number).replace(".", ","),
    }
    if cents % 100 == 0:
        forms["int"] = cents // 100

    return forms[draw(st.sampled_from(sorted(forms)))], cents


@st.composite
def cellformat_cases(draw):
    """A figure that reads 0, or no figure, draws the empty mark; any other its cents."""
    if draw(st.booleans()):
        return draw(st.sampled_from([None, ""])), NOTHING

    number, cents = draw(numbers())

    return number, NOTHING if cents == 0 else lt_money(cents)


# a legacy page passes its own "-" for the empty mark
@pytest.mark.parametrize(
    "mark, draw",
    [
        pytest.param(NOTHING, cellformat, id="default"),
        pytest.param("-", lambda value: cellformat(value, "-"), id="legacy"),
    ],
)
@given(cellformat_cases())
@example((0, NOTHING))
@example((0.0, NOTHING))
@example(("0", NOTHING))
@example(("0.0", NOTHING))
@example(("0,0", NOTHING))
@example(("0.00", NOTHING))
@example(("0,00", NOTHING))
@example((-0.0001, NOTHING))
@example(("-0.0001", NOTHING))
@example((0.004, NOTHING))
@example((8.587849652450524e-284, NOTHING))
@example((1, "1,00"))
@example((1.0, "1,00"))
@example(("1.00", "1,00"))
@example(("1,00", "1,00"))
@example((1.0111, "1,01"))
@example((1.049, "1,05"))
@example((-0.5, "-0,50"))
@example(("-0.5", "-0,50"))
@example(("-0,5", "-0,50"))
@example((None, NOTHING))
@example(("", NOTHING))
@example((1000, "1.000,00"))
@example(("1000", "1.000,00"))
def test_cellformat(mark, draw, case):
    value, expect = case

    assert draw(value) == expect.replace(NOTHING, mark)


@pytest.mark.parametrize("read", [cellformat, cell_state, sign])
@pytest.mark.parametrize("value", ["xx", "None", "1.234,56"])
def test_a_cell_refuses_text_that_is_no_number(read, value):
    with pytest.raises(ValueError, match="could not convert string to float"):
        read(value)


@given(st.sampled_from([None, "", []]).map(lambda v: (v, 0)) | numbers())
@example((None, 0))
@example((0, 0))
@example((0.0, 0))
@example(("", 0))
@example(([], 0))
@example((0.004, 0))
@example((-0.004, 0))
@example((0.005, 1))
@example((1, 100))
@example((-1, -100))
@example((0.5, 50))
def test_cell_state(case):
    """A cell is empty exactly when its figure reads 0 cents, as `cellformat` draws."""
    value, cents = case

    assert (cell_state(value), cellformat(value) == NOTHING) == (
        ("empty", True) if cents == 0 else ("", False)
    )


# a figure that is no money at its places (No incomes' months in one decimal, a
# quantity in whole numbers); one that reads 0 there is the empty mark
@pytest.mark.parametrize(
    "value, places, cell",
    [
        pytest.param(11, "tenths", ("", "11,0"), id="whole"),
        pytest.param(1234.56, "tenths", ("", "1.234,6"), id="grouped"),
        pytest.param(0.05, "tenths", ("", "0,1"), id="half-up"),
        pytest.param(-0.05, "tenths", ("", "-0,1"), id="half-away"),
        pytest.param(0.001, "tenths", ("empty", NOTHING), id="reads-0"),
        pytest.param(1e-253, "tenths", ("empty", NOTHING), id="tiny"),
        pytest.param(0, "tenths", ("empty", NOTHING), id="zero"),
        pytest.param(None, "tenths", ("empty", NOTHING), id="none"),
        pytest.param(1234, "whole", ("", "1.234"), id="whole-grouped"),
        pytest.param(0.4, "whole", ("empty", NOTHING), id="whole-reads-0"),
    ],
)
def test_a_number_draws_at_its_places_and_its_state(value, places, cell):
    assert (number_state(value, places), numberformat(value, places)) == cell


# text Python drew: only the empty mark is an empty cell
@pytest.mark.parametrize(
    "text, state",
    [(NOTHING, "empty"), ("1.000", ""), ("10%", ""), ("1999-01-01", ""), ("-", "")],
)
def test_empty_mark_state_reads_the_empty_mark(text, state):
    assert empty_mark_state(text) == state


# the legacy pages' state reads a value's truth, not the cents it draws
@pytest.mark.parametrize(
    "value, state",
    [(None, "empty"), (0, "empty"), ("", "empty"), (0.004, ""), (-1, "")],
)
def test_legacy_cell_state_reads_a_values_truth(value, state):
    assert legacy_cell_state(value) == state


# one decimal, a tie away from zero, read from the figure's text: 0.35 is stored just
# under the tie, so a read of its binary value would draw 0,3
@pytest.mark.parametrize(
    "figure, drawn",
    [
        pytest.param(12.46, "12,5%", id="rounded"),
        pytest.param(-2.5, "-2,5%", id="a-loss"),
        pytest.param(-0.05, "-0,1%", id="half-away"),
        pytest.param(0.35, "0,4%", id="a-tie-a-float-stores-low"),
        pytest.param(0.04, NOTHING, id="reads-0"),
    ],
)
def test_a_percent_draws_one_decimal_or_the_empty_mark(figure, drawn):
    assert percentformat(figure) == drawn
