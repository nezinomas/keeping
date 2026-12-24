from datetime import date

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ...lib.drinks_risk import (
    CALENDAR_LEVELS,
    HEAVY_DAY_STDAV,
    MONTHLY_HEAVY_HIGH_RISK,
    MONTHLY_HEAVY_LOW_RISK,
    WEEKLY_HIGH_RISK_STDAV,
    WEEKLY_LOW_RISK_STDAV,
    RiskStats,
    days_outside,
)
from ...lib.drinks_stats import DataRow


def _row(dt: date, stdav: float) -> DataRow:
    return DataRow(date=dt, stdav=stdav, qty=0.0)


def test_thresholds_are_ordered():
    assert 0 < WEEKLY_LOW_RISK_STDAV < WEEKLY_HIGH_RISK_STDAV
    assert 0 < MONTHLY_HEAVY_LOW_RISK < MONTHLY_HEAVY_HIGH_RISK
    assert HEAVY_DAY_STDAV > 0


def test_the_calendars_top_level_starts_at_the_heavy_day_threshold():
    assert CALENDAR_LEVELS[-1] == HEAVY_DAY_STDAV


@pytest.mark.parametrize(
    "year, before, after",
    [
        pytest.param(
            2027,
            ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"],
            ["2028-01-01", "2028-01-02"],
            id="both_ends_cross_new_year",
        ),
        pytest.param(
            2024,
            [],
            ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04", "2025-01-05"],
            id="begins_on_a_monday",
        ),
        pytest.param(
            2023,
            ["2022-12-26", "2022-12-27", "2022-12-28", "2022-12-29", "2022-12-30"]
            + ["2022-12-31"],
            [],
            id="ends_on_a_sunday",
        ),
    ],
)
def test_days_outside_fill_the_years_first_and_last_weeks(year, before, after):
    assert [day.isoformat() for day in days_outside(year)] == before + after


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([], id="an_empty_year"),
        pytest.param([_row(date(1998, 3, 1), 5)], id="a_year_with_drinks"),
    ],
)
def test_current_year_is_the_year_the_caller_views(rows):
    stats = RiskStats(current_daily=rows, year=1998, today=date(1999, 6, 1))

    # Dec 31 1998 is a Thursday, so the year's last week starts on Monday the 28th
    assert (stats.current_year, stats.weekly_series()[-1].label) == (1998, "1998-12-28")


def test_weekly_series_dense_from_first_week_to_current():
    # 2026-01-01 is Thursday -> week starts Mon 2025-12-29
    # 2026-01-15 is Thursday -> week starts Mon 2026-01-12
    series = RiskStats(
        current_daily=[], year=2026, today=date(2026, 1, 15)
    ).weekly_series()

    assert [w.stdav for w in series] == [0.0, 0.0, 0.0]
    assert series[0].label == "2025-12-29"
    assert series[0].end == "2026-01-04"  # Sunday of the first week
    assert series[-1].label == "2026-01-12"
    assert series[-1].end == "2026-01-18"


def test_a_coming_year_has_no_weekly_series_and_no_current_week():
    stats = RiskStats(
        current_daily=[_row(date(2027, 1, 2), 4)], year=2027, today=date(2026, 11, 3)
    )

    assert stats.weekly_series() == []
    assert stats.current_week().has_data is False


def test_weekly_series_sums_records_into_their_week():
    rows = [_row(date(2026, 1, 5), 4), _row(date(2026, 1, 7), 3)]
    series = RiskStats(
        current_daily=rows, year=2026, today=date(2026, 1, 15)
    ).weekly_series()

    totals = {w.label: w.stdav for w in series}
    assert totals["2026-01-05"] == 7.0
    assert totals["2025-12-29"] == 0.0


def test_weekly_series_for_past_year_spans_to_dec_31():
    # viewing 2025 while today is 2026 -> year end is 2025-12-31 (Wed) -> Mon 2025-12-29
    series = RiskStats(
        current_daily=[_row(date(2025, 3, 1), 5)], year=2025, today=date(2026, 6, 15)
    ).weekly_series()

    assert series[0].label == "2024-12-30"
    assert series[-1].label == "2025-12-29"


@given(stdavs=st.lists(st.integers(0, 4000).map(lambda c: c / 100), max_size=1))
@example(stdavs=[])
@example(stdavs=[5])
@example(stdavs=[15])
@example(stdavs=[30])
@example(stdavs=[WEEKLY_LOW_RISK_STDAV])
@example(stdavs=[WEEKLY_HIGH_RISK_STDAV])
# 11.24 shows as 11.2, the low threshold: classified on the shown value, so still low
@example(stdavs=[11.24])
def test_current_week_state_follows_the_thresholds(stdavs):
    shown = round(sum(stdavs), 1)
    state = "low"
    if shown > WEEKLY_LOW_RISK_STDAV:
        state = "medium"
    if shown > WEEKLY_HIGH_RISK_STDAV:
        state = "high"

    rows = [_row(date(2026, 1, 13), stdav) for stdav in stdavs]
    week = RiskStats(
        current_daily=rows, year=2026, today=date(2026, 1, 15)
    ).current_week()

    assert week.stdav == shown
    assert week.state == state
    assert week.label == "2026-01-12"
    assert week.end == "2026-01-18"
    assert week.has_data is True


def test_worst_week_empty_without_data():
    week = RiskStats(current_daily=[], year=2026, today=date(2026, 3, 1)).worst_week()

    assert week.has_data is False
    assert week.state == "empty"
    assert week.stdav == 0.0


# each label is a Monday, each end the Sunday of that week
@pytest.mark.parametrize(
    "rows, expected",
    [
        pytest.param(
            [
                _row(date(2026, 1, 5), 4),
                _row(date(2026, 2, 9), 30),
                _row(date(2026, 2, 16), 5),
            ],
            (30.0, "high", "2026-02-09", "2026-02-15"),
            id="highest",
        ),
        pytest.param(
            [
                _row(date(2026, 2, 9), 0.1),
                _row(date(2026, 2, 10), 0.2),  # 0.1 + 0.2 > 0.3 in floats
                _row(date(2026, 1, 5), 0.3),
            ],
            (0.3, "low", "2026-01-05", "2026-01-11"),
            id="the_earlier_of_two_equal",
        ),
        pytest.param(
            [
                _row(date(2026, 1, 5), 16.15),
                _row(date(2026, 1, 6), 8.45),
                _row(date(2026, 1, 7), 3.45),  # 28.049999999999997 in floats
                _row(date(2026, 2, 9), 28.05),
            ],
            (28.1, "high", "2026-01-05", "2026-01-11"),
            id="two_equal_on_the_edge_of_a_band",
        ),
        pytest.param(
            [_row(date(2026, 1, 5), 30), _row(date(2026, 2, 9), 30.04)],
            (30.0, "high", "2026-02-09", "2026-02-15"),
            id="a_rise_too_small_to_show",
        ),
        pytest.param(
            # 337 ml of beer against 158 ml of wine
            [_row(date(2026, 1, 5), 1.685), _row(date(2026, 2, 9), 158 * 8 / 750)],
            (1.7, "low", "2026-02-09", "2026-02-15"),
            id="a_rise_under_a_hundredth",
        ),
    ],
)
def test_worst_week_picks_highest_week(rows, expected):
    week = RiskStats(current_daily=rows, year=2026, today=date(2026, 3, 1)).worst_week()

    assert (week.stdav, week.state, week.label, week.end) == expected


def test_worst_week_ties_a_week_held_by_december_alone():
    week = RiskStats(
        current_daily=[_row(date(2026, 2, 9), 5)],
        current_outside=[_row(date(2025, 12, 30), 5)],
        year=2026,
        today=date(2026, 3, 1),
    ).worst_week()

    assert (week.stdav, week.label) == (5.0, "2025-12-29")


def test_heavy_days_counts_days_over_threshold():
    rows = [
        _row(date(2026, 1, 1), 7),
        _row(date(2026, 1, 2), 3),
        _row(date(2026, 1, 3), HEAVY_DAY_STDAV),
    ]
    heavy = RiskStats(
        current_daily=rows, year=2026, today=date(2026, 6, 1)
    ).heavy_days()

    assert heavy.current == 1
    assert heavy.has_past is False


@pytest.mark.parametrize(
    "current, past, previous, improving",
    [
        pytest.param(
            [_row(date(2026, 1, 1), 7)],
            [_row(date(2025, 1, 1), 7), _row(date(2025, 2, 1), 8)],
            2,
            True,
            id="improving",
        ),
        pytest.param(
            [_row(date(2026, 1, 1), 7), _row(date(2026, 2, 1), 8)],
            [_row(date(2025, 1, 1), 7)],
            1,
            False,
            id="worsening",
        ),
    ],
)
def test_heavy_days_against_last_year(current, past, previous, improving):
    heavy = RiskStats(
        current_daily=current, past_daily=past, year=2026, today=date(2026, 6, 1)
    ).heavy_days()

    assert heavy.current == len(current)
    assert heavy.previous == previous
    assert heavy.improving is improving
    assert heavy.has_past is True


@pytest.mark.parametrize(
    "today, current, past",
    [
        # today is day-of-year 32; last year's Dec 31 must not count
        pytest.param(
            "2026-02-01",
            [_row(date(2026, 1, 1), 7)],
            [_row(date(2025, 1, 1), 8), _row(date(2025, 12, 31), 9)],
            id="clipped_by_day_of_year",
        ),
        # 2024 was a leap year, so Dec 31 is day 366 there and 365 in 2025 - a
        # naive day-of-year cutoff drops 2024-12-31
        pytest.param(
            "2026-06-01",
            [_row(date(2025, 1, 1), 7)],
            [_row(date(2024, 12, 31), 9)],
            id="dec31_not_dropped_when_past_year_is_leap",
        ),
    ],
)
def test_heavy_days_past_is_clipped_to_the_same_day_of_the_year(today, current, past):
    heavy = RiskStats(
        current_daily=current,
        past_daily=past,
        year=current[0].date.year,
        today=date.fromisoformat(today),
    ).heavy_days()

    assert heavy.previous == 1


@pytest.mark.parametrize(
    "stdav, expected",
    [
        pytest.param(15, 1, id="well_over"),
        pytest.param(11.3, 1, id="just_over_the_guideline"),
        pytest.param(WEEKLY_LOW_RISK_STDAV, 0, id="exactly_the_guideline"),
        pytest.param(11.24, 0, id="rounds_down_to_the_guideline"),
    ],
)
def test_weeks_over_guideline_counts_current_year(stdav, expected):
    rows = [_row(date(2026, 1, 5), stdav)]
    over = RiskStats(
        current_daily=rows, year=2026, today=date(2026, 6, 1)
    ).weeks_over_guideline()

    assert over.current == expected
    assert over.has_past is False


def test_weeks_over_guideline_vs_last_year():
    current = [_row(date(2026, 1, 5), 15)]
    past = [
        _row(date(2025, 1, 6), 15),
        _row(date(2025, 2, 3), 20),
        _row(date(2025, 9, 1), 20),  # after today's month and day, left out
    ]
    over = RiskStats(
        current_daily=current, past_daily=past, year=2026, today=date(2026, 6, 1)
    ).weeks_over_guideline()

    assert over.current == 1
    assert over.previous == 2
    assert over.improving is True


# a week of one total, however its days split it: 28.05 sums to 28.049999999999997,
# 11.25 to 11.250000000000002
@pytest.mark.parametrize(
    "stdavs, read, expected",
    [
        pytest.param(
            [16.15, 8.45, 3.45],
            lambda stats: [(week.stdav, week.state) for week in stats.weekly_series()],
            [(0.0, "low"), (28.1, "high")],
            id="chart",
        ),
        pytest.param(
            [4.95, 0.7, 3.95, 1.65],
            lambda stats: (stats.current_week().stdav, stats.current_week().state),
            (11.2, "low"),
            id="current_week",
        ),
        pytest.param(
            [4.95, 0.7, 3.95, 1.65],
            lambda stats: stats.weeks_over_guideline().current,
            0,
            id="weeks_over_guideline",
        ),
        pytest.param(
            [4.95, 0.7, 3.95, 1.65],
            lambda stats: stats.weeks_over_guideline().previous,
            0,
            id="weeks_over_guideline_last_year",
        ),
    ],
)
def test_a_split_week_reads_its_true_total(stdavs, read, expected):
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5 + i), v) for i, v in enumerate(stdavs)],
        past_daily=[_row(date(2025, 1, 6 + i), v) for i, v in enumerate(stdavs)],
        year=2026,
        today=date(2026, 1, 11),
    )

    assert read(stats) == expected


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(lambda stats: stats.heavy_days().current, 1, id="card"),
        pytest.param(lambda stats: stats.heavy_days().previous, 1, id="last_year"),
        pytest.param(lambda stats: stats.monthly_heavy_days()[:2], [0, 1], id="chart"),
    ],
)
def test_a_day_split_over_drinks_is_heavy_by_its_true_total(read, expected):
    # vodka of 30, 110 and 10 ml is 6.0, summed to 6.000000000000001 in floats
    split = 1.2 + 4.4 + 0.4
    # 415 ml of beer and 368 ml of wine, 6.00033
    over = 2.075 + 368 * 8 / 750
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), split), _row(date(2026, 2, 2), over)],
        past_daily=[_row(date(2025, 1, 6), split), _row(date(2025, 2, 3), over)],
        year=2026,
        today=date(2026, 3, 1),
    )

    assert read(stats) == expected


def test_monthly_heavy_days():
    rows = [
        _row(date(2026, 1, 1), 7),
        _row(date(2026, 1, 2), 8),
        _row(date(2026, 3, 1), 9),
        _row(date(2026, 3, 2), 2),
        _row(date(2026, 6, 1), HEAVY_DAY_STDAV),
    ]
    counts = RiskStats(
        current_daily=rows, year=2026, today=date(2026, 12, 31)
    ).monthly_heavy_days()

    assert counts == [2, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
