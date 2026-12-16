from datetime import date

import factory
import pytest
from django.db import IntegrityError
from django.db.models.signals import post_save

from ...accounts.models import AccountBalance
from ...accounts.services.model_services import (
    AccountBalanceModelService,
)
from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests.helper import quiet_build
from ...core.tests.utils import count_queries
from ...journals.models import Journal
from ..models import Income, IncomeType
from ..services.model_services import IncomeModelService, IncomeTypeModelService
from .factories import IncomeFactory, IncomeTypeFactory

pytestmark = pytest.mark.django_db


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read",
    [
        pytest.param(
            lambda user: [
                (t.title, t.journal) for t in IncomeTypeModelService(user).items()
            ],
            id="income_type",
        ),
        pytest.param(
            lambda user: [
                (i.income_type.title, i.income_type.journal)
                for i in IncomeModelService(user).items()
            ],
            id="income",
        ),
    ],
)
def test_incomes_services_read_only_their_journal(main_user, second_user, read):
    for user, title in ((main_user, "T1"), (second_user, "T2")):
        IncomeFactory(
            account=AccountFactory(title=f"A-{title}", journal=user.journal),
            income_type=IncomeTypeFactory(title=title, journal=user.journal),
        )

    assert read(main_user) == [("T1", main_user.journal)]


@pytest.mark.parametrize(
    "first, second",
    [("T", "T"), ("Būstas", "Bustas")],
    ids=["same_title", "same_slug"],
)
def test_income_type_slug_unique_per_journal(main_user, first, second):
    IncomeType.objects.create(title=first, journal=main_user.journal)

    # SQLite names the constraint's columns, not incomes_incometype_unique_slug
    with pytest.raises(
        IntegrityError,
        match=r"^UNIQUE constraint failed: incomes_incometype\.journal_id, "
        r"incomes_incometype\.slug$",
    ):
        IncomeType.objects.create(title=second, journal=main_user.journal)


def test_income_type_unique_for_journals(main_user, second_user):
    IncomeType.objects.create(title="T", journal=main_user.journal)
    IncomeType.objects.create(title="T", journal=second_user.journal)

    assert [
        list(journal.income_types.values_list("title", flat=True))
        for journal in (main_user.journal, second_user.journal)
    ] == [["T"], ["T"]]


def test_income_str():
    i = IncomeFactory.build(
        date=date(1999, 2, 3), income_type=IncomeTypeFactory.build(title="Salary")
    )

    assert str(i) == "1999-02-03: Salary"


# (price, date, account): two years, the later one of two months, on two accounts
SIX_INCOMES = [
    (525, date(1970, 1, 1), "Account1"),
    (225, date(1970, 1, 1), "Account2"),
    (225, date(1970, 1, 31), "Account2"),
    (325, date(1999, 1, 1), "Account1"),
    (225, date(1999, 1, 1), "Account2"),
    (125, date(1999, 2, 1), "Account2"),
]
A_YEAR_OF_TWO_MONTHS = [(price, day, "Salary") for price, day, _ in SIX_INCOMES]
TWO_TYPES = [
    (8, date(1999, 3, 1), "I-1"),
    (4, date(1999, 1, 2), "I-2"),
    (3, date(1999, 1, 1), "I-2"),
    (1, date(1974, 1, 1), "I-1"),
    (2, date(1999, 1, 2), "I-1"),
    (1, date(1999, 1, 1), "I-1"),
]
TWO_YEARS = [
    (4.0, date(1998, 1, 1), "Income Type"),
    (4.0, date(1998, 1, 1), "Income Type"),
    (5.0, date(1999, 1, 1), "Income Type"),
    (5.0, date(1999, 1, 1), "Income Type"),
]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "rows, read, expected",
    [
        pytest.param(
            A_YEAR_OF_TWO_MONTHS,
            lambda s: s.sum_by_month(1999),
            [
                {"date": date(1999, 1, 1), "sum": 550, "title": "incomes"},
                {"date": date(1999, 2, 1), "sum": 125, "title": "incomes"},
            ],
            id="sum_by_month",
        ),
        pytest.param(
            TWO_TYPES,
            lambda s: s.sum_by_month_and_type(1999),
            [
                {"date": date(1999, 1, 1), "title": "I-1", "sum": 3},
                {"date": date(1999, 3, 1), "title": "I-1", "sum": 8},
                {"date": date(1999, 1, 1), "title": "I-2", "sum": 7},
            ],
            id="sum_by_month_and_type",
        ),
        pytest.param(
            TWO_TYPES,
            lambda s: s.sum_by_year_and_type(),
            [
                {"date": date(1974, 1, 1), "title": "I-1", "sum": 1},
                {"date": date(1999, 1, 1), "title": "I-1", "sum": 11},
                {"date": date(1999, 1, 1), "title": "I-2", "sum": 7},
            ],
            id="sum_by_year_and_type",
        ),
        pytest.param(
            TWO_YEARS,
            lambda s: s.sum_by_year(),
            [{"year": 1998, "sum": 8.0}, {"year": 1999, "sum": 10.0}],
            id="sum_by_year",
        ),
    ],
)
def test_incomes_sum_each_period_oldest_first(main_user, rows, read, expected):
    for price, day, type_title in rows:
        IncomeFactory(
            price=price, date=day, income_type=IncomeTypeFactory(title=type_title)
        )

    summed = read(IncomeModelService(main_user))

    # a model-less QuerySet crashes a list read but counts 1 (Q433)
    assert summed.count() == len(expected)
    assert list(summed) == expected


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "month, expect", [(2, 4), (4, 0)], ids=["february", "an_empty_month"]
)
def test_income_total_of_month_sums_that_months_rows(main_user, month, expect):
    for day, price in [
        (date(1998, 2, 1), 1),
        (date(1999, 1, 31), 2),
        (date(1999, 2, 1), 4),
        (date(1999, 3, 1), 8),
        (date(2000, 2, 1), 16),
    ]:
        IncomeFactory(date=day, price=price)

    actual = IncomeModelService(main_user).total_of_month(1999, month)

    assert actual == expect


@factory.django.mute_signals(post_save)
def test_income_year_reads_that_year_only(main_user):
    for day in [date(1998, 12, 31), date(1999, 6, 1), date(2000, 1, 1)]:
        IncomeFactory(date=day)

    actual = IncomeModelService(main_user).year(1999)

    assert [row.date for row in actual] == [date(1999, 6, 1)]


def _incomes_each_on_its_own_account_and_type(journal, start, stop):
    for i in range(start, stop):
        IncomeFactory(
            date=date(1999, 1, 1),
            account=AccountFactory(title=f"A{i}", journal=journal),
            income_type=IncomeTypeFactory(title=f"T{i}", journal=journal),
        )


def _account_and_type(rows):
    return [(row.account.title, row.income_type.title) for row in rows]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read",
    [
        pytest.param(
            lambda u: _account_and_type(IncomeModelService(u).items()), id="items"
        ),
        pytest.param(
            lambda u: _account_and_type(IncomeModelService(u).year(1999)), id="year"
        ),
        pytest.param(
            lambda u: list(IncomeModelService(u).sum_by_month(1999)),
            id="sum_by_month",
        ),
        pytest.param(
            lambda u: list(IncomeModelService(u).sum_by_year()), id="sum_by_year"
        ),
        pytest.param(
            lambda u: [t.journal.title for t in IncomeTypeModelService(u).items()],
            id="type_items",
        ),
    ],
)
def test_incomes_query_count_does_not_grow(main_user, read):
    journal = main_user.journal

    _incomes_each_on_its_own_account_and_type(journal, 0, 2)
    two = count_queries(lambda: read(main_user))
    _incomes_each_on_its_own_account_and_type(journal, 2, 6)
    six = count_queries(lambda: read(main_user))

    assert (two, six) == (1, 1)


@factory.django.mute_signals(post_save)
def test_incomes_sum_each_accounts_years(main_user):
    accounts = {
        title: AccountFactory(title=title) for title in ("Account1", "Account2")
    }
    for price, day, account in SIX_INCOMES:
        IncomeFactory(price=price, date=day, account=accounts[account])
    a1, a2 = (accounts[title].pk for title in ("Account1", "Account2"))

    actual = list(IncomeModelService(main_user).incomes())

    assert actual == [
        {"year": 1970, "incomes": 525, "category_id": a1},
        {"year": 1970, "incomes": 450, "category_id": a2},
        {"year": 1999, "incomes": 325, "category_id": a1},
        {"year": 1999, "incomes": 350, "category_id": a2},
    ]


def _left_alone(*_):
    pass


def _price_changed(income):
    income.price = 1
    income.save()


def _saved_unchanged(income):
    income.save()


def _another_account_saved(income):
    IncomeFactory(price=50, date=date(1999, 1, 1), account=AccountFactory(title="Bank"))


def _account_changed(income):
    income.account = AccountFactory(title="Bank")
    income.save()


def _deleted(income):
    income.delete()


def _another_saved_beside(income):
    IncomeFactory(price=1, date=date(1999, 1, 1), account=income.account)


def _deleted_beside_another(income):
    _another_saved_beside(income)
    income.delete()


# (account, year, incomes, balance): an income of 5 or of 1 on Cash in 1999
CASH_OF_5 = [("Cash", 1999, 5, 5), ("Cash", 2000, 0, 5)]
CASH_OF_1 = [("Cash", 1999, 1, 1), ("Cash", 2000, 0, 1)]


@pytest.mark.parametrize(
    "act, expected",
    [
        pytest.param(_left_alone, CASH_OF_5, id="new"),
        pytest.param(
            _price_changed,
            CASH_OF_1,
            id="update",
        ),
        pytest.param(
            _saved_unchanged,
            CASH_OF_5,
            id="nothing_changed",
        ),
        pytest.param(
            _another_account_saved,
            [
                ("Bank", 1999, 50, 50),
                ("Bank", 2000, 0, 50),
                *CASH_OF_5,
            ],
            id="different_accounts",
        ),
        pytest.param(
            _account_changed,
            [("Bank", 1999, 5, 5), ("Bank", 2000, 0, 5)],
            id="change_account",
        ),
        pytest.param(
            _another_saved_beside,
            [("Cash", 1999, 6, 6), ("Cash", 2000, 0, 6)],
            id="another_saved_beside",
        ),
        pytest.param(_deleted, [], id="delete"),
        pytest.param(
            _deleted_beside_another,
            CASH_OF_1,
            id="delete_beside_another",
        ),
    ],
)
def test_an_income_syncs_the_balance_of_its_account(main_user, act, expected):
    act(
        IncomeFactory(
            price=5, date=date(1999, 1, 1), account=AccountFactory(title="Cash")
        )
    )

    actual = [
        (row.account.title, row.year, row.incomes, row.balance)
        for row in AccountBalanceModelService(main_user)
        .items()
        .order_by("account__title", "year")
    ]

    assert actual == expected


def _created_in_1974(journal):
    IncomeFactory(date=date(1974, 2, 3), account=AccountFactory(journal=journal))


def _moved_to_1974(journal):
    income = IncomeFactory(
        date=date(1999, 1, 1), account=AccountFactory(journal=journal)
    )
    income.date = date(1974, 2, 3)
    income.save()


@pytest.mark.parametrize(
    "save", [_created_in_1974, _moved_to_1974], ids=["new", "update"]
)
def test_income_save_lowers_the_first_record(main_user, save):
    journal = main_user.journal
    journal.first_record = date(1998, 6, 1)
    journal.save()

    save(journal)

    assert Journal.objects.get(pk=journal.pk).first_record == date(1974, 2, 3)


def _new_income(income):
    Income.objects.create(
        date=income.date,
        price=2,
        account=income.account,
        income_type=income.income_type,
    )


def _balances_emptied():
    AccountBalance.objects.all().delete()


def _new_income_into_no_balances(income):
    _balances_emptied()
    _new_income(income)


def _changed_income(income):
    income.price += 1
    income.save()


@pytest.mark.parametrize(
    "save",
    [_new_income, _new_income_into_no_balances, _changed_income],
    ids=["new", "new_into_no_balances", "update"],
)
def test_an_income_save_costs_as_many_queries_with_2_years_as_with_6(main_user, save):
    with quiet_build(main_user):
        first = IncomeFactory(date=date(1990, 1, 1))
        IncomeFactory(date=date(1991, 1, 1))
    two = count_queries(lambda: save(first))

    with quiet_build(main_user):
        for year in range(1992, 1996):
            IncomeFactory(date=date(year, 1, 1))
    six = count_queries(lambda: save(first))

    assert six == two


# (year, past, incomes, expenses, balance, delta) of the account's balance rows
SAVED_FROM_1974 = [
    (1974, 0, 5, 0, 5, -5),
    *[(year, 5, 0, 0, 5, -5) for year in range(1975, 1999)],
    (1999, 5, 1, 0, 6, -6),
    (2000, 6, 0, 0, 6, -6),
]


@pytest.mark.parametrize(
    "before, act, expected",
    [
        pytest.param(_left_alone, _left_alone, SAVED_FROM_1974, id="save"),
        pytest.param(
            _balances_emptied,
            _left_alone,
            SAVED_FROM_1974,
            id="save_into_no_balances",
        ),
        pytest.param(
            _left_alone,
            _deleted,
            [(1974, 0, 5, 0, 5, -5), (1975, 5, 0, 0, 5, -5)],
            id="delete",
        ),
        pytest.param(
            _balances_emptied,
            _deleted,
            [(1974, 0, 5, 0, 5, -5), (1975, 5, 0, 0, 5, -5)],
            id="delete_from_no_balances",
        ),
    ],
)
def test_an_income_rebuilds_its_accounts_years_from_the_first(
    main_user, before, act, expected
):
    cash = AccountFactory(title="Cash")
    IncomeFactory(date=date(1974, 1, 1), price=5, account=cash)
    before()
    later = IncomeFactory(date=date(1999, 1, 1), price=1, account=cash)

    act(later)

    assert [
        (row.year, row.past, row.incomes, row.expenses, row.balance, row.delta)
        for row in AccountBalanceModelService(main_user).items().order_by("year")
    ] == expected


def test_income_journal_is_its_accounts(second_user):
    journal = second_user.journal

    obj = IncomeFactory.build(account=AccountFactory(journal=journal))

    assert obj.journal == journal
