from datetime import date

import pytest

from ....core.lib.day_stats import Stats
from ...services.counter_life import CounterLife
from ..factories import CountFactory


@pytest.fixture(name="data_db")
def fixture_data_db():
    CountFactory(date=date(1998, 1, 1), quantity=1.0)
    CountFactory(date=date(1999, 12, 3), quantity=1.0)
    CountFactory(date=date(1999, 2, 1), quantity=1.0)
    CountFactory(date=date(1999, 2, 1), quantity=1.0)
    CountFactory(date=date(1999, 1, 15), quantity=1.0)
    CountFactory(date=date(1999, 1, 15), quantity=1.0)
    CountFactory(date=date(1999, 1, 8), quantity=1.0)
    CountFactory(date=date(2000, 1, 8), quantity=1.0)


@pytest.mark.django_db
def test_stats_months_aggregation_from_db(main_user, data_db):
    year = 1999
    days = CounterLife.read(
        main_user, "count-type", year, date(1999, 12, 31)
    ).days_of_year
    actual = Stats(data=days).months_stats()
    expect = [3.0, 2.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]
    assert actual == expect
