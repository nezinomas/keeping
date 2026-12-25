from datetime import date, datetime
from typing import NamedTuple

import polars as pl
import pytest
from django.utils import timezone

from ....accounts.services.model_services import AccountBalanceModelService
from ....accounts.tests.factories import (
    AccountBalance,
    AccountBalanceFactory,
    AccountFactory,
)
from ....core.lib.db_sync import ACCOUNT_FIELDS, SAVING_FIELDS, BalanceSynchronizer
from ....core.tests.utils import count_queries, select_year
from ....incomes.tests.factories import IncomeFactory
from ....pensions.models import PensionBalance
from ....pensions.services.model_services import PensionBalanceModelService
from ....pensions.tests.factories import (
    PensionBalanceFactory,
    PensionFactory,
    PensionTypeFactory,
)
from ....savings.services.model_services import SavingBalanceModelService
from ....savings.tests.factories import (
    SavingBalance,
    SavingBalanceFactory,
    SavingFactory,
    SavingTypeFactory,
)
from ...tests.factories import AccountWorthFactory, SavingWorthFactory
from ...tests.helper import quiet_build, quiet_syncs

pytestmark = pytest.mark.django_db


class Balances(NamedTuple):
    service: type
    factory: type
    owner_factory: type
    owner_field: str
    fields: list


BALANCES = {
    "account": Balances(
        AccountBalanceModelService,
        AccountBalanceFactory,
        AccountFactory,
        "account",
        ACCOUNT_FIELDS,
    ),
    "saving": Balances(
        SavingBalanceModelService,
        SavingBalanceFactory,
        SavingTypeFactory,
        "saving_type",
        SAVING_FIELDS,
    ),
    "pension": Balances(
        PensionBalanceModelService,
        PensionBalanceFactory,
        PensionTypeFactory,
        "pension_type",
        SAVING_FIELDS,
    ),
}


def _accounts_with_balances(count):
    with quiet_syncs():
        accounts = [AccountFactory(title=f"Owner {i}") for i in range(count)]
        for account in accounts:
            for year in (1999, 2000):
                AccountBalanceFactory(account=account, year=year)
    return accounts


def _balance_rows(kind, user):
    balances = BALANCES[kind]
    owner_id = f"{balances.owner_field}_id"
    rows = balances.service(user).objects.values(owner_id, "year", *balances.fields)
    return {(row.pop(owner_id), row.pop("year")): row for row in rows}


def _frame(rows, keep):
    return pl.DataFrame(
        [{"category_id": key[0], "year": key[1], **rows[key]} for key in keep]
    ).lazy()


ACCOUNT_VALUES = {
    "incomes": 1000,
    "expenses": 500,
    "have": 500,
    "latest_check": datetime(2023, 1, 1),
    "balance": 500,
    "past": 0,
    "delta": 0,
}

SAVING_VALUES = {
    "latest_check": datetime(2023, 1, 1),
    "past_amount": 10,
    "past_fee": 20,
    "fee": 30,
    "per_year_incomes": 40,
    "per_year_fee": 50,
    "sold": 60,
    "sold_fee": 70,
    "incomes": 80,
    "market_value": 90,
    "profit_sum": 100,
    "profit_proc": 110,
    "sold_since_check": 120,
}

STORED_CHECK = timezone.make_aware(datetime(2000, 5, 5))

ACCOUNT_WRITTEN = ACCOUNT_VALUES | {
    "incomes": 2000,
    "expenses": 1000,
    "have": 1000,
    "balance": 1000,
}


def _as_stored(values):
    stored = dict(values)
    if values["latest_check"]:
        stored["latest_check"] = timezone.make_aware(values["latest_check"])
    return stored


@pytest.mark.parametrize(
    "kind, stored, years, values",
    [
        pytest.param(
            "account", (), (2023,), ACCOUNT_VALUES, id="account_into_an_empty_table"
        ),
        pytest.param(
            "account",
            (),
            (2023,),
            ACCOUNT_VALUES | {"latest_check": None},
            id="account_with_no_check",
        ),
        pytest.param(
            "account",
            ({"year": 1999},),
            (2024,),
            ACCOUNT_WRITTEN | {"latest_check": datetime(2024, 1, 1)},
            id="account_new_year",
        ),
        pytest.param(
            "account",
            ({"year": 1999},),
            (1999,),
            ACCOUNT_WRITTEN
            | {"latest_check": datetime(2023, 1, 2), "past": 2, "delta": 1},
            id="account_same_year",
        ),
        pytest.param(
            "account",
            ({"year": 1999}, {"year": 2000}),
            (2000, 2001),
            ACCOUNT_WRITTEN | {"latest_check": datetime(2024, 1, 1)},
            id="account_drops_updates_and_adds_years",
        ),
        pytest.param(
            "saving", ({"year": 1999},), (2023,), SAVING_VALUES, id="saving_new_year"
        ),
        pytest.param(
            "saving", ({"year": 1999},), (1999,), SAVING_VALUES, id="saving_same_year"
        ),
        pytest.param(
            "pension", ({"year": 1999},), (2023,), SAVING_VALUES, id="pension_new_year"
        ),
        pytest.param(
            "pension", ({"year": 1999},), (1999,), SAVING_VALUES, id="pension_same_year"
        ),
        # the check alone differs from the stored row
        pytest.param(
            "account",
            (ACCOUNT_VALUES | {"year": 2000, "latest_check": STORED_CHECK},),
            (2000,),
            ACCOUNT_VALUES | {"latest_check": None},
            id="account_check_emptied",
        ),
        # past the 100 rows polars reads a column's type from
        pytest.param(
            "account",
            (
                *({"year": 1900 + i} for i in range(100)),
                {"year": 2000, "latest_check": STORED_CHECK},
            ),
            (2000,),
            ACCOUNT_VALUES,
            id="account_first_check_after_a_hundred_rows",
        ),
    ],
)
def test_sync_writes_the_frame_as_the_stored_rows(
    main_user, kind, stored, years, values
):
    balances = BALANCES[kind]
    owner = balances.owner_factory()
    for fields in stored:
        balances.factory(**{balances.owner_field: owner}, **fields)
    rows = {(owner.pk, year): values for year in years}

    BalanceSynchronizer(balances.service, main_user, _frame(rows, rows))

    assert _balance_rows(kind, main_user) == {key: _as_stored(values) for key in rows}


@pytest.mark.parametrize(
    "kept", [[(0, 2000), (1, 1999)], []], ids=["some_rows", "no_row"]
)
def test_sync_deletes_the_rows_the_frame_drops(main_user, kept):
    accounts = _accounts_with_balances(2)
    keep = {(accounts[i].pk, year) for i, year in kept}
    before = _balance_rows("account", main_user)

    BalanceSynchronizer(AccountBalanceModelService, main_user, _frame(before, keep))

    assert _balance_rows("account", main_user) == {key: before[key] for key in keep}


def test_sync_keeps_one_row_of_a_year_stored_twice(main_user):
    account = AccountFactory()
    for past in (3, 4):
        AccountBalanceFactory(account=account, year=2000, past=past)
    rows = {(account.pk, 2000): ACCOUNT_VALUES}

    BalanceSynchronizer(AccountBalanceModelService, main_user, _frame(rows, rows))

    stored = AccountBalance.objects.values("account_id", "year", *ACCOUNT_FIELDS)
    assert [*stored] == [
        {"account_id": account.pk, "year": 2000, **_as_stored(ACCOUNT_VALUES)}
    ]


def _deleting(user, accounts):
    rows = _balance_rows("account", user)
    return _frame(rows, {(account.pk, 2000) for account in accounts})


def _inserting_into_an_empty_table(user, accounts):
    AccountBalance.objects.all().delete()
    rows = {(account.pk, 2023): ACCOUNT_VALUES for account in accounts}
    return _frame(rows, rows)


def _updating(user, accounts):
    rows = dict.fromkeys(_balance_rows("account", user), ACCOUNT_VALUES)
    return _frame(rows, rows)


@pytest.mark.parametrize(
    "frame_of",
    [_deleting, _inserting_into_an_empty_table, _updating],
    ids=["delete", "insert", "update"],
)
def test_sync_query_count_does_not_grow(main_user, frame_of):
    service = AccountBalanceModelService

    def queries_syncing(count):
        AccountBalance.objects.all().delete()
        frame = frame_of(main_user, _accounts_with_balances(count))
        return count_queries(lambda: BalanceSynchronizer(service, main_user, frame))

    assert queries_syncing(2) == queries_syncing(6)


def _years(model, **owner):
    return sorted(model.objects.filter(**owner).values_list("year", flat=True))


@pytest.mark.parametrize("model", [AccountBalance, SavingBalance])
def test_moving_the_last_purchase_back_a_year_drops_the_old_next_year(model):
    saving = SavingFactory(
        account=AccountFactory(title="IB"),
        saving_type=SavingTypeFactory(title="VALL"),
        date=date(2027, 1, 1),
    )

    saving.date = date(2026, 1, 1)
    saving.save()

    assert _years(model) == [2026, 2027]


def test_removing_the_latest_year_shortens_the_other_owners_years():
    seb = AccountFactory(title="SEB")
    ib = AccountFactory(title="IB")
    IncomeFactory(account=seb, price=100, date=date(1999, 1, 1))
    later = IncomeFactory(account=ib, price=50, date=date(2000, 1, 1))

    later.delete()

    rows = AccountBalance.objects.order_by("year")
    assert [*rows.values_list("account__title", "year", "balance")] == [
        ("SEB", 1999, 100),
        ("SEB", 2000, 100),
    ]


def test_an_income_dated_on_the_first_record_leaves_the_journal_unsaved(main_user):
    main_user.journal.first_record = date(1998, 6, 1)
    main_user.journal.save()

    saved = count_queries(
        lambda: IncomeFactory(date=date(1998, 6, 1)),
        starting_with="UPDATE",
        containing="journals_journal",
    )

    assert saved == 0


@pytest.mark.parametrize(
    "owner_factory, entry_factory, worth_factory, balance_model, owner_field",
    [
        (
            SavingTypeFactory,
            SavingFactory,
            SavingWorthFactory,
            SavingBalance,
            "saving_type",
        ),
        (AccountFactory, IncomeFactory, AccountWorthFactory, AccountBalance, "account"),
    ],
    ids=["fund", "account"],
)
def test_a_first_worth_equal_to_the_stored_amount_stores_its_check(
    owner_factory, entry_factory, worth_factory, balance_model, owner_field
):
    owner = {owner_field: owner_factory()}
    entry_factory(price=100, date=date(2005, 1, 1), **owner)
    checked = timezone.make_aware(datetime(2005, 5, 5))

    # with no worth yet the stored amount is 0, so a worth of 0 changes only the check
    worth_factory(price=0, date=checked, **owner)

    assert balance_model.objects.get(year=2005, **owner).latest_check == checked


@pytest.mark.parametrize(
    "owner_factory, entry_factory, balance_model, owner_field",
    [
        (AccountFactory, IncomeFactory, AccountBalance, "account"),
        (SavingTypeFactory, SavingFactory, SavingBalance, "saving_type"),
        (PensionTypeFactory, PensionFactory, PensionBalance, "pension_type"),
    ],
    ids=["account", "fund", "pension"],
)
# the journal's rows end in 2002, or in a later Close year
@pytest.mark.parametrize(
    "closed, saved, last, journal_last",
    [
        pytest.param(None, 1999, 1999, 2002, id="closed"),
        pytest.param(1999, None, 2002, 2002, id="reopened"),
        pytest.param(None, 2004, 2004, 2004, id="closed_in_a_quiet_year"),
        pytest.param(2004, 2006, 2006, 2006, id="moved_later"),
        pytest.param(2006, 2004, 2004, 2004, id="moved_earlier"),
        pytest.param(2006, None, 2002, 2002, id="cleared"),
    ],
)
def test_an_owners_years_follow_its_close_year(
    main_user,
    owner_factory,
    entry_factory,
    balance_model,
    owner_field,
    closed,
    saved,
    last,
    journal_last,
):
    # past every close: a sync that read the forms' lists would leave those owners out
    select_year(main_user, 2010)
    with quiet_build(main_user):
        owner = owner_factory(title="SEB", closed=closed)
        entry_factory(price=100, date=date(1999, 1, 1), **{owner_field: owner})
        # another owner's row carries the journal's years on to 2002
        other = owner_factory(title="IB")
        entry_factory(price=50, date=date(2001, 1, 1), **{owner_field: other})

    owner.closed = saved
    owner.save()

    assert [
        _years(balance_model, **{owner_field: row_owner})
        for row_owner in (owner, other)
    ] == [[*range(1999, last + 1)], [*range(2001, journal_last + 1)]]
