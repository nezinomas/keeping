from datetime import UTC, date, datetime
from importlib import import_module
from typing import NamedTuple

import factory
import pytest
import time_machine
from django.apps import apps
from django.db import connection
from django.db.models.signals import post_save
from django.test.utils import CaptureQueriesContext

from ...accounts.models import Account, AccountBalance
from ...accounts.services.model_services import AccountBalanceModelService
from ...accounts.tests.factories import AccountFactory
from ...bookkeeping.tests import helper
from ...bookkeeping.tests.factories import SavingWorthFactory
from ...core.tests.utils import assert_slug_unique_per_journal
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
JAN_1999 = date(1999, 1, 1)
JAN_5 = date(1999, 1, 5)
JAN_20 = date(1999, 1, 20)
FEB_1 = date(1999, 2, 1)
FEB_5 = date(1999, 2, 5)
FEE_FROM_ACCOUNT = SavingType.FeeSource.ACCOUNT
FEE_FROM_INVESTMENT = SavingType.FeeSource.INVESTMENT

slug_migration = import_module(
    "project.savings.migrations.0017_savingtype_savings_savingtype_unique_slug"
)


class ModelDefault:
    """An amount or fee left out of the create, so the model's default stands."""


MODEL_DEFAULT = ModelDefault()


class SavingSeed(NamedTuple):
    """A Saving to create: its fund and account by title."""

    day: date
    price: int | ModelDefault
    fee: int | ModelDefault = 0
    fund: str = "Fund"
    account: str = "Account"
    fee_source: str = FEE_FROM_INVESTMENT


def _create_savings(*seeds):
    for seed in seeds:
        fund = SavingTypeFactory(title=seed.fund, fee_source=seed.fee_source)
        if fund.fee_source != seed.fee_source:
            raise ValueError(f"fund {seed.fund} exists with another fee source")
        cents = {"price": seed.price, "fee": seed.fee}
        Saving.objects.create(
            date=seed.day,
            saving_type=fund,
            account=AccountFactory(title=seed.account),
            **{name: c for name, c in cents.items() if c is not MODEL_DEFAULT},
        )


# two funds, each bought from its own account, in 1970 and in 1999
SAVINGS_OF_1970_AND_1999 = (
    SavingSeed(date(1970, 1, 1), 125, 25, "Saving1", "Account1"),
    SavingSeed(date(1970, 1, 1), 25, 0, "Saving2", "Account2"),
    SavingSeed(JAN_1999, 125, 25, "Saving1", "Account1"),
    SavingSeed(JAN_1999, 225, 25, "Saving1", "Account1"),
    SavingSeed(JAN_1999, 225, 25, "Saving2", "Account2"),
)
# the same two funds, in 1999 on two days of January and in February, none of the
# days the first of its month
SAVINGS_OF_TWO_MONTHS = (
    SavingSeed(date(1970, 1, 5), 125, 25, "Saving1", "Account1"),
    SavingSeed(date(1970, 1, 5), 25, 0, "Saving2", "Account2"),
    SavingSeed(JAN_5, 125, 25, "Saving1", "Account1"),
    SavingSeed(JAN_5, 225, 25, "Saving2", "Account2"),
    SavingSeed(JAN_20, 225, 25, "Saving1", "Account1"),
    SavingSeed(FEB_5, 40, 3, "Saving2", "Account2"),
)
# six funds, every other one charging its fee to the account
SIX_FUNDS = tuple(
    SavingSeed(
        JAN_1999,
        150,
        5,
        f"T{i}",
        f"A{i}",
        (FEE_FROM_ACCOUNT, FEE_FROM_INVESTMENT)[i % 2],
    )
    for i in range(6)
)

SAVINGS_SUMS = {
    "sum_by_year": lambda s: list(s.sum_by_year()),
    "sum_by_month": lambda s: list(s.sum_by_month(1999)),
    "sum_by_day_of_month": lambda s: list(s.sum_by_day_of_month(1999, 1)),
    "sum_by_month_and_type": lambda s: list(s.sum_by_month_and_type(1999)),
}
SAVING_READS = SAVINGS_SUMS | {
    "account_fees_by_month": lambda s: list(s.account_fees_by_month(1999)),
    "cash_flow_by_month": lambda s: list(s.cash_flow_by_month(1999)),
    "items": lambda s: [(r.account.title, r.saving_type.title) for r in s.items()],
    "year": lambda s: [(r.account.title, r.saving_type.title) for r in s.year(1999)],
}


def _titled(rows, owner, *sums):
    titles = dict(owner.objects.values_list("pk", "title"))
    return [
        (r["year"], titles.get(r["category_id"], ""), *(r[s] for s in sums))
        for r in rows
    ]


def _incomes_by_fund(service):
    return _titled(service.incomes(), SavingType, "incomes", "fee")


def _expenses_by_account(service):
    return _titled(service.expenses(), Account, "expenses")


def test_saving_str():
    saving = SavingFactory.build(
        date=date(1999, 2, 3), saving_type=SavingTypeFactory.build(title="Fund")
    )

    assert str(saving) == "1999-02-03: Fund"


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
            lambda user: [s.saving_type for s in SavingModelService(user).items()],
            ["T1"],
            id="saving_items",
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
            date=JAN_1999,
            saving_type=SavingTypeFactory(title=title, journal=user.journal),
            account=AccountFactory(title=f"A-{title}", journal=user.journal),
        )

    actual = read(main_user)

    assert [(t.title, t.journal) for t in actual] == [
        (title, main_user.journal) for title in expect_titles
    ]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "funds, user_year, read, expect",
    [
        pytest.param(
            [("T1", 1998), ("T2", 2000)],
            3000,
            lambda service: service.items_in(1999),
            ["T2"],
            id="given_year",
        ),
        pytest.param(
            [("T1", 1998), ("T2", 2000)],
            1999,
            lambda service: service.items(),
            ["T2"],
            id="year_from_get_user",
        ),
        pytest.param(
            [("S1", None), ("S2", 2000)],
            3000,
            lambda service: service.items(),
            ["S1"],
            id="after_closed",
        ),
        pytest.param(
            [("S1", None), ("S2", 2000)],
            1000,
            lambda service: service.items(),
            ["S1", "S2"],
            id="before_closed",
        ),
        pytest.param(
            [("S1", None), ("S2", 2000)],
            2000,
            lambda service: service.items(),
            ["S1", "S2"],
            id="closed_year",
        ),
    ],
)
def test_saving_type_items_leave_out_the_funds_closed_before_the_year(
    main_user, funds, user_year, read, expect
):
    main_user.year = user_year
    for title, closed in funds:
        SavingTypeFactory(title=title, closed=closed)

    actual = read(SavingTypeModelService(main_user))

    assert [row.title for row in actual] == expect


def test_saving_type_all_keeps_the_funds_closed_before_the_year(main_user):
    main_user.year = 3000
    SavingTypeFactory(title="S1")
    SavingTypeFactory(title="S2", closed=2000)

    actual = SavingTypeModelService(main_user).all()

    assert [row.title for row in actual] == ["S1", "S2"]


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
    assert_slug_unique_per_journal(SavingType, first, second, main_user.journal)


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


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "seed, read, expect",
    [
        pytest.param(
            lambda: [
                SavingFactory(date=day)
                for day in [date(1998, 12, 31), date(1999, 6, 1), date(2000, 1, 1)]
            ],
            lambda user: [row.date for row in SavingModelService(user).year(1999)],
            [date(1999, 6, 1)],
            id="saving",
        ),
        pytest.param(
            lambda: [SavingBalanceFactory(year=year) for year in (1998, 1999, 2000)],
            lambda user: [
                row.year for row in SavingBalanceModelService(user).year(1999)
            ],
            [1999],
            id="saving_balance",
        ),
    ],
)
def test_saving_year_reads_that_year_only(main_user, seed, read, expect):
    seed()

    assert read(main_user) == expect


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read, seeds, expect",
    [
        pytest.param(
            SAVINGS_SUMS["sum_by_year"],
            [
                SavingSeed(date(1998, 1, 1), 4, 5),
                SavingSeed(date(1998, 1, 1), 4, 5),
                SavingSeed(JAN_1999, 5, 5),
                SavingSeed(JAN_1999, 5, 5),
            ],
            [{"year": 1998, "sum": 8}, {"year": 1999, "sum": 10}],
            id="year",
        ),
        pytest.param(
            SAVINGS_SUMS["sum_by_year"],
            SIX_FUNDS,
            [{"year": 1999, "sum": 900}],
            id="year_of_six_funds",
        ),
        pytest.param(
            SAVINGS_SUMS["sum_by_month"],
            SAVINGS_OF_TWO_MONTHS,
            [
                {"date": JAN_1999, "sum": 575, "title": "savings"},
                {"date": FEB_1, "sum": 40, "title": "savings"},
            ],
            id="month",
        ),
        pytest.param(
            SAVINGS_SUMS["sum_by_day_of_month"],
            SAVINGS_OF_TWO_MONTHS,
            [
                {"date": JAN_5, "sum": 350, "title": "savings"},
                {"date": JAN_20, "sum": 225, "title": "savings"},
            ],
            id="day",
        ),
        *[
            pytest.param(
                SAVINGS_SUMS[name],
                SIX_FUNDS,
                [{"date": JAN_1999, "sum": 900, "title": "savings"}],
                id=f"{period}_of_six_funds",
            )
            for name, period in (
                ("sum_by_month", "month"),
                ("sum_by_day_of_month", "day"),
            )
        ],
        pytest.param(
            lambda s: list(s.sum_by_day_of_month(1999, 2)),
            SAVINGS_OF_1970_AND_1999,
            [],
            id="day_empty_month",
        ),
        pytest.param(
            SAVINGS_SUMS["sum_by_month_and_type"],
            SAVINGS_OF_1970_AND_1999,
            [
                {"date": JAN_1999, "sum": 350, "title": "Saving1"},
                {"date": JAN_1999, "sum": 225, "title": "Saving2"},
            ],
            id="month_and_type",
        ),
        pytest.param(
            lambda s: list(s.sum_by_month_and_type(2000)),
            (
                *SAVINGS_OF_1970_AND_1999,
                SavingSeed(date(2000, 2, 1), 4, 5, "B"),
                SavingSeed(date(2000, 1, 31), 2, 5, "B"),
                SavingSeed(date(2000, 1, 1), 1, 5, "B"),
                SavingSeed(date(2000, 2, 1), 8, 5, "A"),
            ),
            [
                {"date": date(2000, 2, 1), "sum": 8, "title": "A"},
                {"date": date(2000, 1, 1), "sum": 3, "title": "B"},
                {"date": date(2000, 2, 1), "sum": 4, "title": "B"},
            ],
            id="month_and_type_of_two_months",
        ),
        pytest.param(
            SAVINGS_SUMS["sum_by_month_and_type"],
            SIX_FUNDS,
            [{"date": JAN_1999, "sum": 150, "title": f"T{i}"} for i in range(6)],
            id="month_and_type_of_six_funds",
        ),
        *[
            pytest.param(
                SAVINGS_SUMS[name],
                [SavingSeed(JAN_1999, price, fee, fee_source=fee_source)],
                [{**row, "sum": price}],
                id=f"price_never_the_fee-{case}-{fee_source}-{name}",
            )
            for case, price, fee in (
                ("invested_price", 20000, 300),
                ("fee_only_row", 0, 100),
            )
            for fee_source in SavingType.FeeSource.values
            for name, row in (
                ("sum_by_year", {"year": 1999}),
                ("sum_by_month", {"date": JAN_1999, "title": "savings"}),
                ("sum_by_day_of_month", {"date": JAN_1999, "title": "savings"}),
                ("sum_by_month_and_type", {"date": JAN_1999, "title": "Fund"}),
            )
        ],
        pytest.param(
            lambda s: sorted(s.cash_flow_by_month(1999), key=lambda r: r["title"]),
            [
                SavingSeed(JAN_5, 20000, 300, "VALL", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_20, 500, 50, "VALL", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(FEB_5, 700, 60, "VALL", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_20, 1000, 100, "Finbee"),
            ],
            [
                {"date": JAN_1999, "sum": 21500, "title": "savings"},
                {"date": FEB_1, "sum": 700, "title": "savings"},
                {"date": JAN_1999, "sum": 350, "title": "savings_account_fee"},
                {"date": FEB_1, "sum": 60, "title": "savings_account_fee"},
            ],
            id="cash_flow_by_month",
        ),
    ],
)
def test_savings_sum_each_period(main_user, read, seeds, expect):
    _create_savings(*seeds)

    actual = read(SavingModelService(main_user))

    assert actual == expect


@pytest.mark.parametrize(
    "seeds, account_rows, saving_rows",
    [
        pytest.param(
            [SavingSeed(JAN_1999, 150, 5, "S", "A")],
            [(1999, "A", 0, 0, 150, -150), (2000, "A", -150, 0, 0, -150)],
            [(1999, "S", 0, 0, 5, 150), (2000, "S", 150, 5, 5, 150)],
            id="a_saving_of_150_fee_5",
        ),
        pytest.param(
            [SavingSeed(JAN_1999, 10, 2, "S", "A")],
            [(1999, "A", 0, 0, 10, -10), (2000, "A", -10, 0, 0, -10)],
            [(1999, "S", 0, 0, 2, 10), (2000, "S", 10, 2, 2, 10)],
            id="a_saving_of_10_fee_2",
        ),
        pytest.param(
            [
                SavingSeed(JAN_1999, 150, 5, "1", "A"),
                SavingSeed(JAN_1999, 250, 5, "2", "A"),
            ],
            [(1999, "A", 0, 0, 400, -400), (2000, "A", -400, 0, 0, -400)],
            [
                (1999, "1", 0, 0, 5, 150),
                (1999, "2", 0, 0, 5, 250),
                (2000, "1", 150, 5, 5, 150),
                (2000, "2", 250, 5, 5, 250),
            ],
            id="different_funds",
        ),
    ],
)
def test_saving_post_save(seeds, account_rows, saving_rows):
    _create_savings(*seeds)

    actual = AccountBalance.objects.order_by("year", "account__title")
    assert [
        (a.year, a.account.title, a.past, a.incomes, a.expenses, a.balance)
        for a in actual
    ] == account_rows

    actual = SavingBalance.objects.order_by("year", "saving_type__title")
    assert [
        (a.year, a.saving_type.title, a.past_amount, a.past_fee, a.fee, a.incomes)
        for a in actual
    ] == saving_rows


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
        date=JAN_1999,
        saving_type=saving_types["S"],
        account=accounts["A"],
        price=10,
        fee=2,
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
    account = AccountFactory(title="A")
    fund = SavingTypeFactory(title="S")

    SavingFactory(
        saving_type=fund, account=account, price=4, date=date(1998, 1, 1), fee=2
    )
    IncomeFactory(account=account, price=3, date=date(1998, 1, 1))

    SavingBalance.objects.all().delete()
    AccountBalance.objects.all().delete()

    SavingFactory(saving_type=fund, account=account, price=10, date=JAN_1999, fee=2)

    actual = AccountBalance.objects.filter(account_id=account.pk, year=1999)
    assert [
        (a.account.title, a.past, a.incomes, a.expenses, a.balance) for a in actual
    ] == [("A", -1, 0, 10, -11)]

    actual = SavingBalance.objects.filter(saving_type_id=fund.pk, year=1999)
    assert [
        (a.saving_type.title, a.past_amount, a.past_fee, a.fee, a.incomes)
        for a in actual
    ] == [("S", 4, 2, 4, 14)]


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
            date=JAN_1999,
            price=price,
            fee=3,
            account=account,
            saving_type=fund,
        )
    obj = SavingFactory(
        date=JAN_1999, price=20, fee=4, account=account, saving_type=fund
    )

    Saving.objects.get(pk=obj.pk).delete()

    actual = AccountBalanceModelService(main_user).year(1999)
    assert [(a.account.title, a.expenses, a.balance) for a in actual] == account_rows

    actual = SavingBalanceModelService(main_user).year(1999)
    assert [(a.fee, a.incomes) for a in actual] == saving_rows

    assert [(s.price, s.fee) for s in Saving.objects.all()] == savings_left


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read, seeds, expect",
    [
        pytest.param(
            _incomes_by_fund,
            (
                *SAVINGS_OF_1970_AND_1999,
                SavingSeed(JAN_1999, 225, 25, "Saving2", "Account1"),
            ),
            [
                (1970, "Saving1", 125, 25),
                (1970, "Saving2", 25, 0),
                (1999, "Saving1", 350, 50),
                (1999, "Saving2", 450, 50),
            ],
            id="incomes_per_fund_and_year",
        ),
        pytest.param(
            _expenses_by_account,
            SAVINGS_OF_1970_AND_1999,
            [
                (1970, "Account1", 125),
                (1970, "Account2", 25),
                (1999, "Account1", 350),
                (1999, "Account2", 225),
            ],
            id="expenses_per_account_and_year",
        ),
        pytest.param(
            _expenses_by_account,
            [
                SavingSeed(JAN_1999, 125, 0, "Saving1", "Account2"),
                SavingSeed(JAN_1999, 25, 0, "Saving2", "Account2"),
            ],
            [(1999, "Account2", 150)],
            id="expenses_of_two_funds_bought_from_one_account",
        ),
        *[
            pytest.param(
                _incomes_by_fund,
                [SavingSeed(JAN_1999, price, fee, "Fund", fee_source=fee_source)],
                [(1999, "Fund", price, fee)],
                id=f"incomes_ignore_the_fee_source-{fee_source}-{case}",
            )
            for fee_source in SavingType.FeeSource.values
            for case, price, fee in (
                ("invested_price", 20000, 300),
                ("fee_only_row", 0, 100),
            )
        ],
        *[
            pytest.param(
                _expenses_by_account,
                [SavingSeed(JAN_1999, MODEL_DEFAULT, 100, "Fund", "Account", source)],
                [(1999, "Account", expenses)],
                id=f"a_fee_only_purchase_expenses-{case}",
            )
            for case, source, expenses in (
                ("investment", FEE_FROM_INVESTMENT, 0),
                ("account", FEE_FROM_ACCOUNT, 100),
            )
        ],
        pytest.param(
            _expenses_by_account,
            [
                SavingSeed(
                    JAN_1999,
                    500,
                    MODEL_DEFAULT,
                    account="Account",
                    fee_source=FEE_FROM_ACCOUNT,
                )
            ],
            [(1999, "Account", 500)],
            id="a_saving_without_fee_expenses-account",
        ),
    ],
)
def test_savings_sum_each_owners_years(main_user, read, seeds, expect):
    _create_savings(*seeds)

    assert read(SavingModelService(main_user)) == expect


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
                date=JAN_1999,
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
    "read, funds, expect_titles",
    [
        pytest.param(
            lambda s: s.year(1999),
            [("B", "x"), ("A", "z")],
            ["B", "A"],
            id="every_type",
        ),
        pytest.param(
            lambda s: s.year(1999),
            [("B", "x"), ("A", "x")],
            ["A", "B"],
            id="one_type_by_title",
        ),
        pytest.param(
            lambda s: s.year_of_types(1999, ["z", "x"]),
            [("C", "x"), ("A", "z"), ("B", "x")],
            ["B", "C", "A"],
            id="picked_types",
        ),
    ],
)
def test_saving_balance_year_orders_by_type_then_title(
    main_user, read, funds, expect_titles
):
    for title, fund_type in funds:
        SavingFactory(
            date=JAN_1999, saving_type=SavingTypeFactory(title=title, type=fund_type)
        )

    actual = read(SavingBalanceModelService(main_user))

    assert [a.saving_type.title for a in actual] == expect_titles


@time_machine.travel("1999-1-1")
def test_sum_by_type(main_user):
    with helper.quiet_build(main_user):
        f = SavingTypeFactory(title="F", type="funds")
        SavingFactory(date=JAN_1999, saving_type=f, price=1, fee=1)
        SavingFactory(date=JAN_1999, saving_type=f, price=10, fee=1)
        SavingWorthFactory(
            saving_type=f, price=20, date=datetime(1999, 1, 1, tzinfo=UTC)
        )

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


ACCOUNT_FEES_READS = {
    "month": SAVING_READS["account_fees_by_month"],
    "day": lambda s: list(s.account_fees_by_day(1999, 1)),
}
A_ZERO_ACCOUNT_FEE = [SavingSeed(JAN_1999, 500, 0, "T0", fee_source=FEE_FROM_ACCOUNT)]


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "read, purchases, expect",
    [
        (
            "month",
            [
                SavingSeed(JAN_5, 20000, 300, "T0", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_20, 0, 128, "T1", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_20, 500, 0, "T2", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_20, 1000, 100, "T3", fee_source=FEE_FROM_INVESTMENT),
                SavingSeed(FEB_5, 700, 60, "T0", fee_source=FEE_FROM_ACCOUNT),
            ],
            [
                {"date": JAN_1999, "sum": 428, "title": "savings_account_fee"},
                {"date": FEB_1, "sum": 60, "title": "savings_account_fee"},
            ],
        ),
        (
            "day",
            [
                SavingSeed(JAN_5, 20000, 300, "T0", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_5, 500, 128, "T1", fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_5, 1000, 100, "T2", fee_source=FEE_FROM_INVESTMENT),
                SavingSeed(JAN_20, 700, 50, "T0", fee_source=FEE_FROM_ACCOUNT),
            ],
            [
                {"date": JAN_5, "sum": 428, "title": "savings_account_fee"},
                {"date": JAN_20, "sum": 50, "title": "savings_account_fee"},
            ],
        ),
        ("month", A_ZERO_ACCOUNT_FEE, []),
        ("day", A_ZERO_ACCOUNT_FEE, []),
        (
            "month",
            [SavingSeed(JAN_1999, 500, 1, "T0", fee_source=FEE_FROM_ACCOUNT)],
            [{"date": JAN_1999, "sum": 1, "title": "savings_account_fee"}],
        ),
        (
            "month",
            [SavingSeed(JAN_1999, 1000, 100, "T0", fee_source=FEE_FROM_INVESTMENT)],
            [],
        ),
        (
            "month",
            [SavingSeed(date(2000, 1, 1), 0, 300, "T0", fee_source=FEE_FROM_ACCOUNT)],
            [],
        ),
        (
            "day",
            [SavingSeed(FEB_1, 0, 300, "T0", fee_source=FEE_FROM_ACCOUNT)],
            [],
        ),
        (
            "day",
            [SavingSeed(date(2000, 1, 1), 0, 300, "T0", fee_source=FEE_FROM_ACCOUNT)],
            [],
        ),
        (
            "month",
            SIX_FUNDS,
            [{"date": JAN_1999, "sum": 15, "title": "savings_account_fee"}],
        ),
    ],
    ids=[
        "month_sums_only_account_charged",
        "day_sums_only_account_charged",
        "month_ignores_a_zero_fee",
        "day_ignores_a_zero_fee",
        "month_counts_a_fee_of_one_cent",
        "month_empty_without_account_charged",
        "month_reads_only_its_year",
        "day_reads_only_its_month",
        "day_reads_only_its_year",
        "month_of_six_funds",
    ],
)
def test_account_fees(main_user, read, purchases, expect):
    _create_savings(*purchases)

    assert ACCOUNT_FEES_READS[read](SavingModelService(main_user)) == expect


def _queries(user, name):
    with CaptureQueriesContext(connection) as ctx:
        rows = SAVING_READS[name](SavingModelService(user))
    return len(ctx), len(rows)


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "name, rows_of_2, rows_of_6",
    [
        pytest.param("sum_by_year", 1, 1, id="sum_by_year"),
        pytest.param("sum_by_month", 1, 1, id="sum_by_month"),
        pytest.param("sum_by_day_of_month", 1, 1, id="sum_by_day_of_month"),
        pytest.param("sum_by_month_and_type", 2, 6, id="sum_by_month_and_type"),
        pytest.param("account_fees_by_month", 1, 1, id="account_fees_by_month"),
        pytest.param("cash_flow_by_month", 2, 2, id="cash_flow_by_month"),
        pytest.param("items", 2, 6, id="items"),
        pytest.param("year", 2, 6, id="year"),
    ],
)
def test_saving_reads_cost_one_query_for_2_rows_as_for_6(
    main_user, name, rows_of_2, rows_of_6
):
    # each row has a fund and an account of its own
    _create_savings(*SIX_FUNDS[:2])
    two = _queries(main_user, name)

    _create_savings(*SIX_FUNDS[2:])

    assert (two, _queries(main_user, name)) == ((1, rows_of_2), (1, rows_of_6))


@factory.django.mute_signals(post_save)
@pytest.mark.parametrize(
    "today, seeds, expect",
    [
        pytest.param(TODAY, [], 0, id="zero_without_savings"),
        pytest.param(
            TODAY,
            [
                SavingSeed(date(1998, 11, 30), 1000, 1, fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_1999, 200, 7, fee_source=FEE_FROM_ACCOUNT),
                SavingSeed(JAN_1999, 300, 100, "Finbee"),
            ],
            507,
            id="adds_only_account_charged_fees",
        ),
        pytest.param(
            date(1999, 6, 15),
            [
                SavingSeed(date(1998, 11, 30), 1000),
                SavingSeed(date(1998, 12, 1), 200),
                SavingSeed(date(1999, 5, 31), 40),
                SavingSeed(date(1999, 6, 1), 5000),
            ],
            240,
            id="whole_months_before_todays",
        ),
    ],
)
def test_spent_last_months(main_user, today, seeds, expect):
    _create_savings(*seeds)

    actual = SavingModelService(main_user).spent_last_months(today, 6)

    assert actual == {"sum": expect}


def test_saving_journal_is_its_types(second_user):
    journal = second_user.journal

    obj = SavingFactory.build(saving_type=SavingTypeFactory(journal=journal))

    assert obj.journal == journal
