from datetime import date

import pytest

from ....core.tests.utils import MONTH_NAMES
from ...lib.drinks_risk import HEAVY_DAY_STDAV
from ...services.typical_year import (
    EveryYearPooled,
    MonthTotal,
    NoPooledRange,
    PooledRange,
    TypicalYear,
    TypicalYearBuilder,
    TypicalYearProfile,
)
from ..factories import DrinkFactory


def _total(year: int, month: int, stdav: float, drinking_days: int) -> MonthTotal:
    return MonthTotal(year=year, month=month, stdav=stdav, drinking_days=drinking_days)


def _profile(rows=(), today=date(2026, 7, 15)) -> TypicalYearProfile:
    return TypicalYearProfile.pool(rows, today=today)


def _chart(year_rows=(), pooled_rows=(), today=date(2026, 7, 15)):
    return TypicalYearBuilder(
        year=_profile(year_rows, today), pooled=_profile(pooled_rows, today)
    ).chart()


# TypicalYearProfile.pool
def test_pool_is_always_twelve_months_january_first():
    actual = _profile([_total(2020, 5, 10, 1)])

    assert [point.month for point in actual.points] == list(range(1, 13))


def test_pool_two_years_of_identical_shape_pool_to_that_shape():
    one_year = _profile([_total(2020, 1, 40, 4)])
    two_years = _profile([_total(2020, 1, 40, 4), _total(2021, 1, 40, 4)])

    assert (
        two_years.points[0].drinking_day_share == one_year.points[0].drinking_day_share
    )
    assert two_years.points[0].intensity == one_year.points[0].intensity


@pytest.mark.parametrize(
    "rows, month, expected",
    [
        pytest.param(
            [_total(2020, 1, 40, 4), _total(2021, 1, 20, 2)],
            1,
            (60.0, 6, 62, 0.0968, 10.0),  # two Januaries
            id="both_halves_of_a_month",
        ),
        # 2021 was logged, so its empty January is a January the user did not drink
        # in — not a January that is missing from the denominator
        pytest.param(
            [_total(2020, 1, 20, 2), _total(2020, 2, 20, 2), _total(2021, 2, 20, 2)],
            1,
            (20.0, 2, 62, 0.0323, 10.0),
            id="a_month_absent_from_one_year",
        ),
        pytest.param(
            [_total(2020, 1, 20, 2), _total(2020, 2, 20, 2), _total(2021, 2, 20, 2)],
            2,
            (40.0, 4, 57, 0.0702, 10.0),  # 29 in 2020, 28 in 2021
            id="a_month_in_both_years",
        ),
        # the pooled range may span a year the user never logged; counting its days
        # as dry would push every rate down for a year nobody was recording
        pytest.param(
            [_total(2020, 1, 20, 2), _total(2022, 1, 20, 2)],
            1,
            (40.0, 4, 62, 0.0645, 10.0),
            id="a_year_with_no_records_adds_no_days",
        ),
        pytest.param(
            [_total(2026, 7, 30, 3)],
            7,
            (30.0, 3, 15, 0.2, 10.0),
            id="the_running_month_stops_at_today",
        ),
        pytest.param(
            [_total(2026, 7, 30, 3)],
            8,
            (0.0, 0, 0, 0.0, 0.0),
            id="a_month_past_today_has_no_days",
        ),
        pytest.param(
            [_total(2025, 7, 30, 3), _total(2026, 7, 30, 3)],
            7,
            (60.0, 6, 46, 0.1304, 10.0),  # all of 2025-07, half of 2026-07
            id="a_finished_year_beside_the_running_one",
        ),
        pytest.param(
            [_total(2020, 1, 40, 4)],
            2,
            (0.0, 0, 29, 0.0, 0.0),  # zero, not a division error
            id="a_month_with_no_records",
        ),
        pytest.param([], 1, (0.0, 0, 0, 0.0, 0.0), id="no_rows"),
    ],
)
def test_pool_sums_each_month_over_the_days_its_years_reached(rows, month, expected):
    point = _profile(rows).points[month - 1]

    assert (
        point.stdav,
        point.drinking_days,
        point.calendar_days,
        round(point.drinking_day_share, 4),
        point.intensity,
    ) == expected


def test_pool_leaves_a_coming_year_out():
    rows = [_total(2025, 7, 30, 3), _total(2026, 7, 30, 3)]

    actual = _profile([*rows, _total(2027, 7, 30, 3)], today=date(2026, 7, 15))

    assert actual.points == _profile(rows, today=date(2026, 7, 15)).points


@pytest.mark.parametrize(
    "rows, pooled_range, has_data",
    [
        pytest.param(
            [_total(2020, 1, 10, 1), _total(2015, 5, 10, 1), _total(2025, 9, 10, 1)],
            PooledRange(2015, 2025),
            True,
            id="years_with_records",
        ),
        pytest.param([], NoPooledRange(), False, id="no_rows"),
    ],
)
def test_pool_range_is_the_years_with_records_or_none(rows, pooled_range, has_data):
    actual = _profile(rows)

    assert (actual.pooled_range, actual.has_data) == (pooled_range, has_data)


# TypicalYearBuilder.chart
def test_chart_categories_are_the_month_names_january_first():
    actual = _chart()

    assert actual.categories == MONTH_NAMES


def test_chart_intensity_keeps_one_decimal():
    # 33.7 Std Av over 3 drinking days is 11.2333: a Std Av rounded to whole is
    # destroyed
    actual = _chart(year_rows=[_total(2020, 8, 33.7, 3)])

    assert actual.year.intensity == [0.0] * 7 + [11.2] + [0.0] * 4


@pytest.mark.parametrize(
    "year, share, intensity",
    [
        # Stops at July: August has not come. June, lived through dry, is a zero,
        # not a gap; July is 3 of its 15 reached days in percent: 20.0, not 0.2
        pytest.param(2026, [0.0] * 6 + [20.0], [0.0] * 6 + [10.0], id="running_year"),
        pytest.param(
            2025,
            [0.0] * 6 + [9.7] + [0.0] * 5,
            [0.0] * 6 + [10.0] + [0.0] * 5,
            id="finished_year",
        ),
    ],
)
def test_chart_plots_each_month_a_year_has_reached(year, share, intensity):
    actual = _chart(year_rows=[_total(year, 7, 30, 3)], today=date(2026, 7, 15))

    assert (actual.year.drinking_day_share, actual.year.intensity) == (
        share,
        intensity,
    )


@pytest.mark.parametrize(
    "year_rows, pooled_rows, year_label, pooled_label",
    [
        # the legend names each layer, because the chart plots two spans and
        # neither may be read as the other
        pytest.param(
            [],
            [_total(2015, 1, 10, 1), _total(2025, 1, 10, 1)],
            "",
            "Apjungti 2015–2025 m.",
            id="pooled_span",
        ),
        pytest.param(
            [_total(2025, 1, 10, 1)],
            [_total(2025, 1, 10, 1)],
            "2025",
            "2025",
            id="one_year_alone",
        ),
    ],
)
def test_chart_labels_each_layer_with_the_span_it_drew(
    year_rows, pooled_rows, year_label, pooled_label
):
    actual = _chart(year_rows=year_rows, pooled_rows=pooled_rows)

    assert actual.year.label == year_label
    assert actual.pooled.label == pooled_label


@pytest.mark.parametrize(
    "year_rows, pooled_rows, drawn",
    [
        pytest.param(
            [_total(2025, 1, 10, 1)],
            [_total(2015, 1, 10, 1), _total(2025, 1, 10, 1)],
            ("pooled", "year"),
            id="pooled_behind_the_year",
        ),
        pytest.param([_total(2025, 1, 10, 1)], [], ("year",), id="year_alone"),
        pytest.param(
            [],
            [_total(2015, 1, 10, 1), _total(2025, 1, 10, 1)],
            ("pooled",),
            id="pooled_alone",
        ),
        pytest.param([], [], (), id="nothing"),
    ],
)
def test_chart_draws_the_layers_that_have_data_back_to_front(
    year_rows, pooled_rows, drawn
):
    actual = _chart(year_rows=year_rows, pooled_rows=pooled_rows)
    layers = {"pooled": actual.pooled, "year": actual.year}

    assert actual.layers == [layers[name] for name in drawn]
    assert actual.has_data is bool(drawn)


def test_chart_as_dict_is_what_the_chart_draws():
    # no python-only pooled range; the intensity axis is Std Av whatever the
    # drink-type dropdown says
    actual = _chart(
        year_rows=[_total(2025, 1, 10, 1)],
        pooled_rows=[_total(2015, 1, 10, 1), _total(2025, 1, 10, 1)],
    ).as_dict

    assert actual == {
        "categories": MONTH_NAMES,
        "heavy_threshold": HEAVY_DAY_STDAV,
        "text": {
            "share": "Vartojimo dienų dalis",
            "share_unit": "%",
            "intensity": "Vienai vartojimo dienai",
            "intensity_unit": "Std Av",
            "threshold_label": "Rizikingo vartojimo diena",
        },
        "layers": [
            {
                "drinking_day_share": [3.2] + [0.0] * 11,
                "intensity": [10.0] + [0.0] * 11,
                "label": "Apjungti 2015–2025 m.",
            },
            {
                "drinking_day_share": [3.2] + [0.0] * 11,
                "intensity": [10.0] + [0.0] * 11,
                "label": "2025",
            },
        ],
    }


# PooledRange.resolve
@pytest.mark.parametrize(
    "qty, expected",
    [
        pytest.param(0, EveryYearPooled(), id="zero_pools_every_year_on_record"),
        pytest.param(
            3, PooledRange(2023, 2025), id="a_count_ends_the_range_on_the_header_year"
        ),
        pytest.param(1, PooledRange(2025, 2025), id="one_pools_the_header_year_alone"),
    ],
)
def test_resolve_turns_a_count_into_the_years_to_pool(qty, expected):
    actual = PooledRange.resolve(2025, qty)

    assert actual == expected


# TypicalYear.build
@pytest.mark.django_db
@pytest.mark.parametrize(
    "header_year",
    [
        pytest.param(2025, id="after_an_earlier_year"),
        pytest.param(2015, id="before_a_later_year"),
    ],
)
def test_build_draws_the_header_year_alone_until_a_range_is_asked_for(
    main_user, header_year
):
    DrinkFactory(date=date(2015, 1, 5), stdav=5)
    DrinkFactory(date=date(2025, 1, 5), stdav=5)

    actual = TypicalYear.build(main_user, header_year, date(2026, 7, 15))

    assert actual.year.label == str(header_year)
    # one January, the header year's, not the two the records span: 1 of 31 days
    assert actual.year.drinking_day_share[0] == 3.2
    assert not actual.pooled.has_data
    assert actual.pooled_range == NoPooledRange()
    assert actual.layers == [actual.year]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "drink_years, pooled, year_from, year_to",
    [
        pytest.param(
            [2015, 2025], EveryYearPooled(), 2015, 2025, id="every_year_on_record"
        ),
        # two Januaries pooled, not three
        pytest.param(
            [2015, 2020, 2025], PooledRange(2020, 2025), 2020, 2025, id="selected_years"
        ),
    ],
)
def test_build_pools_the_years_the_range_asks_for(
    main_user, drink_years, pooled, year_from, year_to
):
    for year in drink_years:
        DrinkFactory(date=date(year, 1, 5), stdav=5)

    actual = TypicalYear.build(main_user, 2025, date(2026, 7, 15), pooled)

    assert actual.pooled_range == PooledRange(year_from, year_to)
    # 2 of 62 days
    assert actual.pooled.drinking_day_share[0] == 3.2


@pytest.mark.django_db
def test_build_counts_drinking_days_not_rows(main_user):
    DrinkFactory(date=date(2020, 1, 5), stdav=5)
    DrinkFactory(date=date(2020, 1, 5), stdav=5)

    actual = TypicalYear.build(main_user, 2020, date(2026, 7, 15))

    # 1 of 31 days
    assert actual.year.drinking_day_share[0] == 3.2
    assert actual.year.intensity[0] == 10.0


@pytest.mark.django_db
@pytest.mark.parametrize("years", [2, 6])
@pytest.mark.parametrize(
    "pooled, queries",
    [
        pytest.param(NoPooledRange(), 1, id="nothing_pooled"),
        pytest.param(EveryYearPooled(), 2, id="every_year_pooled"),
    ],
)
def test_build_costs_one_query_per_layer_however_many_years(
    main_user, pooled, queries, years, django_assert_num_queries
):
    for year in range(2020, 2020 + years):
        DrinkFactory(date=date(year, 3, 5), stdav=5)

    with django_assert_num_queries(queries):
        TypicalYear.build(main_user, 2020, date(2026, 7, 15), pooled)


@pytest.mark.django_db
@pytest.mark.parametrize("drink_type", ["beer", "wine", "vodka", "stdav"])
def test_build_is_the_same_chart_under_every_drink_type(drink_type, main_user):
    # both series are unit-free or Std Av, so the drink-type dropdown must not
    # reach this chart at all
    main_user.drink_type = drink_type
    DrinkFactory(date=date(2020, 8, 5), stdav=11.2)

    actual = TypicalYear.build(main_user, 2020, date(2026, 7, 15))

    assert actual.year.intensity[7] == 11.2
    # 1 of 31 days
    assert actual.year.drinking_day_share[7] == 3.2


@pytest.mark.django_db
@pytest.mark.parametrize(
    "pooled, layer",
    [
        pytest.param(NoPooledRange(), lambda chart: chart.year, id="header_year"),
        pytest.param(
            EveryYearPooled(), lambda chart: chart.pooled, id="every_year_pooled"
        ),
    ],
)
def test_build_stops_the_running_year_at_today(main_user, pooled, layer):
    DrinkFactory(date=date(2026, 7, 5), stdav=5)

    actual = TypicalYear.build(main_user, 2026, date(2026, 7, 15), pooled)

    # 1 of the 15 days July has reached
    assert layer(actual).drinking_day_share == [0.0] * 6 + [6.7]
