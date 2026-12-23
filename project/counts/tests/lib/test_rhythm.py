from datetime import date, timedelta

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....core.lib.year_boundary import YearBoundary
from ...lib.rhythm import EmptyGap, Rhythm

DEC_31 = date(1999, 12, 31)


def _records(*dates, quantity=1.0):
    return [{"date": d, "qty": quantity} for d in dates]


def _rhythm(*dates, year=1999, today=DEC_31):
    return Rhythm(_records(*dates), YearBoundary(year, today))


@pytest.mark.parametrize(
    "second, expected",
    [
        pytest.param(date(1999, 1, 6), 5, id="five_days_apart"),
        pytest.param(date(1999, 1, 2), 1, id="consecutive_days"),
        pytest.param(date(1999, 1, 1), 0, id="one_day"),
    ],
)
def test_two_records_make_one_gap_of_the_days_between_them(second, expected):
    rhythm = _rhythm(date(1999, 1, 1), second)

    assert [gap.days for gap in rhythm.gaps] == [expected]


def test_a_gap_is_bounded_by_the_records_at_its_ends():
    rhythm = _rhythm(date(1999, 1, 1), date(1999, 1, 6))
    gap = rhythm.gaps[0]

    assert gap.dates == (date(1999, 1, 1), date(1999, 1, 6))
    assert gap.label == "1999-01-01 → 1999-01-06"


@pytest.mark.parametrize(
    "dates, gaps, typical",
    [
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 3), date(1999, 1, 13), date(1999, 1, 16)),
            [2, 10, 3],
            3,
            id="an_odd_count_takes_the_middle_gap",
        ),
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 3), date(1999, 1, 13)),
            [2, 10],
            6,
            id="an_even_count_averages_the_middle_pair",
        ),
    ],
)
def test_typical_gap_is_the_median_of_every_gap(dates, gaps, typical):
    rhythm = _rhythm(*dates)

    assert ([gap.days for gap in rhythm.gaps], rhythm.typical_gap.days) == (
        gaps,
        typical,
    )


TYPICAL = pytest.param(lambda rhythm: rhythm.typical_gap, id="typical_gap")
LONGEST = pytest.param(lambda rhythm: rhythm.longest_gap, id="longest_gap")


@pytest.mark.parametrize(
    "figure",
    [
        TYPICAL,
        pytest.param(lambda rhythm: rhythm.year_median_gap, id="year_median_gap"),
        LONGEST,
    ],
)
def test_the_current_gap_enters_no_completed_gap_figure(figure):
    rhythm = _rhythm(date(1999, 1, 1), date(1999, 1, 3), today=DEC_31)

    assert figure(rhythm).days == 2


@pytest.mark.parametrize("figure", [TYPICAL, LONGEST])
@pytest.mark.parametrize(
    "dates",
    [
        pytest.param((date(1999, 1, 1),), id="one_record"),
        pytest.param((), id="no_records"),
    ],
)
def test_a_counter_with_fewer_than_two_records_has_no_gap(dates, figure):
    rhythm = _rhythm(*dates)
    gap = figure(rhythm)

    assert rhythm.gaps == []
    assert isinstance(gap, EmptyGap)
    assert (gap.days, gap.dates, gap.label) == (0, (), "")


YEAR = 2026
JAN_TO_FEB = (date(2026, 1, 10), date(2026, 2, 1), date(2026, 2, 28))
EARLY = (date(2026, 1, 2), date(2026, 1, 10))
NOV_24 = date(2026, 11, 24)
JAN_29, JAN_30 = date(YEAR, 1, 29), date(YEAR, 1, 30)
THIS_YEAR = st.dates(date(YEAR, 1, 1), date(YEAR, 12, 31))
OTHER_YEAR = st.dates(date(YEAR - 6, 1, 1), date(YEAR - 1, 12, 31))
THIS_YEARS_DATES = st.lists(THIS_YEAR, max_size=12)


def _rate(dates, today, year=YEAR):
    return _rhythm(*dates, year=year, today=today).rate


@pytest.mark.parametrize(
    "dates, year, today, expect",
    [
        pytest.param(JAN_TO_FEB, 2026, NOV_24, 3.3, id="day_328_of_2026"),
        pytest.param(EARLY, 2026, JAN_29, 0.0, id="day_29_reads_none"),
        pytest.param(EARLY, 2026, JAN_30, 24.3, id="day_30_reads_the_pace"),
        pytest.param(
            (date(2024, 3, 1), date(2024, 6, 1), date(2024, 9, 1)),
            2024,
            NOV_24,
            3.0,
            id="a_past_leap_year_over_its_366_days",
        ),
        pytest.param(
            (*JAN_TO_FEB, date(2027, 3, 1)), 2027, NOV_24, 0.0, id="a_coming_year"
        ),
    ],
)
def test_rate_reads_the_years_records_over_the_days_it_has_reached(
    dates, year, today, expect
):
    assert round(_rate(dates, today, year), 1) == expect


@given(dates=THIS_YEARS_DATES, extra=THIS_YEAR, today=THIS_YEAR)
@example(dates=JAN_TO_FEB[:2], extra=JAN_TO_FEB[2], today=NOV_24)
def test_one_more_record_this_year_never_lowers_the_rate(dates, extra, today):
    assert _rate([*dates, extra], today) >= _rate(dates, today)


@given(dates=THIS_YEARS_DATES, other=OTHER_YEAR, today=THIS_YEAR)
@example(dates=JAN_TO_FEB, other=date(2025, 12, 31), today=NOV_24)
def test_a_record_of_another_year_never_moves_the_rate(dates, other, today):
    assert _rate([*dates, other], today) == _rate(dates, today)


@given(
    dates=THIS_YEARS_DATES,
    today=st.dates(JAN_30, date(YEAR, 12, 1)),
    more=st.integers(1, 30),
)
@example(dates=EARLY, today=JAN_30, more=1)
# a Record dated after today counts already, so reaching it adds nothing
@example(dates=(date(YEAR, 1, 5), date(YEAR, 3, 2)), today=date(YEAR, 3, 1), more=1)
@example(dates=JAN_TO_FEB, today=JAN_30, more=298)
def test_the_same_records_over_more_days_never_raise_the_rate(dates, today, more):
    later = today + timedelta(days=more)

    assert _rate(dates, later) <= _rate(dates, today)


@pytest.mark.parametrize(
    "dates, expect",
    [
        pytest.param(JAN_TO_FEB, True, id="the_year_holds_records"),
        pytest.param((date(2025, 3, 1),), False, id="the_year_holds_none"),
    ],
)
def test_a_year_without_a_record_has_no_rate(dates, expect):
    assert _rhythm(*dates, year=YEAR, today=NOV_24).has_rate is expect


@given(dates=st.lists(st.dates(date(2025, 1, 1), date(2025, 12, 31)), max_size=12))
@example(dates=(date(2025, 3, 1),))
def test_a_finished_common_year_reads_its_own_records(dates):
    assert _rate(dates, NOV_24, year=2025) == len(dates)


@given(
    dates=st.lists(
        st.dates(date(2024, 1, 1), date(2024, 12, 31)), min_size=1, max_size=12
    )
)
@example(dates=(date(2024, 3, 1),))
def test_a_finished_leap_year_spreads_its_records_over_366_days(dates):
    assert _rate(dates, NOV_24, year=2024) < len(dates)


@given(dates=THIS_YEARS_DATES, today=st.dates(date(YEAR, 1, 1), JAN_29))
@example(dates=EARLY, today=JAN_29)
def test_the_rate_is_zero_under_thirty_days(dates, today):
    assert _rate(dates, today) == 0


@pytest.mark.parametrize(
    "dates, expect",
    [
        pytest.param((date(1999, 1, 1),), 10, id="days_since_the_last_record"),
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 3)),
            8,
            id="after_a_completed_gap_from_the_last_record",
        ),
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 20)),
            10,
            id="a_record_ahead_is_not_the_last",
        ),
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 11)), 0, id="a_record_today_is_the_last"
        ),
        pytest.param((), 0, id="no_records"),
    ],
)
def test_current_gap(dates, expect):
    assert _rhythm(*dates, today=date(1999, 1, 11)).current_gap == expect


def test_the_first_gap_of_a_year_reaches_back_to_the_year_before():
    rhythm = _rhythm(date(1998, 12, 22), date(1999, 1, 1), date(1999, 1, 3))

    assert [gap.days for gap in rhythm.year_gaps] == [10, 2]


@pytest.mark.parametrize(
    "dates",
    [
        pytest.param((date(1999, 5, 1),), id="single_record_in_the_year"),
        pytest.param((date(1998, 1, 1), date(1998, 1, 5)), id="empty_year"),
    ],
)
def test_a_year_without_a_completed_gap_returns_the_empty_variants(dates):
    rhythm = _rhythm(*dates)

    assert rhythm.year_gaps == []
    assert isinstance(rhythm.year_median_gap, EmptyGap)


def test_the_years_median_and_the_typical_gap_read_different_sets():
    rhythm = _rhythm(
        date(1997, 1, 1),
        date(1997, 1, 3),
        date(1997, 1, 5),
        date(1999, 1, 1),
        date(1999, 3, 1),
    )

    assert [gap.days for gap in rhythm.gaps] == [2, 2, 726, 59]
    assert rhythm.year_median_gap.days == 392.5
    assert rhythm.typical_gap.days == 30.5


@pytest.mark.parametrize(
    "dates, expect",
    [
        pytest.param(
            (date(1998, 1, 1), date(1999, 1, 1), date(1999, 6, 1)),
            2,
            id="the_years_own",
        ),
        pytest.param((date(1999, 5, 1),), 1, id="a_single_record"),
        pytest.param((date(1998, 1, 1), date(1998, 1, 5)), 0, id="an_empty_year"),
    ],
)
def test_year_records_counts_the_records_of_the_year_on_view(dates, expect):
    assert _rhythm(*dates).year_records == expect


@pytest.mark.parametrize(
    "dates, days, label",
    [
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 3), date(1999, 5, 1)),
            118,
            "1999-01-03 → 1999-05-01",
            id="within_the_year",
        ),
        pytest.param(
            (date(1997, 1, 1), date(1999, 1, 1), date(1999, 1, 3)),
            730,
            "1997-01-01 → 1999-01-01",
            id="across_the_counters_whole_life",
        ),
        pytest.param(
            (date(1999, 1, 1), date(1999, 1, 3), date(2000, 3, 1)),
            423,
            "1999-01-03 → 2000-03-01",
            id="up_to_a_record_ahead",
        ),
    ],
)
def test_the_longest_gap_names_the_records_at_its_ends(dates, days, label):
    longest = _rhythm(*dates).longest_gap

    assert (longest.days, longest.label) == (days, label)


# the two shapes the bins must serve at once: a repeated length, and a low cluster
SPARSE = [59, 63, 63, 63, 63, 63, 63, 66, 68, 73, 81, 87, 98, 119, 143, 167, 189, 229]
DENSE = [
    4,
    5,
    5,
    6,
    6,
    6,
    7,
    7,
    7,
    8,
    8,
    8,
    9,
    9,
    9,
    10,
    10,
    11,
    11,
    12,
    12,
    13,
    14,
    14,
    17,
    19,
    21,
    26,
    30,
    40,
    58,
]


def _spaced(gaps):
    day = date(1999, 1, 1)
    dates = [day]
    for gap in gaps:
        day += timedelta(days=gap)
        dates.append(day)

    return _rhythm(*dates)


@pytest.mark.parametrize(
    "gaps, bins",
    [
        pytest.param([], [], id="one_record_no_gap"),
        pytest.param([7, 7, 7], [(7, 7, 3)], id="one_length_one_bin"),
        pytest.param([1, 2, 3], [(1, 1, 1), (2, 2, 1), (3, 3, 1)], id="rounded_edges"),
    ],
)
def test_gap_distribution_bins_the_gaps(gaps, bins):
    assert [(x.low, x.high, x.count) for x in _spaced(gaps).gap_distribution] == bins


@pytest.mark.parametrize(
    "gaps, label",
    [
        pytest.param([7, 7, 7], "7", id="one_length_alone"),
        pytest.param(SPARSE, "59–69", id="both_ends"),
    ],
)
def test_a_bin_labels_the_lengths_it_holds(gaps, label):
    assert _spaced(gaps).gap_distribution[0].label == label


def test_every_gap_lands_in_exactly_one_bin():
    bins = _spaced(DENSE).gap_distribution

    assert sum(x.count for x in bins) == len(DENSE)


@pytest.mark.parametrize(
    "gaps, ends",
    [
        pytest.param(DENSE, (4, 58), id="dense"),
    ],
)
def test_the_bins_run_from_the_shortest_gap_to_the_longest(gaps, ends):
    bins = _spaced(gaps).gap_distribution

    assert (bins[0].low, bins[-1].high) == ends


def test_a_sparse_counters_eight_bins_run_from_its_shortest_gap_to_its_longest():
    bins = _spaced(SPARSE).gap_distribution

    assert [(x.low, x.high, x.count) for x in bins] == [
        (59, 69, 9),
        (70, 82, 2),
        (83, 97, 1),
        (98, 115, 1),
        (116, 137, 1),
        (138, 163, 1),
        (164, 193, 2),
        (194, 229, 1),
    ]


def test_a_dense_counters_cluster_does_not_collapse_into_one_bin():
    bins = _spaced(DENSE).gap_distribution

    assert [(x.low, x.high) for x in bins if x.low <= 14] == [
        (4, 5),
        (6, 7),
        (8, 10),
        (11, 14),
    ]
