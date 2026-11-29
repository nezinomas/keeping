from datetime import date as dt

import factory
import pytest
from django.db import IntegrityError, transaction
from django.db.models.signals import post_save
from factory.random import reseed_random

from ....accounts.services.model_services import AccountBalanceModelService
from ....accounts.tests.factories import AccountBalance, AccountFactory
from ....incomes.tests.factories import IncomeFactory
from ....journals.tests.factories import JournalFactory
from ...models import Debt
from ...services.model_services import DebtModelService, DebtReturnModelService
from ..factories import (
    BorrowFactory,
    BorrowReturnFactory,
    LendFactory,
    LendReturnFactory,
)
from ..helpers import (
    DEBT_FACTORIES,
    DEBT_TYPES,
    RETURN_FACTORIES,
    account_read_queries,
    assert_balance,
)

pytestmark = pytest.mark.django_db


def test_debt_str():
    v = LendFactory.build(name="X")

    assert str(v) == "X"


def test_debt_returned_is_never_null():
    with pytest.raises(IntegrityError), transaction.atomic():
        LendFactory(returned=None)


@pytest.mark.parametrize(
    "returned, closed, remaining",
    [
        pytest.param(40_00, False, 60_00, id="open"),
        pytest.param(100_00, True, 0, id="closed"),
    ],
)
def test_debt_remaining_is_its_sum_less_its_returned(returned, closed, remaining):
    debt = LendFactory.build(price=100_00, returned=returned, closed=closed)

    assert debt.remaining == remaining


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_factory_name_is_always_valid(debt_type):
    seed = 8118
    reseed_random(seed)
    first_name = factory.build(dict, name=factory.Faker("first_name"))["name"]
    assert len(first_name) < 3, "the seed no longer draws a name under the floor of 3"
    reseed_random(seed)

    DEBT_FACTORIES[debt_type]().full_clean()


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_related(main_user, second_user, debt_type):
    o = DEBT_FACTORIES[debt_type]()
    DEBT_FACTORIES[debt_type](
        journal=second_user.journal,
        account=AccountFactory(journal=second_user.journal, title="a2"),
    )

    actual = DebtModelService(main_user, debt_type).objects.get()

    assert actual == o


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "factory_table, service_class",
    [
        pytest.param(DEBT_FACTORIES, DebtModelService, id="debt"),
        pytest.param(RETURN_FACTORIES, DebtReturnModelService, id="return"),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_and_return_related_queries_do_not_grow(
    main_user, debt_type, factory_table, service_class
):
    service = service_class(main_user, debt_type)

    for _ in range(2):
        factory_table[debt_type]()
    two = account_read_queries(service)

    for _ in range(4):
        factory_table[debt_type]()
    six = account_read_queries(service)

    assert two == six


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_sort(main_user, debt_type):
    o1 = DEBT_FACTORIES[debt_type](date=dt(1999, 1, 2))
    o2 = DEBT_FACTORIES[debt_type](date=dt(1999, 12, 13))

    actual = DebtModelService(main_user, debt_type).objects

    assert [o.date for o in actual] == [o2.date, o1.date]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_items(main_user, second_user, debt_type):
    o1 = DEBT_FACTORIES[debt_type]()
    o2 = DEBT_FACTORIES[debt_type](closed=True)
    DEBT_FACTORIES[debt_type](name="X1", journal=second_user.journal)

    actual = DebtModelService(main_user, debt_type).items()

    assert list(actual) == [o1, o2]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_open_items(main_user, second_user, debt_type):
    o1 = DEBT_FACTORIES[debt_type](closed=False)
    DEBT_FACTORIES[debt_type](closed=True)

    DEBT_FACTORIES[debt_type](closed=False, journal=second_user.journal)

    actual = DebtModelService(main_user, debt_type).open_items()

    assert list(actual) == [o1]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "debts, expect",
    [
        pytest.param(
            [
                {"name": "N1", "date": dt(1999, 2, 3)},
                {"name": "N2", "date": dt(2999, 2, 3), "price": 2},
            ],
            [("N1", dt(1999, 2, 3), 100)],
            id="its_year_only",
        ),
        pytest.param(
            [
                {"name": "O1", "date": dt(1974, 1, 1), "closed": False},
                {"name": "C1", "date": dt(1974, 12, 1), "closed": True},
                {"name": "O2", "date": dt(1999, 1, 1), "closed": False},
                {"name": "C2", "date": dt(1999, 12, 1), "closed": True},
            ],
            [
                ("C2", dt(1999, 12, 1), 100),
                ("O2", dt(1999, 1, 1), 100),
                ("O1", dt(1974, 1, 1), 100),
            ],
            id="and_earlier_open",
        ),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_year(main_user, debt_type, debts, expect):
    for debt in debts:
        DEBT_FACTORIES[debt_type](**debt)

    actual = DebtModelService(main_user, debt_type).year(1999)

    assert [(o.name, o.date, o.price) for o in actual] == expect


@pytest.mark.parametrize(
    "debt_type, price, resaved, incomes, expenses, balance",
    [
        pytest.param(Debt.DebtType.LEND, 100, False, 0.0, 100.0, -100.0, id="lend"),
        pytest.param(Debt.DebtType.BORROW, 100, False, 100.0, 0.0, 100.0, id="borrow"),
        pytest.param(
            Debt.DebtType.LEND, 5, True, 0.0, 5.0, -5.0, id="lend_resaved_unchanged"
        ),
        pytest.param(
            Debt.DebtType.BORROW, 5, True, 5.0, 0.0, 5.0, id="borrow_resaved_unchanged"
        ),
    ],
)
def test_debt_post_save_new_or_resaved(
    main_user, debt_type, price, resaved, incomes, expenses, balance
):
    obj = DEBT_FACTORIES[debt_type](price=price, account=AccountFactory(title="Kasa"))
    if resaved:
        Debt.objects.get(pk=obj.pk).save()

    actual = AccountBalanceModelService(main_user).year(1999).get()

    assert_balance(
        actual, title="Kasa", incomes=incomes, expenses=expenses, balance=balance
    )


@pytest.mark.parametrize(
    "debt_type, before, after",
    [
        pytest.param(
            Debt.DebtType.LEND,
            {"incomes": 0.0, "expenses": 1.0, "balance": -1.0},
            {"incomes": 0.0, "expenses": 2.0, "balance": -2.0},
            id="lend",
        ),
        pytest.param(
            Debt.DebtType.BORROW,
            {"incomes": 1.0, "expenses": 0.0, "balance": 1.0},
            {"incomes": 2.0, "expenses": 0.0, "balance": 2.0},
            id="borrow",
        ),
    ],
)
def test_debt_post_save_update(debt_type, before, after):
    obj = DEBT_FACTORIES[debt_type](price=1, account=AccountFactory(title="Kasa"))

    actual = AccountBalance.objects.get(account_id=obj.account_id, year=1999)
    assert_balance(actual, title="Kasa", **before)

    obj_update = Debt.objects.get(pk=obj.pk)
    obj_update.price = 2
    obj_update.save()

    actual = AccountBalance.objects.get(account_id=obj.account_id, year=1999)
    assert_balance(actual, title="Kasa", **after)


@pytest.mark.parametrize(
    "debt_type, incomes, expenses, balance",
    [
        pytest.param(Debt.DebtType.LEND, 0.0, 1.0, 4.0, id="lend"),
        pytest.param(Debt.DebtType.BORROW, 1.0, 0.0, 6.0, id="borrow"),
    ],
)
def test_debt_post_save_first_record(main_user, debt_type, incomes, expenses, balance):
    a = AccountFactory(title="Kasa")
    j = JournalFactory()

    IncomeFactory(date=dt(1998, 1, 1), price=5, account=a)

    AccountBalance.objects.all().delete()

    Debt.objects.create(
        date=dt(1999, 1, 1), price=1, account=a, journal=j, debt_type=debt_type
    )

    actual = AccountBalanceModelService(main_user).year(1999).get()

    assert actual.past == 5.0
    assert_balance(
        actual, title="Kasa", incomes=incomes, expenses=expenses, balance=balance
    )


@pytest.mark.parametrize(
    "debt_type, incomes, expenses, balance",
    [
        pytest.param(Debt.DebtType.LEND, 0.0, 5.0, -5.0, id="lend"),
        pytest.param(Debt.DebtType.BORROW, 5.0, 0.0, 5.0, id="borrow"),
    ],
)
def test_debt_post_save_change_account(debt_type, incomes, expenses, balance):
    account_old = AccountFactory(title="Kasa")
    account_new = AccountFactory(title="XXX")

    obj = DEBT_FACTORIES[debt_type](price=5, account=account_old)

    actual = AccountBalance.objects.get(account_id=account_old.pk, year=1999)
    assert_balance(
        actual, title="Kasa", incomes=incomes, expenses=expenses, balance=balance
    )

    obj_new = Debt.objects.get(pk=obj.pk)
    obj_new.account = account_new
    obj_new.save()

    with pytest.raises(AccountBalance.DoesNotExist, match="does not exist"):
        AccountBalance.objects.get(account_id=account_old.pk, year=1999)

    actual = AccountBalance.objects.get(account_id=account_new.pk, year=1999)
    assert_balance(
        actual, incomes=incomes, expenses=expenses, balance=balance, title="XXX"
    )


@pytest.mark.parametrize(
    "debt_type, kept_prices, before, after",
    [
        pytest.param(
            Debt.DebtType.LEND,
            (),
            {"incomes": 0.0, "expenses": 10.0, "balance": -10.0},
            [],
            id="lend",
        ),
        pytest.param(
            Debt.DebtType.BORROW,
            (),
            {"incomes": 10.0, "expenses": 0.0, "balance": 10.0},
            [],
            id="borrow",
        ),
        pytest.param(
            Debt.DebtType.LEND,
            (1,),
            {"incomes": 0.0, "expenses": 11.0, "balance": -11.0},
            # the sync carries the balance into the next year's row
            [(1999, 0.0, 1.0, -1.0), (2000, 0.0, 0.0, -1.0)],
            id="lend_beside_another",
        ),
        pytest.param(
            Debt.DebtType.BORROW,
            (1,),
            {"incomes": 11.0, "expenses": 0.0, "balance": 11.0},
            [(1999, 1.0, 0.0, 1.0), (2000, 0.0, 0.0, 1.0)],
            id="borrow_beside_another",
        ),
    ],
)
def test_debt_post_delete(debt_type, kept_prices, before, after):
    account = AccountFactory(title="Kasa")
    for price in kept_prices:
        DEBT_FACTORIES[debt_type](price=price, account=account)
    obj = DEBT_FACTORIES[debt_type](price=10, account=account)

    actual = AccountBalance.objects.get(account_id=obj.account_id, year=1999)
    assert_balance(actual, title="Kasa", **before)

    Debt.objects.get(pk=obj.pk).delete()

    assert [
        (row.year, row.incomes, row.expenses, row.balance)
        for row in AccountBalance.objects.order_by("year")
    ] == after


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_name_repeats_in_another_journal(second_user, debt_type):
    DEBT_FACTORIES[debt_type](name="T1")
    DEBT_FACTORIES[debt_type](
        name="T1",
        journal=second_user.journal,
        account=AccountFactory(journal=second_user.journal, title="a2"),
    )

    assert Debt.objects.filter(name="T1").count() == 2


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_sum_all_months(main_user, debt_type):
    debt_factory = DEBT_FACTORIES[debt_type]
    debt_factory(date=dt(1999, 1, 1), price=1, returned=1)
    debt_factory(date=dt(1999, 1, 2), price=2, returned=1)
    debt_factory(date=dt(1999, 2, 1), price=4, returned=1)
    debt_factory(date=dt(1999, 2, 2), price=1, returned=1)
    debt_factory(date=dt(1999, 1, 1), price=2, returned=2, closed=True)
    debt_factory(date=dt(1974, 1, 1))

    actual = list(DebtModelService(main_user, debt_type).sum_by_month(1999))

    assert actual == [
        {"date": dt(1999, 1, 1), "title": debt_type, "sum_debt": 5, "sum_return": 4},
        {"date": dt(1999, 2, 1), "title": debt_type, "sum_debt": 5, "sum_return": 2},
    ]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "open_debts, expect",
    [
        pytest.param(
            [
                (dt(1999, 1, 1), 2, 1),
                (dt(1999, 1, 2), 2, 1),
                (dt(1974, 1, 2), 3, 2),
            ],
            {"debt": 7, "debt_return": 4},
            id="open_debts_summed",
        ),
        pytest.param([], {"debt": 0, "debt_return": 0}, id="none_open"),
    ],
)
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_sum_all_not_closed(main_user, debt_type, open_debts, expect):
    DEBT_FACTORIES[debt_type](date=dt(1999, 1, 1), price=12, closed=True)
    for date, price, returned in open_debts:
        DEBT_FACTORIES[debt_type](date=date, price=price, returned=returned)

    actual = DebtModelService(main_user, debt_type).sum_all()

    assert actual == expect


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "factory_, other, service_class, debt_type, sums, key",
    [
        pytest.param(
            BorrowFactory,
            LendFactory,
            DebtModelService,
            Debt.DebtType.BORROW,
            lambda s: s.incomes(),
            "incomes",
            id="debt_incomes",
        ),
        pytest.param(
            LendFactory,
            BorrowFactory,
            DebtModelService,
            Debt.DebtType.LEND,
            lambda s: s.expenses(),
            "expenses",
            id="debt_expenses",
        ),
        pytest.param(
            LendReturnFactory,
            BorrowReturnFactory,
            DebtReturnModelService,
            Debt.DebtType.LEND,
            lambda s: s.incomes(),
            "incomes",
            id="return_incomes",
        ),
        pytest.param(
            BorrowReturnFactory,
            LendReturnFactory,
            DebtReturnModelService,
            Debt.DebtType.BORROW,
            lambda s: s.expenses(),
            "expenses",
            id="return_expenses",
        ),
    ],
)
def test_debt_and_return_yearly_sums_per_account(
    main_user, factory_, other, service_class, debt_type, sums, key
):
    a1 = AccountFactory(title="A1", order=20)
    a2 = AccountFactory(title="A2")

    factory_(date=dt(1970, 1, 1), account=a1, price=1)
    factory_(date=dt(1970, 1, 1), account=a1, price=2)
    factory_(date=dt(1970, 1, 1), account=a2, price=3)
    factory_(date=dt(1970, 1, 1), account=a2, price=4)

    factory_(date=dt(1999, 1, 1), account=a1, price=10)
    factory_(date=dt(1999, 1, 1), account=a1, price=20)
    factory_(date=dt(1999, 1, 1), account=a2, price=30)
    factory_(date=dt(1999, 1, 1), account=a2, price=40)

    other(date=dt(1999, 1, 1), account=a2, price=180)

    actual = sums(service_class(main_user, debt_type))

    assert [(row["year"], row["category_id"], row[key]) for row in actual] == [
        (1970, 1, 3),
        (1970, 2, 7),
        (1999, 1, 30),
        (1999, 2, 70),
    ]
