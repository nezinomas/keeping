import pytest
from django.db.models.signals import post_save
from factory.django import mute_signals

from ....bookkeeping.tests.factories import (
    AccountWorthFactory,
    PensionWorthFactory,
    SavingWorthFactory,
)
from ....core.services.signals_service import journal_user
from ....debts.tests.factories import BorrowFactory, BorrowReturnFactory
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory
from ....pensions.tests.factories import PensionFactory, PensionTypeFactory
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ....transactions.tests.factories import (
    SavingChangeFactory,
    SavingCloseFactory,
    TransactionFactory,
)
from ....users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_journal_user_is_the_first_user_of_the_journal(main_user):
    UserFactory(username="Y", email="y@y.yy", journal=main_user.journal)

    assert journal_user(SavingTypeFactory()) == main_user


@pytest.mark.parametrize(
    "factory",
    [
        IncomeFactory,
        ExpenseFactory,
        SavingFactory,
        TransactionFactory,
        SavingCloseFactory,
        SavingChangeFactory,
        BorrowFactory,
        BorrowReturnFactory,
        AccountWorthFactory,
        SavingWorthFactory,
        PensionWorthFactory,
        PensionFactory,
        SavingTypeFactory,
        PensionTypeFactory,
    ],
)
# no row's balance sync is read here
@mute_signals(post_save)
@pytest.mark.no_main_user
def test_journal_user_of_every_synced_model_is_the_journals_user(factory):
    # other journals' users, one before and one after: neither the earliest nor the
    # latest user is the row's
    UserFactory(username="before", email="before@x.xx")
    made = factory()
    owner = UserFactory(username="owner", email="owner@x.xx", journal=made.journal)
    UserFactory(username="after", email="after@x.xx")

    assert journal_user(made) == owner
