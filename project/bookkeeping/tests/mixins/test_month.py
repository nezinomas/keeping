from types import SimpleNamespace

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....users.tests.factories import User, UserFactory
from ...mixins.month import MonthMixin

USER_MONTH = 7


def _get_month(**kwargs):
    class Dummy(MonthMixin):
        request = SimpleNamespace(user=UserFactory.build(month=USER_MONTH))

    dummy = Dummy()
    dummy.kwargs = kwargs
    return dummy.get_month()


@given(month=st.integers(1, 12))
@example(month=1)
def test_get_month_reads_the_paths_month_from_one_to_twelve(month):
    assert _get_month(month=month) == month


@given(month=st.integers().filter(lambda number: number not in range(1, 13)))
@example(month=20)
@example(month=13)
@example(month=0)
def test_get_month_falls_back_to_the_users_month(month):
    assert _get_month(month=month) == USER_MONTH


def test_get_month_of_a_path_with_no_month_is_the_users():
    assert _get_month() == USER_MONTH


@pytest.mark.django_db
def test_set_month():
    class Dummy(MonthMixin):
        request = SimpleNamespace(user=UserFactory())
        kwargs = {"month": 1}

    Dummy().set_month()

    actual = User.objects.first()
    assert actual.month == 1
