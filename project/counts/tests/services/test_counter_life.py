from datetime import date

import pytest

from ....core.lib.day_stats import NoPastRecord, PastRecord
from ...services.counter_life import CounterLife
from ..factories import CountFactory, CountTypeFactory

pytestmark = pytest.mark.django_db

TODAY = date(1999, 7, 12)
YEAR = TODAY.year


def test_records_are_the_counters_own_keyed_date_and_qty(main_user):
    CountFactory(date=date(1999, 1, 1), quantity=3)
    # another Counter's Record is not this Counter's life
    CountFactory(date=date(1999, 1, 2), count_type=CountTypeFactory(title="Arbata"))

    life = CounterLife.read(main_user, "count-type", YEAR, TODAY)

    assert life.records == [{"date": date(1999, 1, 1), "qty": 3.0}]


def test_days_of_year_sum_each_date_of_the_year_earliest_first(main_user, second_user):
    CountFactory(date=date(1999, 1, 1), quantity=1.0)
    CountFactory(date=date(1999, 1, 1), quantity=1.5)
    CountFactory(date=date(1999, 2, 1), quantity=2.0)
    CountFactory(date=date(1999, 2, 1), quantity=1.0)
    # another year's Record, before or after, is no day of this year
    CountFactory(date=date(1998, 1, 1), quantity=4.0)
    CountFactory(date=date(2000, 1, 1), quantity=5.0)
    # nor is another Counter's, or another user's Counter of the same slug
    CountFactory(date=date(1999, 1, 1), count_type=CountTypeFactory(title="Zzz"))
    CountFactory(
        date=date(1999, 2, 1),
        quantity=100.0,
        count_type=CountTypeFactory(title="Count Type", user=second_user),
        user=second_user,
    )

    life = CounterLife.read(main_user, "count-type", YEAR, TODAY)

    assert life.days_of_year == [
        {"date": date(1999, 1, 1), "qty": 2.5},
        {"date": date(1999, 2, 1), "qty": 3.0},
    ]


@pytest.mark.parametrize(
    "dates, expect",
    [
        pytest.param(
            [date(1998, 3, 1), date(1998, 12, 20), date(1999, 1, 1)],
            PastRecord(date(1998, 12, 20)),
            id="one_before",
        ),
        pytest.param([date(1999, 1, 1)], NoPastRecord(), id="first_year"),
        pytest.param([], NoPastRecord(), id="no_records"),
    ],
)
def test_earlier_is_the_last_record_before_the_year(dates, expect, main_user):
    CountTypeFactory()
    for day in dates:
        CountFactory(date=day, quantity=1)

    assert CounterLife.read(main_user, "count-type", YEAR, TODAY).earlier == expect
