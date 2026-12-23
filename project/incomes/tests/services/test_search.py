from datetime import date

import factory
import pytest
from django.db.models.signals import post_save

from ...services.search import search_incomes
from ..factories import IncomeFactory

FOUND = (date(1999, 1, 1), "Income Type")
SAME_MONTH = (date(1999, 1, 2), "Y")
FEBRUARY = (date(1999, 2, 1), "Income Type")


@pytest.mark.django_db
@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "_search, found",
    [
        ("1999", [FEBRUARY, SAME_MONTH, FOUND]),
        ("-y 1999", [FEBRUARY, SAME_MONTH, FOUND]),
        ("1999.1", [SAME_MONTH, FOUND]),
        ("1999-1", [SAME_MONTH, FOUND]),
        ("-y 1999 -m 1", [SAME_MONTH, FOUND]),
        ("2000", []),
        ("-y 2000", []),
        ("a", []),
        ("in", []),  # in "Income Type", too short to search
        ("type", [FEBRUARY, FOUND]),
        ("-c type", [FEBRUARY, FOUND]),
        ("remark", [FOUND]),
        ("-r remark", [FOUND]),
        ("1999.1 type", [FOUND]),
        ("1999-1 type", [FOUND]),
        ("-y 1999 -m 1 -c type", [FOUND]),
    ],
)
def test_incomes_search(main_user, _search, found):
    IncomeFactory(
        date=date(1999, 1, 1), income_type__title="Income Type", remark="remark"
    )
    for on, title in (
        (date(1999, 1, 2), "Y"),
        (date(1999, 2, 1), "Income Type"),
        (date(3333, 1, 1), "Y"),
    ):
        IncomeFactory(date=on, income_type__title=title, remark="ZZZ")

    actual = [
        (row["date"], row["income_type__title"])
        for row in search_incomes(main_user, _search)
    ]

    assert actual == found


@pytest.mark.django_db
@factory.django.mute_signals(post_save)
def test_incomes_search_orders_newest_first(main_user):
    IncomeFactory(date=date(1000, 1, 1))
    IncomeFactory()

    actual = [row["date"] for row in search_incomes(main_user, "remark")]

    assert actual == [date(1999, 1, 1), date(1000, 1, 1)]
