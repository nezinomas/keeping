from datetime import date

import factory
import pytest
from django.db.models.signals import post_save

from ....accounts.tests.factories import AccountFactory
from ...services.search import search_incomes
from ..factories import IncomeFactory, IncomeTypeFactory

FOUND = (date(1999, 1, 1), "Income Type")
SAME_MONTH = (date(1999, 1, 2), "Y")
FEBRUARY = (date(1999, 2, 1), "Income Type")
# the other field holds each word: only a plain word or the other flag finds it
CROSSED = (date(2222, 1, 1), "Remark")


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
        ("type", [CROSSED, FEBRUARY, FOUND]),
        ("-c type", [FEBRUARY, FOUND]),
        ("remark", [CROSSED, FOUND]),
        ("-r remark", [FOUND]),
        ("1999.1 type", [FOUND]),
        ("1999-1 type", [FOUND]),
        ("-y 1999 -m 1 -c type", [FOUND]),
        ("-r type", [CROSSED]),
        ("kasa", []),  # the user's own account, which no search reads
    ],
)
def test_incomes_search(main_user, second_user, _search, found):
    for (on, title), remark in (
        (FOUND, "a remark"),
        (SAME_MONTH, "ZZZ"),
        (FEBRUARY, "ZZZ"),
        (CROSSED, "a type"),
        ((date(3333, 1, 1), "Y"), "ZZZ"),
    ):
        IncomeFactory(
            date=on,
            income_type__title=title,
            account__title="Kasa",
            remark=remark,
        )
    IncomeFactory(
        date=date(1999, 1, 1),
        income_type=IncomeTypeFactory(title="Their Type", journal=second_user.journal),
        account=AccountFactory(title="Theirs", journal=second_user.journal),
        remark="remark",
    )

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


@pytest.mark.django_db
@factory.django.mute_signals(post_save)
def test_incomes_search_lists_a_day_newest_first(main_user):
    older = IncomeFactory(price=1)
    middle = IncomeFactory(price=3)
    newest = IncomeFactory(price=2)

    actual = [row["id"] for row in search_incomes(main_user, "remark")]

    assert actual == [newest.pk, middle.pk, older.pk]
