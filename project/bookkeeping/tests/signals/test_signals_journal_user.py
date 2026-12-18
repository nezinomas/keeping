import pytest

from ....accounts.tests.factories import AccountFactory
from ....bookkeeping import balance_sources
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....pensions.tests.factories import PensionFactory, PensionTypeFactory
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from .helpers import journal_with_users

pytestmark = [pytest.mark.django_db, pytest.mark.no_main_user]


def test_saving_type_save_syncs_accounts_once_and_savings_once(mocker):
    journal, first = journal_with_users()
    fund = SavingTypeFactory(title="Fund", journal=journal)
    accounts = mocker.spy(balance_sources, "sync_accounts")
    savings = mocker.spy(balance_sources, "sync_savings")

    fund.save()

    assert accounts.call_args_list == [mocker.call(first)]
    assert savings.call_args_list == [mocker.call(first)]


def test_pension_type_save_syncs_pensions_once(mocker):
    journal, first = journal_with_users()
    pension_type = PensionTypeFactory(title="Pension", journal=journal)
    pensions = mocker.spy(balance_sources, "sync_pensions")

    pension_type.save()

    assert pensions.call_args_list == [mocker.call(first)]


# the parents are saved before the spy: it sees the row's own sync alone
@pytest.mark.parametrize(
    "factory, parents, sync",
    [
        pytest.param(
            IncomeFactory,
            lambda journal: {
                "account": AccountFactory(journal=journal),
                "income_type": IncomeTypeFactory(journal=journal),
            },
            "sync_accounts",
            id="income",
        ),
        pytest.param(
            SavingFactory,
            lambda journal: {
                "account": AccountFactory(journal=journal),
                "saving_type": SavingTypeFactory(journal=journal),
            },
            "sync_savings",
            id="saving",
        ),
        pytest.param(
            PensionFactory,
            lambda journal: {"pension_type": PensionTypeFactory(journal=journal)},
            "sync_pensions",
            id="pension",
        ),
    ],
)
def test_save_syncs_with_the_journals_user(mocker, factory, parents, sync):
    journal, first = journal_with_users()
    made = parents(journal)
    spy = mocker.spy(balance_sources, sync)

    factory(**made)

    assert spy.call_args_list == [mocker.call(first)]
