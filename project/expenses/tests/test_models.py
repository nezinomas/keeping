from datetime import date

import factory
import pytest
import time_machine
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models.signals import post_save
from override_storage import override_storage

from ...accounts.models import AccountBalance
from ...accounts.services.model_services import AccountBalanceModelService
from ...accounts.tests.factories import AccountFactory
from ...core.tests.utils import TOO_SHORT_OF_3, at_least
from ...journals.models import Journal
from ..models import Expense, ExpenseKeyword, ExpenseName, ExpenseType
from ..services.model_services import (
    ExpenseModelService,
    ExpenseNameModelService,
    ExpenseTypeModelService,
)
from .factories import (
    ExpenseFactory,
    ExpenseKeywordFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)

pytestmark = pytest.mark.django_db

TODAY = date(1999, 6, 1)


def seed_expenses(rows):
    """Expenses of (date, price, type title, exception) rows."""
    for day, price, type_title, exception in rows:
        ExpenseFactory(
            date=day,
            price=price,
            expense_type=ExpenseTypeFactory(title=type_title),
            exception=exception,
        )


def day_sum(day, total, title, exceptions):
    return {"date": day, "sum": total, "title": title, "exception_sum": exceptions}


def by_month(service):
    return service.sum_by_month_and_type(1999)


def by_day(service):
    return service.sum_by_day_of_month_and_type(1999, 1)


def by_day_of_february(service):
    return service.sum_by_day_of_month_and_type(1999, 2)


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read, rows, expect",
    [
        pytest.param(
            by_month,
            [
                (date(1999, 1, 1), 25, "T1", False),
                (date(1999, 1, 1), 25, "T1", False),
                (date(1999, 12, 1), 125, "T1", False),
                (date(1970, 1, 1), 125, "T1", False),
            ],
            [
                {"date": date(1999, 1, 1), "sum": 50, "title": "T1"},
                {"date": date(1999, 12, 1), "sum": 125, "title": "T1"},
            ],
            id="month-months_of_one_type",
        ),
        pytest.param(
            by_day,
            [
                (date(1999, 1, 1), 25, "T1", True),
                (date(1999, 1, 1), 25, "T1", False),
                (date(1999, 1, 11), 25, "T1", False),
                (date(1999, 1, 11), 25, "T1", False),
                (date(1970, 1, 1), 225, "T1", False),
            ],
            [
                day_sum(date(1999, 1, 1), 50, "T1", 25),
                day_sum(date(1999, 1, 11), 50, "T1", 0),
            ],
            id="day-days_of_one_type",
        ),
        pytest.param(
            by_day,
            [
                (date(1999, 1, 1), 10, "T1", False),
                (date(1999, 1, 1), 20, "T1", False),
                (date(1999, 1, 1), 50, "T2", False),
                (date(1999, 1, 2), 100, "T1", False),
            ],
            [
                day_sum(date(1999, 1, 1), 30, "T1", 0),
                day_sum(date(1999, 1, 1), 50, "T2", 0),
                day_sum(date(1999, 1, 2), 100, "T1", 0),
            ],
            id="day-grouped_by_day_and_type",
        ),
        pytest.param(
            by_day,
            [
                (date(1999, 1, 1), 15, "T1", True),
                (date(1999, 1, 1), 25, "T1", False),
            ],
            [day_sum(date(1999, 1, 1), 40, "T1", 15)],
            id="day-exceptions_summed_apart",
        ),
        pytest.param(
            by_day,
            [
                (date(1999, 1, 15), 10, "T1", False),
                (date(1999, 2, 15), 20, "T1", False),
                (date(1998, 1, 15), 30, "T1", False),
            ],
            [day_sum(date(1999, 1, 15), 10, "T1", 0)],
            id="day-other_months_and_years_ignored",
        ),
        pytest.param(
            by_day_of_february,
            [
                (date(1999, 1, 15), 10, "T1", False),
                (date(1999, 2, 15), 20, "T1", False),
                (date(2000, 2, 15), 30, "T1", False),
            ],
            [day_sum(date(1999, 2, 15), 20, "T1", 0)],
            id="day-earlier_months_and_later_years_ignored",
        ),
    ],
)
def test_sum_by_period_and_type(main_user, read, rows, expect):
    seed_expenses(rows)

    actual = [*read(ExpenseModelService(main_user))]

    assert actual == expect


def seed_type(title, journal):
    ExpenseTypeFactory(title=title, journal=journal)


def seed_name(title, journal):
    ExpenseNameFactory(
        title=title, parent=ExpenseTypeFactory(title=f"{title} type", journal=journal)
    )


def seed_expense(title, journal):
    ExpenseFactory(
        expense_type=ExpenseTypeFactory(title=title, journal=journal),
        account=AccountFactory(title=f"{title} account", journal=journal),
    )


def type_titles(user):
    return [a.title for a in ExpenseTypeModelService(user).items()]


def name_titles(user):
    return [a.title for a in ExpenseNameModelService(user).items()]


def expense_type_titles(user):
    return sorted(a.expense_type.title for a in ExpenseModelService(user).items())


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "second_owner, expect",
    [("main", ["T1", "T2"]), ("second", ["T1"])],
    ids=["same_journal", "other_journal"],
)
@pytest.mark.parametrize(
    "seed, read",
    [
        pytest.param(seed_type, type_titles, id="type"),
        pytest.param(seed_name, name_titles, id="name"),
        pytest.param(seed_expense, expense_type_titles, id="expense"),
    ],
)
def test_items_read_their_own_journal(
    main_user, second_user, seed, read, second_owner, expect
):
    owners = {"main": main_user, "second": second_user}
    seed("T1", main_user.journal)
    seed("T2", owners[second_owner].journal)

    actual = read(main_user)

    assert actual == expect


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("rows", [2, 6])
@pytest.mark.parametrize(
    "read",
    [
        pytest.param(type_titles, id="type_items"),
        pytest.param(
            lambda user: [
                a.parent.title for a in ExpenseNameModelService(user).items()
            ],
            id="name_items_with_parent",
        ),
        pytest.param(
            lambda user: [
                a.expense_type.title for a in ExpenseModelService(user).year(1999)
            ],
            id="expense_year_with_type",
        ),
        pytest.param(expense_type_titles, id="expense_items_with_type"),
        pytest.param(
            lambda user: list(ExpenseModelService(user).last_months(TODAY)),
            id="last_months",
        ),
    ],
)
def test_expense_reads_take_one_query(main_user, read, rows, django_assert_num_queries):
    for number in range(rows):
        expense_type = ExpenseTypeFactory(title=f"T{number}")
        ExpenseFactory(
            date=date(1999, 1, 1),
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(title=f"N{number}", parent=expense_type),
        )

    with django_assert_num_queries(1):
        read(main_user)


def test_a_new_expense_type_adds_no_account_balance_row(main_user):
    obj = ExpenseType(title="e1", journal=main_user.journal)
    obj.save()

    actual = AccountBalanceModelService(main_user).items()

    assert list(actual) == []


def test_one_expense_type_title_in_two_journals(main_user, second_user):
    ExpenseType.objects.create(title="T1", journal=main_user.journal)
    ExpenseType.objects.create(title="T1", journal=second_user.journal)

    actual = ExpenseType.objects.filter(title="T1").order_by("pk")

    assert [a.journal for a in actual] == [main_user.journal, second_user.journal]


def test_expense_type_slug_unique_per_journal():
    obj1 = ExpenseTypeFactory(title="Būstas")

    with pytest.raises(
        IntegrityError,
        match="UNIQUE constraint failed: "
        "expenses_expensetype.journal_id, expenses_expensetype.slug",
    ):
        ExpenseTypeFactory(title="Bustas", journal=obj1.journal)


@pytest.mark.parametrize(
    "second_valid_for, expect",
    [
        pytest.param(1999, ["N1"], id="other_year_excluded"),
        pytest.param(None, ["N2", "N1"], id="unlimited_before_the_years"),
    ],
)
def test_expense_name_year(main_user, second_valid_for, expect):
    ExpenseNameFactory(title="N1", valid_for=2000)
    ExpenseNameFactory(title="N2", valid_for=second_valid_for)

    actual = ExpenseNameModelService(main_user).year(2000)

    assert [a.title for a in actual] == expect


@pytest.mark.parametrize(("first", "second"), [("N1", "N1"), ("Būstas", "Bustas")])
def test_expense_name_slug_unique_per_parent(first, second):
    obj1 = ExpenseNameFactory(title=first)

    with pytest.raises(
        IntegrityError,
        match="UNIQUE constraint failed: "
        "expenses_expensename.parent_id, expenses_expensename.slug",
    ):
        ExpenseName(title=second, parent=obj1.parent).save()


def test_expense_name_longest_title_is_valid_with_its_slug():
    obj = ExpenseNameFactory(title="a" * 254)

    obj.full_clean()


def test_expense_str():
    expense = ExpenseFactory.build(
        date=date(2001, 2, 3),
        expense_type=ExpenseTypeFactory.build(title="T1"),
        expense_name=ExpenseNameFactory.build(title="N1"),
    )

    assert str(expense) == "2001-02-03/T1/N1"


@pytest.mark.parametrize(
    "fields, expect",
    [
        pytest.param(
            {"price": -1},
            {"price": [at_least(0)]},
            id="negative_price",
        ),
        pytest.param({"remark": "R" * 1000}, {}, id="long_remark"),
    ],
)
def test_expense_full_clean_accepts_only_what_its_columns_hold(fields, expect):
    expense = ExpenseFactory.build(**fields)

    errors = {}
    try:
        expense.full_clean(exclude=["expense_type", "expense_name", "account"])
    except ValidationError as error:
        errors = error.message_dict

    assert errors == expect


@override_storage()
@time_machine.travel("1974-1-1")
def test_expense_attachment_field(main_user):
    expense = ExpenseFactory(attachment=ContentFile(b"x", name="test1.jpg"))
    pk = str(main_user.journal.pk)

    assert (
        str(expense.attachment) == f"{pk}/{expense.expense_type.pk}/1974.01_test1.jpg"
    )


@override_storage()
@time_machine.travel("1974-1-1")
def test_expense_attachment_keeps_its_path_after_type_rename():
    expense = ExpenseFactory(attachment=ContentFile(b"x", name="test1.jpg"))
    stored = expense.attachment.name

    expense.expense_type.title = "Renamed"
    expense.expense_type.save()
    expense.save()

    assert Expense.objects.get(pk=expense.pk).attachment.name == stored


@factory.django.mute_signals(post_save)
def test_expense_year_reads_that_year_only(main_user):
    ExpenseFactory(date=date(1999, 1, 1))
    ExpenseFactory(date=date(2000, 1, 1))
    ExpenseFactory(date=date(2001, 1, 1))

    actual = ExpenseModelService(main_user).year(2000)

    assert [row.date for row in actual] == [date(2000, 1, 1)]


@factory.django.mute_signals(post_save)
def test_expense_items(main_user):
    ExpenseFactory(date=date(1999, 1, 1))
    ExpenseFactory(date=date(2000, 1, 1))

    actual = ExpenseModelService(main_user).items().order_by("date")

    assert [row.date for row in actual] == [date(1999, 1, 1), date(2000, 1, 1)]


@factory.django.mute_signals(post_save)
def test_month_name_sum(main_user):
    ExpenseFactory(
        date=date(1974, 1, 1),
        price=1,
        expense_type=ExpenseTypeFactory(title="T1"),
        expense_name=ExpenseNameFactory(title="N1"),
    )
    ExpenseFactory(
        date=date(1999, 1, 1),
        price=2,
        expense_type=ExpenseTypeFactory(title="T1"),
        expense_name=ExpenseNameFactory(title="N1"),
    )
    ExpenseFactory(
        date=date(1999, 1, 1),
        price=3,
        expense_type=ExpenseTypeFactory(title="T2"),
        expense_name=ExpenseNameFactory(title="N1"),
    )
    ExpenseFactory(
        date=date(1999, 2, 1),
        price=4,
        expense_type=ExpenseTypeFactory(title="T1"),
        expense_name=ExpenseNameFactory(title="N1"),
    )
    ExpenseFactory(
        date=date(1999, 2, 15),
        price=5,
        expense_type=ExpenseTypeFactory(title="T1"),
        expense_name=ExpenseNameFactory(title="N1"),
    )
    ExpenseFactory(
        date=date(2000, 1, 1),
        price=6,
        expense_type=ExpenseTypeFactory(title="T1"),
        expense_name=ExpenseNameFactory(title="N1"),
    )
    # a later month's name that sorts first: names lead, their months follow
    ExpenseFactory(
        date=date(1999, 3, 1),
        price=7,
        expense_type=ExpenseTypeFactory(title="T1"),
        expense_name=ExpenseNameFactory(title="N0"),
    )

    expect = [
        {
            "date": date(1999, 3, 1),
            "title": "N0",
            "type_title": "T1",
            "type_slug": "t1",
            "sum": 7,
        },
        {
            "date": date(1999, 1, 1),
            "title": "N1",
            "type_title": "T1",
            "type_slug": "t1",
            "sum": 2,
        },
        {
            "date": date(1999, 1, 1),
            "title": "N1",
            "type_title": "T2",
            "type_slug": "t2",
            "sum": 3,
        },
        {
            "date": date(1999, 2, 1),
            "title": "N1",
            "type_title": "T1",
            "type_slug": "t1",
            "sum": 9,
        },
    ]

    actual = ExpenseModelService(main_user).sum_by_month_and_name(1999)

    assert [*actual] == expect


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "types, rows, expect",
    [
        pytest.param(
            ["T1"],
            [
                (date(1998, 11, 30), 3, "T1", False),
                (date(1998, 12, 31), 4, "T1", False),
                (date(1999, 1, 1), 7, "T1", False),
            ],
            [{"sum": 11, "title": "T1"}],
            id="months_before_the_window_ignored",
        ),
        pytest.param(["T1"], [], [], id="no_expenses"),
        pytest.param(
            ["T1", "T2"],
            [(date(1999, 1, 1), 3, "T1", False)],
            [{"sum": 3, "title": "T1"}],
            id="a_type_without_expenses_left_out",
        ),
    ],
)
def test_expense_last_months(main_user, types, rows, expect):
    for title in types:
        ExpenseTypeFactory(title=title)
    seed_expenses(rows)

    actual = ExpenseModelService(main_user).last_months(TODAY, 6)

    assert [*actual] == expect


@factory.django.mute_signals(post_save)
def test_expense_years_sum(main_user):
    ExpenseFactory(date=date(1998, 1, 1), price=4)
    ExpenseFactory(date=date(1998, 1, 1), price=4)
    ExpenseFactory(date=date(1999, 1, 1), price=5)
    ExpenseFactory(date=date(1999, 1, 1), price=5)

    actual = ExpenseModelService(main_user).sum_by_year()

    assert [(a["year"], a["sum"]) for a in actual] == [(1998, 8), (1999, 10)]


@factory.django.mute_signals(post_save)
def test_expense_sum_by_month(main_user):
    ExpenseFactory(date=date(1999, 2, 3), price=2)
    ExpenseFactory(date=date(1999, 2, 12), price=4)
    ExpenseFactory(date=date(1999, 1, 31), price=2)
    ExpenseFactory(date=date(1999, 1, 13), price=1)

    actual = ExpenseModelService(main_user).sum_by_month(1999)

    assert list(actual) == [
        {"sum": 3, "date": date(1999, 1, 1), "title": "expenses"},
        {"sum": 6, "date": date(1999, 2, 1), "title": "expenses"},
    ]


def move_expense(obj, day):
    obj.date = day
    obj.save()


@pytest.mark.parametrize(
    "act, expect",
    [
        pytest.param(
            lambda seeded: ExpenseFactory(date=date(1974, 2, 2)),
            date(1974, 2, 2),
            id="created_earlier",
        ),
        pytest.param(
            lambda seeded: move_expense(seeded, date(1974, 2, 3)),
            date(1974, 2, 3),
            id="moved_earlier",
        ),
        pytest.param(
            lambda seeded: ExpenseFactory(date=date(2000, 1, 1)),
            date(1990, 1, 1),
            id="created_later_keeps_it",
        ),
    ],
)
def test_expense_lowers_journal_first_record(main_user, act, expect):
    main_user.journal.first_record = date(1990, 1, 1)
    main_user.journal.save()
    seeded = ExpenseFactory(date=date(1995, 1, 1), price=5)

    act(Expense.objects.get(pk=seeded.pk))

    assert Journal.objects.get(pk=main_user.journal.pk).first_record == expect


def account_balance_rows(*years):
    """Rows of the years named, or every year's row (the gap years too)."""
    qs = AccountBalance.objects.order_by("year")
    if years:
        qs = qs.filter(year__in=years)
    return [
        (a.account.title, a.year, a.past, a.incomes, a.expenses, a.balance, a.delta)
        for a in qs
    ]


def created(price, account):
    """An act: an expense of `price` on the account titled `account`."""
    return lambda accounts: ExpenseFactory(
        date=date(1999, 3, 1), price=price, account=accounts[account]
    )


def edited(price, account, new_price, new_account):
    """An act: an expense saved, then read back and saved with the new values."""

    def act(accounts):
        saved = ExpenseFactory(
            date=date(1999, 3, 1), price=price, account=accounts[account]
        )
        obj = Expense.objects.get(pk=saved.pk)
        obj.account = accounts[new_account]
        obj.price = new_price
        obj.save()

    return act


@pytest.mark.parametrize(
    "act, expect",
    [
        pytest.param(created(1, "A1"), [("A1", 1999, 0, 0, 1, -1, 1)], id="created"),
        pytest.param(
            created(112, "A1"),
            [("A1", 1999, 0, 0, 112, -112, 112)],
            id="created_dearer",
        ),
        pytest.param(
            edited(5, "A1", 5, "A1"),
            [("A1", 1999, 0, 0, 5, -5, 5)],
            id="nothing_changed",
        ),
        pytest.param(
            edited(112, "A1", 1, "A1"), [("A1", 1999, 0, 0, 1, -1, 1)], id="price"
        ),
        pytest.param(
            edited(5, "A1", 5, "A2"), [("A2", 1999, 0, 0, 5, -5, 5)], id="account"
        ),
    ],
)
def test_expense_post_save(main_user, act, expect):
    accounts = {t: AccountFactory(title=t) for t in ("A1", "A2")}

    act(accounts)

    actual = AccountBalanceModelService(main_user).year(1999)

    assert [
        (a.account.title, a.year, a.past, a.incomes, a.expenses, a.balance, a.delta)
        for a in actual
    ] == expect


@pytest.mark.parametrize("emptied", [True, False], ids=["table_emptied", "table_kept"])
def test_expense_post_save_first_year_record(emptied):
    account = AccountFactory(title="A1")
    ExpenseFactory(date=date(1974, 1, 1), price=5, account=account)
    if emptied:
        AccountBalance.objects.all().delete()

    ExpenseFactory(date=date(1999, 1, 1), price=1, account=account)

    assert account_balance_rows(1974, 1999) == [
        ("A1", 1974, 0, 0, 5, -5, 5),
        ("A1", 1999, -5, 0, 1, -6, 6),
    ]


@pytest.mark.parametrize(
    "prior, after",
    [
        pytest.param([], [], id="the_only_expense"),
        pytest.param(
            [date(1974, 1, 1)],
            [("A1", 1974, 0, 0, 5, -5, 5)],
            id="another_year_remains",
        ),
    ],
)
def test_expense_post_delete(prior, after):
    account = AccountFactory(title="A1")
    for day in prior:
        ExpenseFactory(date=day, price=5, account=account)
    obj = ExpenseFactory(date=date(1999, 1, 1), price=1, account=account)

    Expense.objects.get(pk=obj.pk).delete()

    assert account_balance_rows(1974, 1999) == after
    assert [e.date for e in Expense.objects.order_by("date")] == prior


def test_expense_post_delete_empty_account_balance_table():
    account = AccountFactory(title="A1")
    ExpenseFactory(date=date(1974, 1, 1), price=5, account=account)
    obj = ExpenseFactory(date=date(1999, 1, 1), price=1, account=account)

    AccountBalance.objects.all().delete()

    Expense.objects.get(pk=obj.pk).delete()

    assert account_balance_rows() == [
        ("A1", 1974, 0, 0, 5, -5, 5),
        ("A1", 1975, -5, 0, 0, -5, 5),
    ]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "sum_by, make, expense_kwargs, title",
    [
        pytest.param(
            ExpenseModelService.sum_by_year_of_types,
            lambda title: ExpenseTypeFactory(title=title),
            lambda obj: {"expense_type": obj},
            "X",
            id="type",
        ),
        pytest.param(
            ExpenseModelService.sum_by_year_of_names,
            lambda title: ExpenseNameFactory(
                title=title, parent=ExpenseTypeFactory(title="T")
            ),
            lambda obj: {"expense_name": obj},
            "T / X",
            id="name",
        ),
    ],
)
def test_expense_sum_by_year_filtering(main_user, sum_by, make, expense_kwargs, title):
    picked = make("X")
    other = make("Y")

    ExpenseFactory(**expense_kwargs(picked), date=date(1111, 1, 1), price=1)
    ExpenseFactory(**expense_kwargs(picked), date=date(1999, 1, 1), price=2)
    ExpenseFactory(**expense_kwargs(picked), date=date(1111, 1, 1), price=4)
    ExpenseFactory(**expense_kwargs(picked), date=date(1999, 1, 1), price=10)

    ExpenseFactory(**expense_kwargs(other), date=date(1111, 1, 1), price=1)
    ExpenseFactory(**expense_kwargs(other), date=date(1999, 1, 1), price=2)
    ExpenseFactory(**expense_kwargs(other), date=date(1111, 1, 1), price=4)
    ExpenseFactory(**expense_kwargs(other), date=date(1999, 1, 1), price=10)

    actual = sum_by(ExpenseModelService(main_user), [picked.pk])

    assert [(a["year"], a["title"], a["sum"]) for a in actual] == [
        (1111, title, 5),
        (1999, title, 12),
    ]


@factory.django.mute_signals(post_save)
def test_expenses_sum_per_year_and_account(main_user):
    account1 = AccountFactory(title="A1")
    account2 = AccountFactory(title="A2")
    ExpenseFactory(date=date(1999, 1, 1), price=25, account=account1)
    ExpenseFactory(date=date(1999, 1, 1), price=25, account=account1)
    ExpenseFactory(date=date(1999, 12, 1), price=125, account=account2)
    ExpenseFactory(date=date(1970, 1, 1), price=125, account=account1)
    ExpenseFactory(date=date(1970, 1, 1), price=125, account=account1)
    ExpenseFactory(date=date(1970, 1, 1), price=225, account=account2)

    actual = ExpenseModelService(main_user).expenses()

    assert [(a["year"], a["category_id"], a["expenses"]) for a in actual] == [
        (1970, account1.pk, 250),
        (1970, account2.pk, 225),
        (1999, account1.pk, 50),
        (1999, account2.pk, 125),
    ]


@pytest.mark.parametrize(
    "lang, expected",
    [
        pytest.param("lt", "1.234,56", id="lt"),
        pytest.param("en", "1,234.56", id="en"),
    ],
)
def test_expenses_list_dynamic_locale(main_user, lang, expected):
    main_user.journal.lang = lang
    main_user.journal.save()

    ExpenseFactory(price=123456)

    qs = ExpenseModelService(main_user).items()
    actual = list(ExpenseModelService(main_user).expenses_list(qs))

    assert [a["price_str"] for a in actual] == [expected]


def test_expense_keyword_normalises_on_save(main_user):
    obj = ExpenseKeywordFactory(journal=main_user.journal, keyword="  Jogurt ")

    obj.refresh_from_db()

    assert obj.keyword == "jogurt"


def test_expense_keyword_unique_per_journal(main_user):
    ExpenseKeywordFactory(journal=main_user.journal, keyword="jogurt")

    with (
        pytest.raises(
            IntegrityError,
            match="UNIQUE constraint failed: "
            "expenses_expensekeyword.journal_id, expenses_expensekeyword.keyword",
        ),
        transaction.atomic(),
    ):
        ExpenseKeywordFactory(journal=main_user.journal, keyword="jogurt")


def test_expense_keyword_same_keyword_different_journal(main_user, second_user):
    other_name = ExpenseNameFactory(
        parent=ExpenseTypeFactory(title="Buitinės", journal=second_user.journal)
    )
    ExpenseKeywordFactory(journal=main_user.journal, keyword="jogurt")
    ExpenseKeywordFactory(
        journal=second_user.journal, keyword="jogurt", expense_name=other_name
    )

    actual = ExpenseKeyword.objects.order_by("pk")

    assert [(a.journal, a.keyword) for a in actual] == [
        (main_user.journal, "jogurt"),
        (second_user.journal, "jogurt"),
    ]


def test_expense_keyword_clean_passes_for_own_journal_name(main_user):
    name = ExpenseNameFactory(parent=ExpenseTypeFactory(journal=main_user.journal))
    obj = ExpenseKeywordFactory.build(journal=main_user.journal, expense_name=name)

    obj.clean()


def test_expense_keyword_clean_asks_the_db_once(main_user, django_assert_num_queries):
    name = ExpenseNameFactory(parent=ExpenseTypeFactory(journal=main_user.journal))
    obj = ExpenseKeyword(journal=main_user.journal, expense_name_id=name.pk)

    with django_assert_num_queries(1):
        obj.clean()


def test_expense_keyword_keeps_its_name_among_same_titled_names(main_user):
    maistas = ExpenseTypeFactory(title="Maistas", journal=main_user.journal)
    buitines = ExpenseTypeFactory(title="Buitinės", journal=main_user.journal)
    ExpenseNameFactory(title="Kita", parent=maistas)
    kita = ExpenseNameFactory(title="Kita", parent=buitines)

    obj = ExpenseKeywordFactory(
        journal=main_user.journal, keyword="servet", expense_name=kita
    )
    obj.refresh_from_db()

    assert obj.expense_name == kita
    assert obj.expense_name.parent == buitines


@pytest.mark.parametrize(
    "own_titles", [(), ("Kita",)], ids=["plain", "same_titled_own_name"]
)
def test_expense_keyword_clean_refuses_a_name_of_another_journal(
    main_user, second_user, own_titles
):
    own_type = ExpenseTypeFactory(title="Maistas", journal=main_user.journal)
    for title in own_titles:
        ExpenseNameFactory(title=title, parent=own_type)
    other_type = ExpenseTypeFactory(title="Buitinės", journal=second_user.journal)
    name = ExpenseNameFactory(title="Kita", parent=other_type)
    obj = ExpenseKeywordFactory.build(journal=main_user.journal, expense_name=name)

    with pytest.raises(ValidationError) as error:
        obj.clean()

    assert error.value.message_dict == {
        "expense_name": ["Išlaidų pavadinimas priklauso kitam žurnalui."]
    }


def refusal(field, message):
    return {field: [message]}


def keyword_of_other_spelling(journal, name):
    ExpenseKeywordFactory(journal=journal, keyword="jogurt", expense_name=name)
    return ExpenseKeyword(journal=journal, keyword="Jogurt", expense_name=name)


@pytest.mark.parametrize(
    "build, expect",
    [
        pytest.param(
            lambda journal, name: ExpenseKeyword(journal=journal, keyword="jogurt"),
            refusal("expense_name", "Šis laukas negali būti null."),
            id="without_name",
        ),
        pytest.param(
            keyword_of_other_spelling,
            refusal(
                "__all__", "Expense keyword su šiais Journal ir Keyword jau egzistuoja."
            ),
            id="other_spelling_of_existing",
        ),
        pytest.param(
            lambda journal, name: ExpenseKeyword(
                journal=journal, keyword=" ab ", expense_name=name
            ),
            refusal("keyword", TOO_SHORT_OF_3.format(2)),
            id="short_after_normalising",
        ),
        pytest.param(
            lambda journal, name: ExpenseKeyword(
                journal=journal, keyword="   ", expense_name=name
            ),
            refusal("keyword", "Lauką privaloma užpildyti."),
            id="blank_after_normalising",
        ),
    ],
)
def test_expense_keyword_full_clean_refuses(main_user, build, expect):
    name = ExpenseNameFactory(parent=ExpenseTypeFactory(journal=main_user.journal))
    obj = build(main_user.journal, name)

    with pytest.raises(ValidationError) as error:
        obj.full_clean()

    assert error.value.message_dict == expect


def test_expense_journal_is_its_types(second_user):
    journal = second_user.journal

    obj = ExpenseFactory.build(expense_type=ExpenseTypeFactory(journal=journal))

    assert obj.journal == journal
