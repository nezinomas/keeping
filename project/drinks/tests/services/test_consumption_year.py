from datetime import date

import pytest

from ....core.lib.day_stats import NoPastRecord, PastRecord
from ...lib.daily_limit import NoDailyLimit
from ...lib.drinks_stats import DataRow
from ...services.consumption_year import ConsumptionYear
from ...services.model_services import NoDrinkTarget
from ..factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db

TODAY = date(2000, 1, 1)


@pytest.fixture(name="_records")
def fixture_records(second_user):
    DrinkFactory(date=date(1998, 12, 20), stdav=1.0)
    DrinkFactory(date=date(1999, 1, 1), stdav=1.0)
    DrinkFactory(date=date(1999, 1, 1), stdav=1.5)
    DrinkFactory(date=date(1999, 2, 10), stdav=2.0)
    DrinkFactory(date=date(1999, 3, 5), stdav=3.0, user=second_user)


@pytest.mark.parametrize(
    "year, rows",
    [
        pytest.param(
            1999,
            [(DataRow, date(1999, 1, 1), 2.5), (DataRow, date(1999, 2, 10), 2.0)],
            id="a_year_with_records",
        ),
        pytest.param(2000, [], id="an_empty_year"),
    ],
)
def test_daily_returns_data_rows(year, rows, main_user, _records):
    actual = ConsumptionYear(main_user, year, TODAY).daily

    assert [(type(row), row.date, row.stdav) for row in actual] == rows


def test_daily_rows_stay_dicts_for_core_modules(main_user, _records):
    actual = ConsumptionYear(main_user, 1999, TODAY).daily_rows

    assert [type(row) for row in actual] == [dict, dict]
    assert set(actual[0]) == {"date", "stdav", "qty"}


@pytest.mark.parametrize(
    "year, rows",
    [
        pytest.param(1999, [(DataRow, 2.5), (DataRow, 2.0)], id="a_year_with_records"),
        pytest.param(2000, [], id="an_empty_year"),
    ],
)
def test_monthly_returns_data_rows(year, rows, main_user, _records):
    actual = ConsumptionYear(main_user, year, TODAY).monthly

    assert [(type(row), row.stdav) for row in actual] == rows


@pytest.mark.parametrize(
    "year, expect",
    [
        pytest.param(1999, True, id="a_year_with_records"),
        pytest.param(2000, False, id="an_empty_year"),
    ],
)
def test_has_data(year, expect, main_user, _records):
    assert ConsumptionYear(main_user, year, TODAY).has_data is expect


def test_converter_follows_the_users_drink_type(main_user):
    main_user.drink_type = "wine"
    main_user.save()

    actual = ConsumptionYear(main_user, 1999, TODAY).converter

    assert actual.drink_type == "wine"
    assert actual.servings_to_stdav(1) == 8


@pytest.mark.parametrize(
    "year, today, expect",
    [
        pytest.param(
            1999, date(2000, 1, 1), PastRecord(date(1999, 2, 10)), id="record_this_year"
        ),
        pytest.param(
            2000, date(2001, 1, 1), PastRecord(date(1999, 2, 10)), id="one_before"
        ),
        pytest.param(1997, date(2000, 1, 1), NoPastRecord(), id="none_at_all"),
        pytest.param(
            1999,
            date(1999, 1, 5),
            PastRecord(date(1999, 1, 1)),
            id="a_later_drink_is_not_yet_the_latest",
        ),
        pytest.param(
            2001,
            date(1999, 1, 5),
            PastRecord(date(1999, 1, 1)),
            id="a_year_ahead_reads_back_to_today",
        ),
        pytest.param(
            1999, date(1998, 12, 1), NoPastRecord(), id="nothing_on_or_before_today"
        ),
    ],
)
def test_latest(year, today, expect, main_user, _records):
    assert ConsumptionYear(main_user, year, today).latest == expect


@pytest.mark.parametrize(
    "year, expect",
    [
        pytest.param(1999, PastRecord(date(1998, 12, 20)), id="one_before"),
        pytest.param(1998, NoPastRecord(), id="nothing_earlier"),
        pytest.param(2000, PastRecord(date(1999, 2, 10)), id="the_last_of_several"),
    ],
)
def test_earlier(year, expect, main_user, _records):
    assert ConsumptionYear(main_user, year, TODAY).earlier == expect


def test_previous_is_the_year_before(main_user, _records):
    records = ConsumptionYear(main_user, 1999, TODAY)

    assert records.previous.year == 1998
    assert [row.date for row in records.previous.daily] == [date(1998, 12, 20)]


@pytest.mark.parametrize(
    "target_years, has_data, qty",
    [
        pytest.param([1999], True, 500.0, id="set"),
        pytest.param([], False, 0.0, id="none_set"),
    ],
)
def test_target(target_years, has_data, qty, main_user):
    main_user.drink_type = "beer"
    for year in target_years:
        DrinkTargetFactory(year=year, quantity=500, drink_type="beer")

    actual = ConsumptionYear(main_user, 1999, TODAY).target

    assert actual.has_data is has_data
    assert actual.qty == qty
    assert (actual == NoDrinkTarget()) is (not has_data)


def test_readers_are_cached(main_user, _records, django_assert_num_queries):
    records = ConsumptionYear(main_user, 1999, TODAY)

    with django_assert_num_queries(1):
        records.daily
        records.daily
        records.daily_rows


def test_a_target_of_zero_stored_before_the_form_refused_it_is_no_limit(main_user):
    # Q23.11: the form refuses 0 now, but a 0 saved before must not reach DailyLimit
    DrinkTargetFactory(year=1999, quantity=0)

    assert ConsumptionYear(main_user, 1999, TODAY).limit == NoDailyLimit()
