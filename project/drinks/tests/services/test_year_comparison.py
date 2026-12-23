from datetime import date

import pytest

from ....core.tests.utils import MONTH_NAMES
from ...services.year_comparison import YearComparison
from ..factories import DrinkFactory

pytestmark = pytest.mark.django_db

TODAY = date(2001, 1, 1)


def test_series_per_year_with_records(main_user):
    DrinkFactory(date=date(1999, 1, 1), stdav=2.5)
    DrinkFactory(date=date(2000, 1, 1), stdav=25)

    actual = YearComparison.build(main_user, [1999, 2000], TODAY)

    assert [s["name"] for s in actual.series] == [1999, 2000]
    assert [[round(figure, 2) for figure in s["data"]] for s in actual.series] == [
        [16.13] + [0.0] * 11,
        [161.29] + [0.0] * 11,
    ]


@pytest.mark.parametrize(
    "drink_type, unit, decimals",
    [
        pytest.param("beer", "ml", 0, id="a_volume"),
        pytest.param("stdav", "Std Av", 1, id="std_av"),
    ],
)
def test_the_chart_is_labelled_in_the_selected_unit(
    main_user, drink_type, unit, decimals
):
    main_user.drink_type = drink_type

    actual = YearComparison.build(main_user, [1999], TODAY)

    assert (actual.unit, actual.decimals) == (unit, decimals)


def test_years_without_records_drop_out(main_user):
    DrinkFactory(date=date(1999, 1, 1), stdav=2.5)

    actual = YearComparison.build(main_user, [1998, 1999, 2000], TODAY)

    assert [s["name"] for s in actual.series] == [1999]


@pytest.mark.parametrize(
    "drinks, has_data",
    [
        pytest.param([], False, id="no_records_at_all"),
        pytest.param([("main", date(1999, 1, 1))], True, id="a_record"),
        pytest.param([("second", date(1999, 1, 1))], False, id="only_the_users_own"),
    ],
)
def test_has_data(main_user, second_user, drinks, has_data):
    owners = {"main": main_user, "second": second_user}
    for owner, day in drinks:
        DrinkFactory(date=day, stdav=2.5, user=owners[owner])

    actual = YearComparison.build(main_user, [1999, 2000], TODAY)

    assert actual.has_data is has_data
    assert (actual.series == []) is (not has_data)


@pytest.mark.parametrize(
    "years, names",
    [
        pytest.param(range(1998, 2001), [1999], id="a_range"),
    ],
)
def test_accepts(main_user, years, names):
    DrinkFactory(date=date(1999, 1, 1), stdav=2.5)

    actual = YearComparison.build(main_user, years, TODAY)

    assert [s["name"] for s in actual.series] == names


# YearComparison.for_pair
@pytest.mark.parametrize(
    "drink_years, names",
    [
        pytest.param([1999, 2000], [1999, 2000], id="both_years_on_record"),
        pytest.param([1999], [], id="missing_one_year"),
        pytest.param([], [], id="missing_both"),
    ],
)
def test_a_pair_is_drawn_whole_or_not_at_all(main_user, drink_years, names):
    for year in drink_years:
        DrinkFactory(date=date(year, 1, 1), stdav=2.5)

    actual = YearComparison.for_pair(main_user, 1999, 2000, TODAY)

    assert [s["name"] for s in actual.series] == names
    assert actual.categories == MONTH_NAMES


# YearComparison.for_recent
@pytest.mark.parametrize(
    "drink_years, qty, names",
    [
        pytest.param(
            [1998, 1999, 2000], 2, [1998, 1999], id="end_with_the_header_year"
        ),
        pytest.param([1998, 1999], 1, [1999], id="one_is_the_header_year_alone"),
        pytest.param([1999], 5, [1999], id="reach_back_as_far_as_the_records"),
        pytest.param([1999], 0, [], id="none_draws_nothing"),
    ],
)
def test_recent_years(main_user, drink_years, qty, names):
    for year in drink_years:
        DrinkFactory(date=date(year, 1, 1), stdav=2.5)

    actual = YearComparison.for_recent(main_user, 1999, qty, TODAY)

    assert [s["name"] for s in actual.series] == names
