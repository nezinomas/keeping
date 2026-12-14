import pytest
from hypothesis import given
from hypothesis import strategies as st

from ...templatetags import math

numbers_strategy = st.one_of(
    st.integers(min_value=0),
    st.floats(min_value=0, allow_nan=False, allow_infinity=False, width=16),
)


@pytest.mark.parametrize(
    "act, operator",
    [
        pytest.param(lambda: math.price("-"), "/", id="price-text"),
        pytest.param(lambda: math.sub(None, 1), "-", id="sub-none-first"),
        pytest.param(lambda: math.sub(1, None), "-", id="sub-none-second"),
    ],
)
def test_a_value_that_is_no_number_raises(act, operator):
    with pytest.raises(
        TypeError, match=rf"unsupported operand type\(s\) for {operator}"
    ):
        act()


@given(st.integers(min_value=1))
def test_price(num):
    assert math.price(num) == num / 100


@given(numbers_strategy, numbers_strategy)
def test_sub_commutative(x, y):
    assert math.sub(x, y) == -(math.sub(y, x))


@pytest.mark.parametrize(
    "a, b, expect",
    [
        pytest.param(10, 3, 7, id="countdown"),
        pytest.param(3, 10, -7, id="below-zero"),
    ],
)
def test_sub_takes_the_second_from_the_first(a, b, expect):
    assert math.sub(a, b) == expect
