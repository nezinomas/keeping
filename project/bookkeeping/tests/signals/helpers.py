from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import factory

from ....accounts.tests.factories import AccountFactory
from ....bookkeeping import balance_sources
from ....bookkeeping.tests.factories import SavingWorthFactory
from ....core.tests.utils import count_queries
from ....journals.tests.factories import JournalFactory
from ....savings.models import SavingBalance
from ....savings.tests.factories import (
    SavingFactory,
    SavingTypeFactory,
)
from ....transactions.tests.factories import SavingChangeFactory, SavingCloseFactory
from ....users.tests.factories import UserFactory

TZ = ZoneInfo("Europe/Vilnius")
YEAR = 1999


def owner(pk, closed=None):
    return SimpleNamespace(pk=pk, closed=closed)


def table_rows(table, types, **given):
    """The balance rows `table` lays over the `given` sources, each other one empty."""
    empty = dict.fromkeys(("incomes", "expenses", "moves", "have"), ())
    return table(SimpleNamespace(types=types, **empty | given)).rows.collect()


def worth_date(month=12, day=31, year=YEAR):
    return datetime(year, month, day, 12, tzinfo=TZ)


def balance(saving_type, year=YEAR):
    return SavingBalance.objects.get(saving_type=saving_type, year=year)


def buy(saving_type, price, fee=0, when=date(YEAR, 1, 1), **saving):
    return SavingFactory(
        saving_type=saving_type, price=price, fee=fee, date=when, **saving
    )


def sell(
    saving_type,
    price,
    fee=0,
    when=date(YEAR, 6, 1),
    to_account=factory.SubFactory(AccountFactory, title="Bank"),
):
    return SavingCloseFactory(
        from_account=saving_type,
        to_account=to_account,
        price=price,
        fee=fee,
        date=when,
    )


def worth(saving_type, price, month=12, day=31, year=YEAR):
    return SavingWorthFactory(
        saving_type=saving_type, price=price, date=worth_date(month, day, year)
    )


def resync_queries(user):
    """The queries one re-sync of every fund's balance rows takes, from no rows."""
    SavingBalance.objects.all().delete()
    count = count_queries(lambda: balance_sources.sync_savings(user=user))
    assert SavingBalance.objects.exists()
    return count


def switch_out(fund, price, when):
    return SavingChangeFactory(
        from_account=fund,
        to_account=SavingTypeFactory(title="Other"),
        price=price,
        fee=0,
        date=when,
    )


def journal_with_users():
    """A journal, its first user and a second after; another journal's user made
    before both: the journal's user is its first, not the earliest, and not the
    latest. For a test marked `no_main_user`: no other user then holds a journal."""
    UserFactory(username="before", email="before@x.xx")
    journal = JournalFactory(title="Two users")
    first = UserFactory(username="first", email="first@x.xx", journal=journal)
    UserFactory(username="second", email="second@x.xx", journal=journal)
    return journal, first
