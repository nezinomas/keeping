import math

from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.span import ALL, FIVE, SPANS, TEN

# how many calendar years up to the running one each Span keeps
REACH = {FIVE: 5, TEN: 10, ALL: math.inf}
YEARS = st.lists(st.integers(1990, 2040), unique=True).map(sorted)


# the years kept are the list's last ones; a kept year up to the running one lies
# inside the Span, a dropped one before it; a year after the running one is kept
@given(span=st.sampled_from(SPANS), years=YEARS, running=st.integers(1990, 2040))
@example(span=FIVE, years=list(range(2019, 2027)), running=2026)
@example(span=TEN, years=list(range(2004, 2027)), running=2026)
# a list starting later is kept whole
@example(span=FIVE, years=[2024, 2025], running=2026)
# a Coming year's rows are kept
@example(span=FIVE, years=[1998, 2000], running=1999)
@example(span=ALL, years=list(range(2004, 2027)), running=2026)
@example(span=TEN, years=[], running=2026)
def test_a_span_keeps_the_years_up_to_its_reach(span, years, running):
    kept = span.cut(years, running)
    dropped = years[: len(years) - len(kept)]

    assert (
        kept == years[len(years) - len(kept) :],
        all(running - year < REACH[span] for year in kept),
        all(running - year >= REACH[span] for year in dropped),
    ) == (True, True, True)
