import pytest
from django.db import IntegrityError
from django.urls import reverse

from ...journals.tests.factories import JournalFactory
from ...users.tests.factories import UserFactory
from ..models import Account
from ..services.model_services import AccountBalanceModelService, AccountModelService
from .factories import AccountBalanceFactory, AccountFactory

pytestmark = pytest.mark.django_db


def test_get_absolute_url():
    obj = AccountFactory()

    assert obj.get_absolute_url() == reverse("accounts:update", kwargs={"pk": obj.pk})


def test_account_items_current_journal(main_user, second_user):
    AccountFactory(title="A1")
    AccountFactory(title="A2", journal=second_user.journal)

    actual = AccountModelService(main_user).items()

    assert [(a.title, a.journal) for a in actual] == [("A1", main_user.journal)]


OPEN_AND_CLOSED_IN_2000 = [("A1", None), ("A2", 2000)]


@pytest.mark.parametrize(
    "accounts, read, expect",
    [
        pytest.param(
            OPEN_AND_CLOSED_IN_2000,
            lambda service: service.items_in(3000),
            ["A1"],
            id="after_closed",
        ),
        pytest.param(
            OPEN_AND_CLOSED_IN_2000,
            lambda service: service.items_in(1000),
            ["A1", "A2"],
            id="before_closed",
        ),
        pytest.param(
            OPEN_AND_CLOSED_IN_2000,
            lambda service: service.items_in(2000),
            ["A1", "A2"],
            id="closed_year",
        ),
        pytest.param(
            OPEN_AND_CLOSED_IN_2000,
            lambda service: service.items_in(1999),
            ["A1", "A2"],
            id="just_before_closed",
        ),
        pytest.param(
            [("Open", None), ("Closed this year", 2005), ("Closed last year", 2004)],
            lambda service: service.items(),
            ["Closed this year", "Open"],
            id="selected_year",
        ),
    ],
)
def test_account_items_leave_out_the_accounts_closed_before_the_year(
    main_user, accounts, read, expect
):
    main_user.year = 2005
    for title, closed in accounts:
        AccountFactory(title=title, journal=main_user.journal, closed=closed)

    actual = read(AccountModelService(main_user))

    assert [account.title for account in actual] == expect


def test_account_unique_for_journals():
    # an account's save syncs its balances for the journal's user
    for title in ("J1", "J2"):
        journal = JournalFactory(title=title)
        UserFactory(username=title, email=f"{title}@u.u", journal=journal)
        Account.objects.create(title="T1", journal=journal)

    actual = Account.objects.filter(title="T1").order_by("journal__title")

    assert [account.journal.title for account in actual] == ["J1", "J2"]


@pytest.mark.parametrize(
    "first, second",
    [
        ("T1", "T1"),
        ("Būstas", "Bustas"),
    ],
    ids=["same_title", "same_slug"],
)
def test_account_unique_per_journal(first, second):
    j = JournalFactory()
    Account.objects.create(title=first, journal=j)

    with pytest.raises(
        IntegrityError,
        match=(
            r"^UNIQUE constraint failed: accounts_account\.journal_id, "
            r"accounts_account\.slug$"
        ),
    ):
        Account.objects.create(title=second, journal=j)


def test_account_balance_str():
    actual = AccountBalanceFactory.build(account=AccountFactory.build(title="Cash"))

    assert str(actual) == "Cash"


def test_account_balance_items(main_user):
    account = AccountFactory(title="Cash")
    AccountBalanceFactory(year=1998, account=account)
    AccountBalanceFactory(year=1999, account=account)
    AccountBalanceFactory(year=2000, account=account)

    actual = AccountBalanceModelService(main_user).year(1999)

    assert [(balance.account, balance.year) for balance in actual] == [(account, 1999)]
