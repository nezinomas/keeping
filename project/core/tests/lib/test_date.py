from datetime import date, datetime, timedelta

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from ...lib import date as lib_date


def test_year_month_list():
    actual = lib_date.year_month_list(1970)

    assert actual == [
        date(1970, 1, 1),
        date(1970, 2, 1),
        date(1970, 3, 1),
        date(1970, 4, 1),
        date(1970, 5, 1),
        date(1970, 6, 1),
        date(1970, 7, 1),
        date(1970, 8, 1),
        date(1970, 9, 1),
        date(1970, 10, 1),
        date(1970, 11, 1),
        date(1970, 12, 1),
    ]


DATES = st.dates(min_value=date(1900, 1, 1), max_value=date(2100, 12, 31))


@given(today=DATES)
@example(date(1970, 1, 11))
def test_current_day_of_todays_month_is_today(today):
    actual = lib_date.current_day(today.year, today.month, today)

    assert actual == today.day


@given(today=DATES, shown=DATES)
@example(date(1970, 1, 11), date(1970, 12, 1))
@example(date(1970, 1, 11), date(2020, 2, 1))
def test_current_day_of_another_month_is_its_last(today, shown):
    assume((shown.year, shown.month) != (today.year, today.month))

    actual = lib_date.current_day(shown.year, shown.month, today)

    assert (date(shown.year, shown.month, actual) + timedelta(days=1)).day == 1


@pytest.mark.parametrize(
    "year, month, expect",
    [(1970, 1, 11), (1970, 12, 31), (2020, 2, 29)],
)
def test_current_day_literals(year, month, expect):
    today = date(1970, 1, 11)

    assert lib_date.current_day(year, month, today) == expect


@pytest.mark.django_db
def test_years_to_date_run_from_the_first_record_to_this_year(main_user):
    main_user.journal.first_record = date(1997, 5, 6)

    actual = lib_date.years_to_date(main_user, date(2001, 1, 1))

    assert actual == [1997, 1998, 1999, 2000, 2001]


def test_monthnames():
    actual = lib_date.monthnames()

    assert actual == [
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "today, expect",
    [
        pytest.param(date(1974, 1, 1), datetime(2003, 1, 1), id="same_day"),
        pytest.param(
            date(2028, 2, 29), datetime(2003, 2, 28), id="leap_day_in_common_year"
        ),
    ],
)
def test_set_year_for_month(main_user, today, expect):
    main_user.year = 2003

    actual = lib_date.set_date_with_user_year(main_user, today)

    assert actual == expect


@pytest.mark.parametrize(
    "today, expect",
    [
        pytest.param(date(2000, 1, 1), (2000, range(1, 367), 1), id="leap_first_day"),
        pytest.param(date(2000, 2, 29), (2000, range(1, 367), 60), id="leap_day"),
        pytest.param(
            date(2000, 12, 31), (2000, range(1, 367), 366), id="leap_last_day"
        ),
        pytest.param(date(1999, 1, 1), (1999, range(1, 366), 1), id="common_first_day"),
        pytest.param(
            date(1999, 12, 31), (1999, range(1, 366), 365), id="common_last_day"
        ),
    ],
)
def test_year_cover_counts_the_days_to_today(today, expect):
    cover = lib_date.year_cover(today)

    assert (cover.year, cover.days, cover.today) == expect


@pytest.mark.parametrize(
    "today, months, expect",
    [
        (date(2020, 2, 15), 6, (date(2019, 8, 1), date(2020, 1, 31))),
        (date(1999, 6, 1), 6, (date(1998, 12, 1), date(1999, 5, 31))),
        (date(2000, 3, 31), 1, (date(2000, 2, 1), date(2000, 2, 29))),
    ],
)
def test_last_months_window(today, months, expect):
    actual = lib_date.last_months_window(today, months)

    assert actual == expect
