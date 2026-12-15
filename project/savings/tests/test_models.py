from datetime import date
from importlib import import_module

import factory
import pytest
import time_machine
from django.apps import apps
from django.db import IntegrityError, connection
from django.db.models.signals import post_save
from django.test.utils import CaptureQueriesContext

from ...accounts.models import AccountBalance
from ...accounts.services.model_services import AccountBalanceModelService
from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests import helper
from ...bookkeeping.tests.factories import SavingWorthFactory
from ...incomes.tests.factories import IncomeFactory
from ...savings.tests.factories import (
    SavingBalanceFactory,
    SavingFactory,
    SavingTypeFactory,
)
from ..models import Saving, SavingBalance, SavingType
from ..services.model_services import (
    SavingBalanceModelService,
    SavingModelService,
    SavingTypeModelService,
)

pytestmark = pytest.mark.django_db

TODAY = date(1999, 6, 1)

slug_migration = import_module(
    "project.savings.migrations.0017_savingtype_savings_savingtype_unique_slug"
)


def test_saving_str():
    saving = SavingFactory.build(
        date=date(1999, 2, 3), saving_type=SavingTypeFactory.build(title="Fund")
    )

    assert str(saving) == "1999-02-03: Fund"


@pytest.mark.parametrize(
    "fields, expect",
    [
        pytest.param({}, "investment", id="defaults_to_investment"),
        pytest.param(
            {"fee_source": SavingType.FeeSource.ACCOUNT}, "account", id="the_account"
        ),
    ],
)
def test_saving_type_fee_source(fields, expect):
    actual = SavingTypeFactory(**fields)

    actual.refresh_from_db()
    assert actual.fee_source == expect


@pytest.mark.parametrize(
    "read, expect_titles",
    [
        pytest.param(
            lambda user: list(SavingTypeModelService(user).items()),
            ["T1"],
            id="saving_type",
        ),
        pytest.param(
            lambda user: [s.saving_type for s in SavingModelService(user).objects],
            ["T1"],
            id="saving",
        ),
        pytest.param(
            lambda user: [
                b.saving_type for b in SavingBalanceModelService(user).year(1999)
            ],
            ["T1"],
            id="saving_balance",
        ),
    ],
)
def test_savings_services_read_only_their_journal(
    main_user, second_user, read, expect_titles
):
    for user, title in ((main_user, "T1"), (second_user, "T2")):
        SavingFactory(
            saving_type=SavingTypeFactory(title=title, journal=user.journal),
            account=AccountFactory(title=f"A-{title}", journal=user.journal),
        )

    actual = read(main_user)

    assert [(t.title, t.journal) for t in actual] == [
        (title, main_user.journal) for title in expect_titles
    ]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "user_year, read",
    [
        pytest.param(3000, lambda service: service.items_in(1999), id="given_year"),
        pytest.param(1999, lambda service: service.items(), id="year_from_get_user"),
    ],
)
def test_saving_type_items_filter_closed_in_future(main_user, user_year, read):
    main_user.year = user_year
    SavingTypeFactory(title="T1", closed=1998)
    SavingTypeFactory(title="T2", closed=2000)

    actual = read(SavingTypeModelService(main_user))

    assert [row.title for row in actual] == ["T2"]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "user_year, expect",
    [(3000, ["S1"]), (1000, ["S1", "S2"]), (2000, ["S1", "S2"])],
    ids=["after_closed", "before_closed", "closed_year"],
)
def test_saving_type_items_closed(main_user, user_year, expect):
    main_user.year = user_year
    SavingTypeFactory(title="S1")
    SavingTypeFactory(title="S2", closed=2000)

    actual = SavingTypeModelService(main_user).items()

    assert [row.title for row in actual] == expect


@factory.django.mute_signals(post_save)
def test_saving_type_closed_before_lists_by_close_year_kind_title(
    main_user, second_user
):
    kinds = SavingType.Types
    SavingTypeFactory(title="Open")
    SavingTypeFactory(title="Shares 2019", type=kinds.SHARES, closed=2019)
    SavingTypeFactory(title="Y pensions 2021", type=kinds.PENSIONS, closed=2021)
    SavingTypeFactory(title="Z funds 2021", type=kinds.FUNDS, closed=2021)
    SavingTypeFactory(title="A funds 2021", type=kinds.FUNDS, closed=2021)
    SavingTypeFactory(title="Funds 2022", closed=2022)
    SavingTypeFactory(title="Funds 2024", closed=2024)
    SavingTypeFactory(title="Other journal", closed=2019, journal=second_user.journal)

    actual = SavingTypeModelService(main_user).closed_before(2022)

    assert [row.title for row in actual] == [
        "Shares 2019",
        "A funds 2021",
        "Z funds 2021",
        "Y pensions 2021",
    ]


@pytest.mark.parametrize(
    "first, second",
    [
        pytest.param("T1", "T1", id="title"),
        pytest.param("Būstas", "Bustas", id="slug"),
    ],
)
def test_saving_type_unique_for_journal(main_user, first, second):
    SavingType.objects.create(title=first, journal=main_user.journal)

    with pytest.raises(
        IntegrityError,
        match=r"UNIQUE constraint failed: "
        r"savings_savingtype\.journal_id, savings_savingtype\.slug",
    ):
        SavingType.objects.create(title=second, journal=main_user.journal)


def test_saving_type_unique_for_journals(main_user, second_user):
    SavingType.objects.create(title="T1", journal=main_user.journal)
    SavingType.objects.create(title="T1", journal=second_user.journal)

    actual = SavingType.objects.filter(title="T1").order_by("pk")

    assert [t.journal for t in actual] == [main_user.journal, second_user.journal]


def test_saving_type_save_writes_slug(main_user):
    actual = SavingType.objects.create(title="Finbee", journal=main_user.journal)

    assert actual.slug == "finbee"


def test_saving_type_migration_fills_every_slug(main_user):
    SavingType.objects.create(title="Finbee", journal=main_user.journal)
    SavingType.objects.create(title="VGWL - Vanguard", journal=main_user.journal)
    SavingType.objects.filter(title="Finbee").update(slug="")
    SavingType.objects.exclude(title="Finbee").update(slug="vgwl")

    slug_migration.fill_slugs(apps, None)

    actual = list(SavingType.objects.order_by("title").values_list("slug", flat=True))
    assert actual == ["finbee", "vgwl-vanguard"]


def test_saving_without_price_or_fee_stores_zero():
    saving = Saving.objects.create(
        date=date(1999, 1, 1),
        account=AccountFactory(),
        saving_type=SavingTypeFactory(),
    )

    saving.refresh_from_db()
    assert saving.price == 0
    assert saving.fee == 0


@factory.django.mute_signals(post_save)
def test_saving_items(main_user):
    saving = SavingFactory()

    assert list(SavingModelService(main_user).items()) == [saving]


@factory.django.mute_signals(post_save)
def test_saving_year_reads_that_year_only(main_user):
    for day in [date(1998, 12, 31), date(1999, 6, 1), date(2000, 1, 1)]:
        SavingFactory(date=day)

    actual = SavingModelService(main_user).year(1999)

    assert [row.date for row in actual] == [date(1999, 6, 1)]


@factory.django.mute_signals(post_save)
def test_saving_years_sum(main_user):
    SavingFactory(date=date(1998, 1, 1), price=4.0)
    SavingFactory(date=date(1998, 1, 1), price=4.0)
    SavingFactory(date=date(1999, 1, 1), price=5.0)
    SavingFactory(date=date(1999, 1, 1), price=5.0)

    actual = SavingModelService(main_user).sum_by_year()

    assert [(row["year"], row["sum"]) for row in actual] == [(1998, 8.0), (1999, 10.0)]


@pytest.mark.parametrize(
    "sums, expect, added_savings",
    [
        pytest.param(
            lambda s: s.sum_by_month_and_type(1999),
            [
                {"date": date(1999, 1, 1), "sum": 350, "title": "Saving1"},
                {"date": date(1999, 1, 1), "sum": 225, "title": "Saving2"},
            ],
            (),
            id="month_and_type",
        ),
        pytest.param(
            lambda s: s.sum_by_month_and_type(1999),
            [
                {"date": date(1999, 2, 1), "sum": 8, "title": "A"},
                {"date": date(1999, 1, 1), "sum": 350, "title": "Saving1"},
                {"date": date(1999, 1, 1), "sum": 227, "title": "Saving2"},
                {"date": date(1999, 2, 1), "sum": 4, "title": "Saving2"},
            ],
            [
                (date(1999, 2, 1), 4, "Saving2"),
                (date(1999, 1, 31), 2, "Saving2"),
                (date(1999, 2, 1), 8, "A"),
            ],
            id="month_and_type_of_two_months",
        ),
        pytest.param(
            lambda s: s.sum_by_day_and_type(1999, 1),
            [
                {"date": date(1999, 1, 1), "sum": 350, "title": "Saving1"},
                {"date": date(1999, 1, 1), "sum": 225, "title": "Saving2"},
            ],
            (),
            id="day_and_type",
        ),
        pytest.param(
            lambda s: s.sum_by_day_and_type(1999, 2), [], (), id="empty_month"
        ),
        pytest.param(
            lambda s: s.sum_by_month(1999),
            [{"date": date(1999, 1, 1), "sum": 575, "title": "savings"}],
            (),
            id="month",
        ),
        pytest.param(
            lambda s: s.sum_by_day_of_month(1999, 1),
            [{"date": date(1999, 1, 1), "sum": 575, "title": "savings"}],
            (),
            id="day",
        ),
        pytest.param(
            lambda s: s.sum_by_day_of_month(1999, 2), [], (), id="day_empty_month"
        ),
    ],
)
def test_saving_sums_of_a_year(
    main_user, quiet_syncs, savings, sums, expect, added_savings
):
    for day, price, title in added_savings:
        SavingFactory(date=day, price=price, saving_type=SavingTypeFactory(title=title))

    actual = list(sums(SavingModelService(main_user)))

    assert expect == actual


@pytest.mark.parametrize(
    "query",
    [
        pytest.param(
            lambda s: [(r.account.title, r.saving_type.title) for r in s.items()],
            id="items",
        ),
        pytest.param(
            lambda s: [(r.account.title, r.saving_type.title) for r in s.year(1999)],
            id="year",
        ),
        pytest.param(lambda s: s.sum_by_month(1999).values(), id="month_saving"),
        pytest.param(
            lambda s: s.sum_by_month_and_type(1999).values(), id="month_type_sum"
        ),
        pytest.param(
            lambda s: s.sum_by_day_and_type(1999, 1).values(), id="day_saving_type"
        ),
        pytest.param(
            lambda s: s.sum_by_day_of_month(1999, 1).values(), id="day_saving"
        ),
        pytest.param(lambda s: s.sum_by_year(), id="year_sum"),
    ],
)
def test_saving_query_count(main_user, quiet_syncs, django_assert_num_queries, query):
    # six rows, each with an owner of its own: one query reads them all
    for number in range(6):
        SavingFactory(
            saving_type=SavingTypeFactory(title=f"Fund {number}"),
            account=AccountFactory(title=f"Account {number}"),
        )

    with django_assert_num_queries(1):
        list(query(SavingModelService(main_user)))


@pytest.mark.parametrize("price, fee", [(150, 5), (10, 2)])
def test_saving_post_save(main_user, price, fee):
    SavingFactory(
        saving_type=SavingTypeFactory(title="S"),
        account=AccountFactory(title="A"),
        price=price,
        fee=fee,
    )

    actual = AccountBalanceModelService(main_user).year(1999)
    assert [
        (a.account.title, a.past, a.incomes, a.expenses, a.balance) for a in actual
    ] == [("A", 0, 0, price, -price)]

    actual = SavingBalanceModelService(main_user).year(1999)
    assert [
        (a.saving_type.title, a.past_amount, a.past_fee, a.fee, a.incomes)
        for a in actual
    ] == [("S", 0, 0, fee, price)]


@pytest.mark.parametrize(
    "account, saving_type, price, fee",
    [
        pytest.param("A", "S", 4, 1, id="amounts"),
        pytest.param("A-New", "S-New", 10, 2, id="account_and_saving_type"),
    ],
)
def test_saving_post_save_update(account, saving_type, price, fee):
    with helper.quiet_syncs():
        accounts = {t: AccountFactory(title=t) for t in ("A", "A-New")}
        saving_types = {t: SavingTypeFactory(title=t) for t in ("S", "S-New")}
    obj = SavingFactory(
        saving_type=saving_types["S"], account=accounts["A"], price=10, fee=2
    )

    obj_update = Saving.objects.get(pk=obj.pk)
    obj_update.account = accounts[account]
    obj_update.saving_type = saving_types[saving_type]
    obj_update.price = price
    obj_update.fee = fee
    obj_update.save()

    actual = AccountBalance.objects.filter(year=1999)
    assert [
        (a.account.title, a.past, a.incomes, a.expenses, a.balance) for a in actual
    ] == [(account, 0, 0, price, -price)]

    actual = SavingBalance.objects.filter(year=1999)
    assert [
        (a.saving_type.title, a.past_amount, a.past_fee, a.fee, a.incomes)
        for a in actual
    ] == [(saving_type, 0, 0, fee, price)]


def test_saving_post_save_first_record():
    _a = AccountFactory(title="A")
    _s = SavingTypeFactory(title="S")

    SavingFactory(saving_type=_s, account=_a, price=4, date=date(1998, 1, 1), fee=2)
    IncomeFactory(account=_a, price=3, date=date(1998, 1, 1))

    SavingBalance.objects.all().delete()
    AccountBalance.objects.all().delete()

    SavingFactory(saving_type=_s, account=_a, price=10, fee=2)

    actual = AccountBalance.objects.get(account_id=_a.pk, year=1999)
    assert actual.account.title == "A"
    assert actual.past == -1
    assert actual.incomes == 0
    assert actual.expenses == 10
    assert actual.balance == -11

    actual = SavingBalance.objects.get(saving_type_id=_s.pk, year=1999)
    assert actual.saving_type.title == "S"
    assert actual.past_amount == 4
    assert actual.past_fee == 2
    assert actual.fee == 4
    assert actual.incomes == 14


def test_saving_post_save_different_types():
    s1 = SavingTypeFactory(title="1")
    s2 = SavingTypeFactory(title="2")

    SavingFactory(saving_type=s1, price=150, fee=5)
    SavingFactory(saving_type=s2, price=250, fee=5)

    actual = Saving.objects.order_by("saving_type__title")
    assert [(s.saving_type.title, s.price) for s in actual] == [("1", 150), ("2", 250)]

    actual = AccountBalance.objects.order_by("year", "pk")
    assert [(a.year, a.incomes, a.expenses) for a in actual] == [
        (1999, 0, 400),
        (2000, 0, 0),
    ]
    actual = SavingBalance.objects.order_by("year", "saving_type__title")
    assert [(a.year, a.saving_type.title, a.incomes, a.fee) for a in actual] == [
        (1999, "1", 150, 5),
        (1999, "2", 250, 5),
        (2000, "1", 150, 5),
        (2000, "2", 250, 5),
    ]


@pytest.mark.parametrize(
    "prior_prices, account_rows, saving_rows, savings_left",
    [
        pytest.param([], [], [], [], id="the_only_saving"),
        pytest.param(
            [10], [("A", 10, -10)], [(3, 10)], [(10, 3)], id="another_saving_remains"
        ),
    ],
)
def test_saving_post_delete(
    main_user, prior_prices, account_rows, saving_rows, savings_left
):
    account = AccountFactory(title="A")
    fund = SavingTypeFactory(title="F")
    for price in prior_prices:
        SavingFactory(
            date=date(1999, 1, 1),
            price=price,
            fee=3,
            account=account,
            saving_type=fund,
        )
    obj = SavingFactory(
        date=date(1999, 1, 1), price=20, fee=4, account=account, saving_type=fund
    )

    Saving.objects.get(pk=obj.pk).delete()

    actual = AccountBalanceModelService(main_user).year(1999)
    assert [(a.account.title, a.expenses, a.balance) for a in actual] == account_rows

    actual = SavingBalanceModelService(main_user).year(1999)
    assert [(a.fee, a.incomes) for a in actual] == saving_rows

    assert [(s.price, s.fee) for s in Saving.objects.all()] == savings_left


def test_savings_incomes(main_user, quiet_syncs, savings):
    SavingFactory(
        date=date(1999, 1, 1),
        price=225,
        fee=25,
        account=AccountFactory(title="Account1"),
        saving_type=SavingTypeFactory(title="Saving2"),
    )

    actual = SavingModelService(main_user).incomes()

    assert [(r["year"], r["category_id"], r["incomes"], r["fee"]) for r in actual] == [
        (1970, 1, 125, 25),
        (1970, 2, 25, 0),
        (1999, 1, 350, 50),
        (1999, 2, 450, 50),
    ]


@factory.django.mute_signals(post_save)
def test_savings_expenses(main_user, savings):
    actual = SavingModelService(main_user).expenses()

    assert [(r["year"], r["category_id"], r["expenses"]) for r in actual] == [
        (1970, 1, 125),
        (1970, 2, 25),
        (1999, 1, 350),
        (1999, 2, 225),
    ]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "fee_source, expect",
    [(SavingType.FeeSource.INVESTMENT, 0), (SavingType.FeeSource.ACCOUNT, 100)],
)
def test_a_fee_only_purchase_expenses(main_user, fee_source, expect):
    Saving.objects.create(
        date=date(1999, 1, 1),
        fee=100,
        account=AccountFactory(),
        saving_type=SavingTypeFactory(fee_source=fee_source),
    )

    actual = SavingModelService(main_user).expenses()

    assert [r["expenses"] for r in actual] == [expect]


def test_saving_balance_year(main_user):
    SavingBalanceFactory(year=1998)
    balance = SavingBalanceFactory(year=1999)
    SavingBalanceFactory(year=2000)

    actual = SavingBalanceModelService(main_user).year(1999)

    assert list(actual) == [balance]


@factory.django.mute_signals(post_save)
def test_saving_balance_items_queries(main_user):
    reads = []
    for start, stop in ((0, 2), (2, 6)):
        for i in range(start, stop):
            SavingBalanceFactory(saving_type=SavingTypeFactory(title=f"s{i}"))
        with CaptureQueriesContext(connection) as ctx:
            titles = [
                b.saving_type.title
                for b in SavingBalanceModelService(main_user).items()
            ]
        reads.append((len(titles), len(ctx)))

    assert reads == [(2, 1), (6, 1)]


def test_saving_balance_filter_by_types(main_user):
    with helper.quiet_build(main_user):
        for title, fund_type, price, fee in (
            ("1", "x", 100, 1),
            ("2", "y", 200, 2),
            ("3", "z", 300, 3),
        ):
            SavingFactory(
                date=date(1999, 1, 1),
                price=price,
                fee=fee,
                saving_type=SavingTypeFactory(title=title, type=fund_type),
            )

    actual = SavingBalanceModelService(main_user).year_of_types(1999, ["x", "y"])

    assert [(a.saving_type.title, a.incomes, a.fee) for a in actual] == [
        ("1", 100, 1),
        ("2", 200, 2),
    ]


@pytest.mark.parametrize(
    "funds, expect_titles",
    [
        pytest.param([("1", "x"), ("2", "z")], ["1", "2"], id="every_type"),
        pytest.param([("B", "x"), ("A", "x")], ["A", "B"], id="one_type_by_title"),
    ],
)
def test_saving_balance_year_orders_by_type_then_title(main_user, funds, expect_titles):
    for title, fund_type in funds:
        SavingFactory(saving_type=SavingTypeFactory(title=title, type=fund_type))

    actual = SavingBalanceModelService(main_user).year(1999)

    assert [a.saving_type.title for a in actual] == expect_titles


@time_machine.travel("1999-1-1")
def test_sum_by_type(main_user):
    with helper.quiet_build(main_user):
        f = SavingTypeFactory(title="F", type="funds")
        SavingFactory(saving_type=f, price=1, fee=1)
        SavingFactory(saving_type=f, price=10, fee=1)
        SavingWorthFactory(saving_type=f, price=20)

    actual = list(SavingBalanceModelService(main_user).sum_by_type())

    assert actual == [
        {
            "year": year,
            "incomes": 11,
            "profit": 7,
            "total": 20,
            "fee": 2,
            "type": "funds",
        }
        for year in (1999, 2000)
    ]


@time_machine.travel("1999-1-1")
def test_sum_by_year(main_user):
    f = SavingTypeFactory(title="F", type="funds")
    p = SavingTypeFactory(title="P", type="pensions")
    s = SavingTypeFactory(title="S", type="shares")

    SavingFactory(saving_type=f, price=1, fee=0)
    SavingFactory(saving_type=p, price=2, fee=0)
    SavingFactory(saving_type=s, price=4, fee=0)

    actual = list(SavingBalanceModelService(main_user).sum_by_year())

    assert actual == [
        {"year": 1999, "incomes": 7, "profit": -7},
        {"year": 2000, "incomes": 7, "profit": -7},
    ]


def test_saving_balance_sorting(main_user):
    s1 = SavingTypeFactory(title="1")
    s2 = SavingTypeFactory(title="2")

    SavingBalanceFactory(year=2000, saving_type=s2)
    SavingBalanceFactory(year=1999, saving_type=s2)
    SavingBalanceFactory(year=2000, saving_type=s1)
    SavingBalanceFactory(year=1999, saving_type=s1)

    actual = SavingBalanceModelService(main_user).objects

    assert [(row.year, row.saving_type.title) for row in actual] == [
        (1999, "1"),
        (1999, "2"),
        (2000, "1"),
        (2000, "2"),
    ]


SAVINGS_SUMS = {
    "sum_by_year": lambda s: list(s.sum_by_year()),
    "sum_by_month": lambda s: list(s.sum_by_month(1999)),
    "sum_by_day_of_month": lambda s: list(s.sum_by_day_of_month(1999, 1)),
    "sum_by_month_and_type": lambda s: list(s.sum_by_month_and_type(1999)),
    "sum_by_day_and_type": lambda s: list(s.sum_by_day_and_type(1999, 1)),
}


def _rows(user, name):
    return SAVINGS_SUMS[name](SavingModelService(user))


def _single_sum(user, name):
    rows = _rows(user, name)
    assert len(rows) == 1
    return rows[0]["sum"]


def _fee_purchase(fee_source, price, fee, title="Fund"):
    SavingFactory(
        price=price,
        fee=fee,
        saving_type=SavingTypeFactory(title=title, fee_source=fee_source),
    )


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("name", SAVINGS_SUMS)
@pytest.mark.parametrize("fee_source", SavingType.FeeSource.values)
@pytest.mark.parametrize(
    "price, fee, expect",
    [(20000, 300, 20000), (0, 100, 0)],
    ids=["invested_price", "fee_only_row"],
)
def test_savings_sums_show_the_price_never_the_fee(
    main_user, name, fee_source, price, fee, expect
):
    _fee_purchase(fee_source, price, fee)

    assert _single_sum(main_user, name) == expect


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("fee_source", SavingType.FeeSource.values)
@pytest.mark.parametrize(
    "price, fee", [(20000, 300), (0, 100)], ids=["invested_price", "fee_only_row"]
)
def test_incomes_ignore_the_fee_source(main_user, fee_source, price, fee):
    _fee_purchase(fee_source, price, fee)

    actual = list(SavingModelService(main_user).incomes())

    assert [(r["incomes"], r["fee"]) for r in actual] == [(price, fee)]


ACCOUNT_FEES_READS = {
    "month": lambda s: list(s.account_fees_by_month(1999)),
    "day": lambda s: list(s.account_fees_by_day(1999, 1)),
}
FEE_FROM_ACCOUNT = SavingType.FeeSource.ACCOUNT
FEE_FROM_INVESTMENT = SavingType.FeeSource.INVESTMENT
JANUARY_ACCOUNT_FEES = [
    {"date": date(1999, 1, 1), "sum": 428, "title": "savings_account_fee"}
]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read, purchases, expect",
    [
        (
            "month",
            [
                (FEE_FROM_ACCOUNT, date(1999, 1, 1), 20000, 300),
                (FEE_FROM_ACCOUNT, date(1999, 1, 1), 0, 128),
                (FEE_FROM_ACCOUNT, date(1999, 1, 1), 500, 0),
                (FEE_FROM_INVESTMENT, date(1999, 1, 1), 1000, 100),
            ],
            JANUARY_ACCOUNT_FEES,
        ),
        (
            "day",
            [
                (FEE_FROM_ACCOUNT, date(1999, 1, 1), 20000, 300),
                (FEE_FROM_ACCOUNT, date(1999, 1, 1), 500, 128),
                (FEE_FROM_INVESTMENT, date(1999, 1, 1), 1000, 100),
            ],
            JANUARY_ACCOUNT_FEES,
        ),
        ("month", [(FEE_FROM_ACCOUNT, date(1999, 1, 1), 500, 0)], []),
        ("day", [(FEE_FROM_ACCOUNT, date(1999, 1, 1), 500, 0)], []),
        ("month", [(FEE_FROM_INVESTMENT, date(1999, 1, 1), 1000, 100)], []),
        ("month", [(FEE_FROM_ACCOUNT, date(2000, 1, 1), 0, 300)], []),
        ("day", [(FEE_FROM_ACCOUNT, date(1999, 2, 1), 0, 300)], []),
    ],
    ids=[
        "month_sums_only_account_charged",
        "day_sums_only_account_charged",
        "month_ignores_a_zero_fee",
        "day_ignores_a_zero_fee",
        "month_empty_without_account_charged",
        "month_reads_only_its_year",
        "day_reads_only_its_month",
    ],
)
def test_account_fees(main_user, read, purchases, expect):
    for i, (fee_source, day, price, fee) in enumerate(purchases):
        SavingFactory(
            date=day,
            price=price,
            fee=fee,
            saving_type=SavingTypeFactory(title=f"T{i}", fee_source=fee_source),
        )

    assert ACCOUNT_FEES_READS[read](SavingModelService(main_user)) == expect


@factory.django.mute_signals(post_save)
def test_cash_flow_by_month_holds_both_series_in_one_query(main_user):
    _fee_purchase(SavingType.FeeSource.ACCOUNT, 20000, 300, title="VALL")
    _fee_purchase(SavingType.FeeSource.INVESTMENT, 1000, 100, title="Finbee")

    with CaptureQueriesContext(connection) as ctx:
        actual = list(SavingModelService(main_user).cash_flow_by_month(1999))

    assert len(ctx) == 1
    assert sorted((row["title"], row["sum"]) for row in actual) == [
        ("savings", 21000),
        ("savings_account_fee", 300),
    ]


SUMS_UNDER_A_QUERY_GUARD = SAVINGS_SUMS | {
    "account_fees_by_month": lambda s: list(s.account_fees_by_month(1999)),
}


def _purchases_of_both_fee_sources(start, stop):
    sources = [SavingType.FeeSource.ACCOUNT, SavingType.FeeSource.INVESTMENT]
    for i in range(start, stop):
        SavingFactory(
            price=150,
            fee=5,
            saving_type=SavingTypeFactory(title=f"T{i}", fee_source=sources[i % 2]),
        )


def _queries(user, name):
    with CaptureQueriesContext(connection) as ctx:
        SUMS_UNDER_A_QUERY_GUARD[name](SavingModelService(user))
    return len(ctx)


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize("name", SUMS_UNDER_A_QUERY_GUARD)
def test_sum_query_count_does_not_grow(main_user, name):
    _purchases_of_both_fee_sources(0, 2)
    two = _queries(main_user, name)

    _purchases_of_both_fee_sources(2, 6)

    assert _queries(main_user, name) == two


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "name, expect",
    [
        ("sum_by_year", [900]),
        ("sum_by_month", [900]),
        ("sum_by_day_of_month", [900]),
        ("sum_by_month_and_type", [150] * 6),
        ("sum_by_day_and_type", [150] * 6),
        ("account_fees_by_month", [15]),
    ],
)
def test_sums_count_every_fund(main_user, name, expect):
    _purchases_of_both_fee_sources(0, 6)

    actual = SUMS_UNDER_A_QUERY_GUARD[name](SavingModelService(main_user))

    assert [row["sum"] for row in actual] == expect


@factory.django.mute_signals(post_save)
def test_spent_last_months_adds_only_account_charged_fees(main_user):
    SavingFactory(
        date=date(1998, 11, 30),
        price=1000,
        fee=1,
        saving_type=SavingTypeFactory(fee_source=SavingType.FeeSource.ACCOUNT),
    )
    SavingFactory(
        date=date(1999, 1, 1),
        price=200,
        fee=7,
        saving_type=SavingTypeFactory(fee_source=SavingType.FeeSource.ACCOUNT),
    )
    SavingFactory(
        date=date(1999, 1, 1),
        price=300,
        fee=100,
        saving_type=SavingTypeFactory(
            title="Finbee", fee_source=SavingType.FeeSource.INVESTMENT
        ),
    )

    actual = SavingModelService(main_user).spent_last_months(TODAY, 6)

    assert actual["sum"] == 507


def test_spent_last_months_is_zero_without_savings(main_user):
    assert SavingModelService(main_user).spent_last_months(TODAY, 6)["sum"] == 0


def test_saving_journal_is_its_types(second_user):
    journal = second_user.journal

    obj = SavingFactory.build(saving_type=SavingTypeFactory(journal=journal))

    assert obj.journal == journal
