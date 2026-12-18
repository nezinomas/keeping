import re
from datetime import UTC, date, datetime

import pytest

from ...bookkeeping.tests.factories import AccountWorthFactory
from ...bookkeeping.tests.helper import quiet_syncs
from ...core.tests.utils import (
    NO_LATIN_LETTER_OR_DIGIT,
    OPTIONS,
    PICK,
    REQUIRED,
    count_queries,
)
from ...debts.tests.factories import BorrowFactory, BorrowReturnFactory
from ...expenses.forms import ExpenseForm
from ...expenses.tests.factories import ExpenseFactory
from ...incomes.forms import IncomeForm
from ...incomes.tests.factories import IncomeFactory
from ...savings.forms import SavingForm
from ...savings.tests.factories import SavingFactory
from ...transactions.forms import SavingCloseForm, TransactionForm
from ...transactions.tests.factories import SavingCloseFactory, TransactionFactory
from ..forms import AccountForm
from .factories import AccountFactory

TODAY = date(1999, 2, 2)

pytestmark = pytest.mark.django_db


# each form control's tag, type (a select has none) and name
CONTROL = r'<(input|select|textarea)\b(?:[^>]*?\btype="(\w+)")?[^>]*?\bname="(\w+)"'


def test_account_form_has_fields(main_user):
    form = AccountForm(user=main_user, today=TODAY).as_p()

    assert re.findall(CONTROL, form) == [
        ("input", "text", "title"),
        ("input", "number", "order"),
        ("input", "text", "closed"),
        ("input", "hidden", "journal"),
    ]


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("title", "Sąskaitos pavadinimas"),
        ("closed", "Uždaryta"),
        ("order", "Rūšiavimas"),
    ],
)
def test_account_form_labels(main_user, field, label):
    form = AccountForm(user=main_user, today=TODAY)

    assert form[field].label == label


@pytest.mark.parametrize(
    "closed",
    ["2000", 2000],
)
def test_account_valid_data(main_user, closed):
    form = AccountForm(
        data={
            "title": "Title",
            "order": "1",
            "closed": closed,
        },
        user=main_user,
        today=TODAY,
    )

    assert form.is_valid()

    data = form.save()

    assert (data.title, data.order, data.closed, data.journal) == (
        "Title",
        1,
        2000,
        main_user.journal,
    )


ACCOUNT_ROWS = {
    "income": lambda account, year: IncomeFactory(
        account=account, date=date(year, 6, 1)
    ),
    "expense": lambda account, year: ExpenseFactory(
        account=account, date=date(year, 6, 1)
    ),
    "buy": lambda account, year: SavingFactory(account=account, date=date(year, 6, 1)),
    "sell_into": lambda account, year: SavingCloseFactory(
        to_account=account, date=date(year, 6, 1)
    ),
    "transfer_from": lambda account, year: TransactionFactory(
        from_account=account, date=date(year, 6, 1)
    ),
    "transfer_to": lambda account, year: TransactionFactory(
        to_account=account, date=date(year, 6, 1)
    ),
    "debt": lambda account, year: BorrowFactory(account=account, date=date(year, 6, 1)),
    "debt_return": lambda account, year: BorrowReturnFactory(
        account=account, date=date(year, 6, 1)
    ),
    "worth": lambda account, year: AccountWorthFactory(
        account=account,
        date=datetime(year, 6, 1, tzinfo=UTC),
    ),
}


def _account_form(user, account, closed):
    return AccountForm(
        user=user,
        today=TODAY,
        instance=account,
        data={"title": account.title, "order": "1", "closed": closed},
    )


REFUSED = {"closed": ["Negalima uždaryti anksčiau nei 2001: tais metais yra įrašų."]}


@pytest.mark.parametrize(
    "row, closed, errors",
    [
        *[(row, "2000", REFUSED) for row in ACCOUNT_ROWS],
        ("income", "2001", {}),
        ("income", "2005", {}),
        ("income", "", {}),
    ],
)
def test_account_close_year_not_before_its_rows(main_user, row, closed, errors):
    with quiet_syncs():
        account = AccountFactory(title="Closing")
        ACCOUNT_ROWS[row](account, 1999)
        ACCOUNT_ROWS[row](account, 2001)

    assert _account_form(main_user, account, closed).errors == errors


def test_account_close_year_query_count(main_user):
    def queries(account, rows):
        with quiet_syncs():
            for year in range(1999, 1999 + rows):
                for make in ACCOUNT_ROWS.values():
                    make(account, year)
        form = _account_form(main_user, account, "2010")
        return count_queries(form.is_valid)

    assert queries(AccountFactory(title="A2"), 2) == queries(
        AccountFactory(title="A4"), 4
    )


def test_account_blank_data(main_user):
    form = AccountForm(user=main_user, today=TODAY, data={})

    assert form.errors == {"title": [REQUIRED], "order": [REQUIRED]}


def test_account_identical_title_names_the_existing_one(main_user):
    AccountFactory(title="Būstas")

    form = AccountForm(
        user=main_user, today=TODAY, data={"title": "Būstas", "order": 10}
    )

    assert form.errors == {"title": ["„Būstas“ jau yra."]}


@pytest.mark.parametrize(
    "form_class, field",
    [
        (IncomeForm, "account"),
        (ExpenseForm, "account"),
        (TransactionForm, "from_account"),
        (SavingCloseForm, "to_account"),
        (SavingForm, "account"),
    ],
    ids=["incomes", "expenses", "transactions", "saving_close", "saving"],
)
@pytest.mark.parametrize(
    "year, titles",
    [
        (3000, ["S1"]),
        (1000, ["S1", "S2"]),
        (2000, ["S1", "S2"]),
    ],
    ids=["after_closed", "before_closed", "closed_year"],
)
def test_account_closed_in_year(main_user, form_class, field, year, titles):
    main_user.year = year

    with quiet_syncs():
        pks = {
            "S1": AccountFactory(title="S1").pk,
            "S2": AccountFactory(title="S2", closed=2000).pk,
        }

    actual = str(form_class(user=main_user, today=TODAY, data={})[field])

    assert [(value, title) for value, _, title in OPTIONS.findall(actual)] == [
        ("", PICK),
        *[(str(pks[title]), title) for title in titles],
    ]


@pytest.mark.parametrize(
    "year",
    [3000, 1000, 2000],
    ids=["after_closed", "before_closed", "closed_year"],
)
def test_transaction_to_account_lists_no_account(main_user, year):
    main_user.year = year

    with quiet_syncs():
        AccountFactory(title="S1")
        AccountFactory(title="S2", closed=2000)

    actual = str(TransactionForm(user=main_user, today=TODAY, data={})["to_account"])

    assert OPTIONS.findall(actual) == [("", " selected", PICK)]


def test_account_title_empty_slug(main_user):
    form = AccountForm(user=main_user, today=TODAY, data={"title": "...", "order": 10})

    assert form.errors == {"title": [NO_LATIN_LETTER_OR_DIGIT]}


@pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
def test_account_ignores_a_posted_journal(main_user, second_user, editing):
    obj = AccountFactory(title="Mine", journal=main_user.journal) if editing else None

    form = AccountForm(
        user=main_user,
        today=TODAY,
        instance=obj,
        data={
            "journal": second_user.journal.pk,
            "title": "Mine",
            "order": "1",
            "closed": "",
        },
    )

    assert form.is_valid()

    assert form.save().journal == main_user.journal
