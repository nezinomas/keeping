from datetime import date
from operator import attrgetter

import pytest

from ....core.lib.day_stats import NoPastRecord, PastRecord
from ...lib.daily_limit import NoDailyLimit
from ...lib.drinks_stats import DataRow
from ...services.consumption_year import ConsumptionYear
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


# a beer is 2.5 Std Av
@pytest.mark.parametrize(
    "read, year, rows",
    [
        pytest.param(
            attrgetter("daily"),
            1999,
            [
                DataRow(date=date(1999, 1, 1), qty=1.0, stdav=2.5),
                DataRow(date=date(1999, 2, 10), qty=0.8, stdav=2.0),
            ],
            id="daily",
        ),
        pytest.param(attrgetter("daily"), 2000, [], id="daily_of_an_empty_year"),
        pytest.param(
            attrgetter("monthly"),
            1999,
            [
                DataRow(date=date(1999, 1, 1), qty=1.0, stdav=2.5),
                DataRow(date=date(1999, 2, 1), qty=0.8, stdav=2.0),
            ],
            id="monthly",
        ),
        pytest.param(attrgetter("monthly"), 2000, [], id="monthly_of_an_empty_year"),
    ],
)
def test_a_year_is_read_as_data_rows(read, year, rows, main_user, _records):
    assert read(ConsumptionYear(main_user, year, TODAY)) == rows


def test_daily_rows_stay_dicts_for_core_modules(main_user, _records):
    actual = ConsumptionYear(main_user, 1999, TODAY).daily_rows

    assert actual == [
        {"date": date(1999, 1, 1), "stdav": 2.5, "qty": 1.0},
        {"date": date(1999, 2, 10), "stdav": 2.0, "qty": 0.8},
    ]


@pytest.mark.parametrize(
    "year, today, drink, rows",
    [
        pytest.param(
            1999, date(1999, 1, 19), date(1999, 1, 19), [date(1999, 1, 19)], id="today"
        ),
        pytest.param(1999, date(1999, 1, 19), date(1999, 1, 20), [], id="tomorrow"),
        pytest.param(
            1999,
            date(2000, 1, 1),
            date(1999, 12, 31),
            [date(1999, 12, 31)],
            id="the_last_day_of_a_finished_year",
        ),
    ],
)
def test_a_drink_counts_from_its_day(year, today, drink, rows, main_user):
    DrinkFactory(date=drink)

    actual = ConsumptionYear(main_user, year, today).daily

    assert [row.date for row in actual] == rows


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
    assert records.previous is records.previous
    assert [row.date for row in records.previous.daily] == [date(1998, 12, 20)]


def test_readers_are_cached(main_user, _records, django_assert_num_queries):
    records = ConsumptionYear(main_user, 1999, TODAY)

    with django_assert_num_queries(1):
        records.daily
        records.daily
        records.daily_rows


@pytest.mark.parametrize("quantity", [0, -1])
def test_a_target_stored_before_the_form_refused_it_is_no_limit(main_user, quantity):
    # Q23.11: the form refuses 0 and less now, but one saved before must not reach
    # DailyLimit
    DrinkTargetFactory(year=1999, quantity=quantity)

    assert ConsumptionYear(main_user, 1999, TODAY).target.limit == NoDailyLimit()
