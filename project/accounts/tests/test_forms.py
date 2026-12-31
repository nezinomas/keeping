from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import partial
from typing import NamedTuple

import pytest

from ...bookkeeping.tests.factories import AccountWorthFactory
from ...bookkeeping.tests.helper import quiet_syncs
from ...core.tests.utils import (
    CONTROL,
    FUND_CLOSED,
    INVALID_CHOICE,
    NO_LATIN_LETTER_OR_DIGIT,
    OPTIONS,
    PICK,
    REQUIRED,
    account_closed,
    count_queries,
)
from ...debts.forms import DebtForm, DebtReturnForm
from ...debts.tests.factories import (
    BorrowFactory,
    BorrowReturnFactory,
    LendFactory,
    LendReturnFactory,
)
from ...expenses.forms import ExpenseForm
from ...expenses.tests.factories import ExpenseFactory, ExpenseNameFactory
from ...incomes.forms import IncomeForm
from ...incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ...savings.forms import SavingForm, SavingTypeForm
from ...savings.tests.factories import SavingFactory, SavingTypeFactory
from ...transactions.forms import SavingChangeForm, SavingCloseForm, TransactionForm
from ...transactions.tests.factories import (
    SavingChangeFactory,
    SavingCloseFactory,
    TransactionFactory,
)
from ..forms import AccountForm
from ..services.model_services import AccountModelService
from .factories import AccountFactory

TODAY = date(1999, 2, 2)

pytestmark = pytest.mark.django_db


def test_account_form_has_fields(main_user):
    form = AccountForm(user=main_user, today=TODAY).as_p()

    assert CONTROL.findall(form) == [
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


def test_an_emptied_close_year_opens_the_account(main_user):
    account = AccountFactory(closed=1999)

    _account_form(main_user, account, "").save()

    assert list(AccountModelService(main_user).items_in(2000)) == [account]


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


OUT_OF_YEARS = {"closed": ["Metai turi būti tarp 1974 ir 2050"]}


@pytest.mark.parametrize(
    "closed, errors",
    [
        ("0", OUT_OF_YEARS),
        ("-1", OUT_OF_YEARS),
        ("1973", OUT_OF_YEARS),
        ("1974", {}),
        ("2050", {}),
        ("2051", OUT_OF_YEARS),
        ("99999", OUT_OF_YEARS),
    ],
)
@pytest.mark.parametrize("form_class", [AccountForm, SavingTypeForm])
def test_a_close_year_is_one_a_balance_row_takes(main_user, form_class, closed, errors):
    # both forms' fields: each reads its own
    data = {
        "title": "Title",
        "order": 1,
        "type": "funds",
        "fee_source": "investment",
        "closed": closed,
    }

    assert form_class(user=main_user, today=TODAY, data=data).errors == errors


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
        (2001, ["S1"]),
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


def test_transaction_to_account_lists_no_account(main_user):
    main_user.year = 2000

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


MONEY_TODAY = date(2001, 6, 1)


class OwnerForm(NamedTuple):
    form: Callable
    factory: type
    # each Owner field, and what makes its Owner
    owners: dict[str, type]
    # the fields of its own a post needs
    more: Callable = dict


def _expense_fields():
    name = ExpenseNameFactory()
    return {"expense_type": name.parent.pk, "expense_name": name.pk, "quantity": 1}


FORMS = {
    "expense": OwnerForm(
        ExpenseForm, ExpenseFactory, {"account": AccountFactory}, _expense_fields
    ),
    "income": OwnerForm(
        IncomeForm,
        IncomeFactory,
        {"account": AccountFactory},
        lambda: {"income_type": IncomeTypeFactory().pk},
    ),
    "debt": OwnerForm(
        partial(DebtForm, debt_type="lend"),
        LendFactory,
        {"account": AccountFactory},
        lambda: {"name": "Jonas"},
    ),
    "return": OwnerForm(
        partial(DebtReturnForm, debt_type="lend"),
        LendReturnFactory,
        {"account": AccountFactory},
        lambda: {"debt": LendFactory(date=date(1999, 1, 1), price=100000).pk},
    ),
    "saving": OwnerForm(
        SavingForm,
        SavingFactory,
        {"account": AccountFactory, "saving_type": SavingTypeFactory},
    ),
    "transaction": OwnerForm(
        TransactionForm,
        TransactionFactory,
        {"from_account": AccountFactory, "to_account": AccountFactory},
    ),
    "sale": OwnerForm(
        SavingCloseForm,
        SavingCloseFactory,
        {"from_account": SavingTypeFactory, "to_account": AccountFactory},
    ),
    "switch": OwnerForm(
        SavingChangeForm,
        SavingChangeFactory,
        {"from_account": SavingTypeFactory, "to_account": SavingTypeFactory},
    ),
}

# the Expense form's own list is read in expenses/tests/test_forms.py
OWNER_FIELDS = [
    (name, field)
    for name, owner_form in FORMS.items()
    for field in owner_form.owners
    if name != "expense"
]
by_owner_field = pytest.mark.parametrize("name, field", OWNER_FIELDS)


def _owners(owner_form, *closed_fields):
    # first, so no Fund and account below share a pk: a lookup of the other's is seen;
    # and first by title, so a row opened on the list's first account is seen
    AccountFactory(title="A spare")
    return {
        field: factory(
            title=f"Owner {field}", closed=1999 if field in closed_fields else None
        )
        for field, factory in owner_form.owners.items()
    }


def _row(owner_form, owners):
    return owner_form.factory(date=date(1999, 6, 1), price=500, **owners)


def _data(owner_form, owners, day, **changed):
    pks = {field: owner.pk for field, owner in owners.items()}
    return {"date": day, "price": "7", **pks, **owner_form.more(), **changed}


def _chosen(select):
    return [title for _, selected, title in OPTIONS.findall(str(select)) if selected]


@pytest.mark.usefixtures("quiet_syncs")
@by_owner_field
def test_a_saved_row_opens_on_its_owner_closed_since(main_user, name, field):
    main_user.year = 2001
    row = _row(FORMS[name], _owners(FORMS[name], field))

    form = FORMS[name].form(user=main_user, today=MONEY_TODAY, instance=row)

    assert _chosen(form[field]) == [f"Owner {field}"]


@pytest.mark.usefixtures("quiet_syncs")
@pytest.mark.parametrize(
    "name, field, edited",
    [(*owner_field, True) for owner_field in OWNER_FIELDS]
    + [("income", "account", False), ("switch", "to_account", False)],
)
def test_a_row_is_stored_on_an_owner_open_in_its_posted_year(
    main_user, name, field, edited
):
    main_user.year = 2001
    owner_form = FORMS[name]
    owners = _owners(owner_form, field)
    # another year's row, on Owners of its own: the date and the Owner both move
    row = {"instance": owner_form.factory(date=date(2000, 6, 1), price=500)}
    kwargs = row if edited else {}

    form = owner_form.form(
        user=main_user,
        today=MONEY_TODAY,
        data=_data(owner_form, owners, "1999-07-01"),
        **kwargs,
    )

    assert form.errors == {}
    stored = form.save()
    stored.refresh_from_db()
    assert (stored.date, stored.price, getattr(stored, field)) == (
        date(1999, 7, 1),
        700,
        owners[field],
    )


# the refusals of a closed Fund; an account's stands under the date
FUND_REFUSALS = {
    ("saving", "saving_type"): {"date": [FUND_CLOSED]},
    ("sale", "from_account"): {"date": [FUND_CLOSED]},
    ("switch", "from_account"): {"date": [FUND_CLOSED]},
    ("switch", "to_account"): {"to_account": [FUND_CLOSED]},
}


@pytest.mark.usefixtures("quiet_syncs")
@by_owner_field
def test_a_date_after_its_owner_closed_is_refused_the_owner_still_chosen(
    main_user, name, field
):
    main_user.year = 2001
    owner_form = FORMS[name]
    owners = _owners(owner_form, field)

    form = owner_form.form(
        user=main_user, today=MONEY_TODAY, data=_data(owner_form, owners, "2000-07-01")
    )

    refusal = {"date": [account_closed(f"Owner {field}", 1999)]}
    assert form.errors == FUND_REFUSALS.get((name, field), refusal)
    assert _chosen(form[field]) == [f"Owner {field}"]


@pytest.mark.usefixtures("quiet_syncs")
@pytest.mark.parametrize(
    "posted_of",
    [
        pytest.param(lambda theirs: theirs.pk, id="another_journals"),
        pytest.param(lambda theirs: "abc", id="unreadable"),
    ],
)
@pytest.mark.parametrize(
    "name, field",
    {"income": "account", "debt": "account", "switch": "to_account"}.items(),
)
def test_an_owner_never_offered_is_refused(
    main_user, second_user, name, field, posted_of
):
    main_user.year = 2001
    owner_form = FORMS[name]
    owners = _owners(owner_form)
    theirs = owner_form.owners[field](title="Theirs", journal=second_user.journal)
    data = _data(owner_form, owners, "1999-07-01", **{field: posted_of(theirs)})

    form = owner_form.form(user=main_user, today=MONEY_TODAY, data=data)

    assert form.errors == {field: [INVALID_CHOICE]}
    assert "Theirs" not in [title for _, _, title in OPTIONS.findall(str(form[field]))]


@pytest.mark.usefixtures("quiet_syncs")
@pytest.mark.parametrize(
    "name, message",
    [
        pytest.param(name, "Metai turi būti tarp 1999 ir 2002", id=name)
        for name in ("debt", "return", "saving", "transaction", "sale", "switch")
    ]
    + [
        pytest.param(name, "Metai negali būti vėlesni nei 2002", id=name)
        for name in ("expense", "income")
    ],
)
def test_a_date_refused_for_its_year_is_refused_once(main_user, name, message):
    owner_form = FORMS[name]
    owners = _owners(owner_form, *owner_form.owners)

    form = owner_form.form(
        user=main_user, today=MONEY_TODAY, data=_data(owner_form, owners, "2003-01-01")
    )

    assert form.errors == {"date": [message]}


@pytest.mark.usefixtures("quiet_syncs")
def test_a_new_moves_lists_follow_its_posted_year(main_user):
    main_user.year = 2001
    for title, closed in (("Past", 1998), ("From", 1999), ("To", 1999), ("Open", None)):
        AccountFactory(title=title, closed=closed)
    from_account = AccountFactory(title="Source")

    form = TransactionForm(
        user=main_user,
        today=MONEY_TODAY,
        data={"date": "1999-07-01", "from_account": from_account.pk},
    )

    listed = {
        field: [title for _, _, title in OPTIONS.findall(str(form[field]))]
        for field in ("from_account", "to_account")
    }
    assert listed == {
        "from_account": [PICK, "From", "Open", "Source", "To"],
        "to_account": [PICK, "From", "Open", "To"],
    }


# the one query is the default account's, or the Fund's close box
@pytest.mark.usefixtures("quiet_syncs")
@pytest.mark.parametrize(
    "name, queries",
    {
        "income": 1,
        "debt": 1,
        "return": 1,
        "saving": 1,
        "transaction": 0,
        "sale": 1,
        "switch": 1,
    }.items(),
)
def test_a_saved_rows_form_opens_without_reading_its_lists(
    main_user, django_assert_num_queries, name, queries
):
    row = _row(FORMS[name], _owners(FORMS[name]))

    with django_assert_num_queries(queries):
        FORMS[name].form(user=main_user, today=MONEY_TODAY, instance=row)
