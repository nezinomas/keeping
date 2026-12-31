from datetime import date, timedelta

import pytest
from django.utils import translation

from ...lib.calendar_grid import CalendarGrid
from ...lib.day_stats import NoPastRecord, PastRecord
from ...lib.year_boundary import YearBoundary

THRESHOLDS = (2.0, 4.0, 6.0)


def test_build_empty_returns_full_year():
    today = date(1999, 6, 15)
    grid = CalendarGrid.build(
        YearBoundary(1999, today), daily_data=[], earlier=NoPastRecord()
    )
    year = [date(1999, 1, 1) + timedelta(days=n) for n in range(365)]
    cells = [((m.number, d.day), d) for m in grid.months for d in m.days]

    assert (
        [(day, d.level) for day, d in cells],
        [(day, d.label) for day, d in cells if d.is_future],
        grid.months[5].days[14].label,
    ) == (
        [((day.month, day.day), 0) for day in year],
        [((day.month, day.day), "") for day in year if day >= date(1999, 6, 16)],
        "1999-06-15\nTarpas: 0d.",
    )


def test_build_month_metadata():
    grid = CalendarGrid.build(YearBoundary(1999, date(1999, 12, 31)), daily_data=[])

    assert [
        (m.number, m.name, len(m.days), m.leading_blanks) for m in grid.months[:2]
    ] == [
        (1, "Sausis", 31, 4),  # 1999-01-01 is a Friday
        (2, "Vasaris", 28, 0),  # 1999-02-01 is a Monday
    ]


@pytest.mark.parametrize(
    "daily, kwargs, levels",
    [
        pytest.param(
            [
                {"date": date(1999, 1, 1), "stdav": 1.0, "qty": 0.4},
                {"date": date(1999, 1, 2), "stdav": 2.0, "qty": 0.8},
                {"date": date(1999, 1, 3), "stdav": 4.0, "qty": 1.6},
                {"date": date(1999, 1, 4), "stdav": 6.0, "qty": 2.4},
                {"date": date(1999, 1, 5), "stdav": 0.0, "qty": 0.0},
            ],
            {"thresholds": THRESHOLDS, "value_key": "stdav"},
            [1, 2, 3, 4, 0],
            id="every_threshold_on_the_value_key",
        ),
        pytest.param(
            [
                {"date": date(1999, 1, 1), "qty": 0.1},
                {"date": date(1999, 1, 2), "qty": 99.0},
                {"date": date(1999, 1, 3), "qty": 0.0},
            ],
            {},
            [1, 1, 0],
            id="without_thresholds_a_value_is_one_level",
        ),
    ],
)
def test_a_days_level_counts_the_thresholds_its_value_reaches(daily, kwargs, levels):
    days = (
        CalendarGrid.build(
            YearBoundary(1999, date(1999, 12, 31)), daily_data=daily, **kwargs
        )
        .months[0]
        .days
    )

    assert [d.level for d in days[: len(levels)]] == levels


@pytest.mark.parametrize(
    "earlier, day, gap, label",
    [
        pytest.param(
            NoPastRecord(), 0, 0, "1999-01-01\nKiekis: 0,4\nTarpas: 0d.", id="first"
        ),
        pytest.param(
            NoPastRecord(),
            3,
            3,
            "1999-01-04\nKiekis: 0,8\nTarpas: 3d.",
            id="the_record_before",
        ),
        pytest.param(
            PastRecord(date(1998, 12, 27)),
            0,
            5,
            "1999-01-01\nKiekis: 0,4\nTarpas: 5d.",
            id="an_earlier_record",
        ),
    ],
)
def test_a_recorded_day_shows_its_quantity_and_the_gap_since_the_record_before(
    earlier, day, gap, label
):
    daily = [
        {"date": date(1999, 1, 1), "stdav": 1.0, "qty": 0.4},
        {"date": date(1999, 1, 4), "stdav": 2.0, "qty": 0.8},
    ]
    days = (
        CalendarGrid.build(
            YearBoundary(1999, date(1999, 12, 31)),
            daily_data=daily,
            earlier=earlier,
            value_key="stdav",
        )
        .months[0]
        .days
    )

    assert (days[day].gap, days[day].label) == (gap, label)


@pytest.mark.parametrize(
    "today, daily, earlier, month, day, gap, label",
    [
        pytest.param(
            date(1999, 6, 15),
            [{"date": date(1999, 6, 5), "stdav": 1.0, "qty": 0.5}],
            NoPastRecord(),
            5,
            14,
            10,
            "1999-06-15\nTarpas: 10d.",
            id="without_record",
        ),
        pytest.param(
            date(1999, 1, 10),
            [],
            PastRecord(date(1998, 12, 1)),
            0,
            9,
            40,
            "1999-01-10\nTarpas: 40d.",
            id="earlier_record",
        ),
        pytest.param(
            date(1999, 1, 10),
            [{"date": date(1999, 3, 1), "stdav": 1.0, "qty": 0.5}],
            PastRecord(date(1998, 12, 1)),
            0,
            9,
            40,
            "1999-01-10\nTarpas: 40d.",
            id="only_future_records",
        ),
        pytest.param(
            date(1999, 1, 10),
            [],
            NoPastRecord(),
            0,
            9,
            0,
            "1999-01-10\nTarpas: 0d.",
            id="no_record_anywhere",
        ),
    ],
)
def test_build_today_shows_its_date_and_the_gap_since_the_last_record(
    today, daily, earlier, month, day, gap, label
):
    grid = CalendarGrid.build(
        YearBoundary(1999, today), daily_data=daily, earlier=earlier
    )

    today_day = grid.months[month].days[day]
    assert today_day.is_today is True
    assert today_day.level == 0
    assert today_day.gap == gap
    assert today_day.label == label


@pytest.mark.parametrize(
    "empty_title, expect",
    [
        pytest.param("No drink", "1999-01-01\nNo drink", id="with_a_word_for_empty"),
        pytest.param("", "1999-01-01", id="date_alone"),
    ],
)
def test_a_dry_day_is_labelled_rather_than_left_blank(empty_title, expect):
    grid = CalendarGrid.build(
        YearBoundary(1999, date(1999, 12, 31)), daily_data=[], empty_title=empty_title
    )

    assert grid.months[0].days[0].label == expect


def test_a_days_speech_is_its_label_on_one_line():
    daily = [{"date": date(1999, 1, 1), "stdav": 1.0, "qty": 0.4}]
    grid = CalendarGrid.build(YearBoundary(1999, date(1999, 12, 31)), daily_data=daily)

    assert grid.months[0].days[0].speech == "1999-01-01, Kiekis: 0,4, Tarpas: 0d."


@pytest.mark.parametrize(
    "thresholds, expect",
    [
        pytest.param(
            THRESHOLDS,
            ("0", "<2", "2-4", "4-6", "≥6"),
            id="every_level",
        ),
        pytest.param((), ("0", "≥1"), id="without_thresholds"),
    ],
)
def test_legend_bounds_follow_the_thresholds(thresholds, expect):
    grid = CalendarGrid.build(
        YearBoundary(1999, date(1999, 12, 31)), daily_data=[], thresholds=thresholds
    )

    assert grid.legend.bounds == expect


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"low_title": "nothing", "high_title": "plenty"}, id="end_words"),
        pytest.param({"unit": "Std Av"}, id="unit"),
    ],
)
def test_legend_carries_what_it_is_handed(kwargs):
    grid = CalendarGrid.build(
        YearBoundary(1999, date(1999, 12, 31)), daily_data=[], **kwargs
    )

    assert {name: getattr(grid.legend, name) for name in kwargs} == kwargs


def test_a_finished_year_has_no_future_days():
    grid = CalendarGrid.build(YearBoundary(1998, date(1999, 6, 15)), daily_data=[])

    assert all(not d.is_future for m in grid.months for d in m.days)


def test_a_coming_years_days_are_future_and_carry_no_dry_day_label():
    grid = CalendarGrid.build(
        YearBoundary(2000, date(1999, 6, 15)), daily_data=[], empty_title="No drink"
    )

    assert {(d.is_future, d.label) for m in grid.months for d in m.days} == {(True, "")}


@pytest.mark.parametrize(
    "language, kwargs, expect",
    [
        pytest.param("lt", {"quantity_title": "Count"}, "Count: 5,0", id="custom"),
        pytest.param("lt", {}, "Kiekis: 5,0", id="default_lithuanian"),
        pytest.param("en", {}, "Quantity: 5.0", id="default_english"),
    ],
)
def test_the_quantity_title_is_the_one_handed_or_the_active_languages(
    language, kwargs, expect
):
    daily = [{"date": date(1999, 1, 1), "qty": 5.0}]
    boundary = YearBoundary(1999, date(1999, 12, 31))

    with translation.override(language):
        label = CalendarGrid.build(boundary, daily, **kwargs).months[0].days[0].label

    assert expect in label


@pytest.mark.parametrize(
    "language, qty, line",
    [
        pytest.param("lt", 1200.5, "Kiekis: 1.200,5", id="lithuanian_thousands"),
        pytest.param("en", 1200.5, "Quantity: 1,200.5", id="english_thousands"),
        pytest.param("lt", 0.05, "Kiekis: 0,1", id="rounded_not_cut"),
    ],
)
def test_a_days_quantity_is_a_tenth_written_in_the_active_language(language, qty, line):
    daily = [{"date": date(1999, 1, 1), "qty": qty}]
    boundary = YearBoundary(1999, date(1999, 12, 31))

    with translation.override(language):
        label = CalendarGrid.build(boundary, daily).months[0].days[0].label

    assert label.split("\n")[1] == line
