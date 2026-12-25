import pytest

from ...services.model_services import AccountBalanceModelService, AccountModelService
from ..factories import AccountBalanceFactory, AccountFactory


def test_account_model_service_promises_no_year():
    assert not hasattr(AccountModelService, "year")


@pytest.mark.django_db
def test_a_user_with_no_year_raises(main_user):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        AccountModelService(main_user).items()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "year, titles",
    [
        pytest.param(2002, ["Late", "Open"], id="before_its_close"),
        pytest.param(2003, ["Late", "Open"], id="in_its_close_year"),
        pytest.param(2004, ["Open"], id="after_its_close"),
    ],
)
def test_a_last_row_reads_in_each_later_year_its_account_is_open(
    main_user, year, titles
):
    # stored before the sync laid rows to a Close year; the owners saved first, as an
    # account's save re-syncs
    accounts = [AccountFactory(title="Open"), AccountFactory(title="Late", closed=2003)]
    for account in accounts:
        AccountBalanceFactory(account=account, year=2000)

    rows = AccountBalanceModelService(main_user).year(year)

    assert [(row.account.title, row.year) for row in rows] == [
        (title, 2000) for title in titles
    ]


@pytest.mark.django_db
def test_the_last_row_is_the_journals_own(main_user, second_user):
    mine = AccountFactory(title="Mine")
    other = AccountFactory(title="Other", journal=second_user.journal)
    AccountBalanceFactory(account=mine, year=2000)
    AccountBalanceFactory(account=other, year=2001)

    rows = AccountBalanceModelService(main_user).year(2002)

    assert [(row.account.title, row.year) for row in rows] == [("Mine", 2000)]
