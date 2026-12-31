from datetime import date

import pytest

from ...accounts.tests.factories import AccountFactory
from ...core.tests.utils import (
    CONTROL,
    INVALID_CHOICE,
    NO_LATIN_LETTER_OR_DIGIT,
    OPTIONS,
    PICK,
    REQUIRED,
    account_closed,
    at_least,
    too_long,
    too_short,
)
from ..forms import IncomeForm, IncomeTypeForm
from .factories import IncomeTypeFactory

TODAY = date(2000, 2, 2)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("title", "Pajamų rūšis"),
        ("type", "Tipas"),
    ],
)
def test_income_type_form_labels(main_user, field, label):
    form = IncomeTypeForm(user=main_user, today=TODAY)

    assert form[field].label == label


def test_income_type_init_fields(main_user):
    form = IncomeTypeForm(user=main_user, today=TODAY).as_p()

    assert CONTROL.findall(form) == [
        ("input", "text", "title"),
        ("select", "", "type"),
        ("input", "hidden", "journal"),
    ]


def test_income_type_valid_data(main_user):
    form = IncomeTypeForm(
        user=main_user,
        today=TODAY,
        data={
            "title": "Title",
            "type": "other",
        },
    )

    assert form.is_valid()

    data = form.save()

    assert data.title == "Title"
    assert data.type == "other"
    assert data.journal == main_user.journal


@pytest.mark.parametrize(
    "form_class, errors",
    [
        pytest.param(
            IncomeForm,
            {
                "date": [REQUIRED],
                "price": [REQUIRED],
                "account": [REQUIRED],
                "income_type": [REQUIRED],
            },
            id="income",
        ),
        pytest.param(
            IncomeTypeForm, {"title": [REQUIRED], "type": [REQUIRED]}, id="type"
        ),
    ],
)
def test_form_blank_data_requires(main_user, form_class, errors):
    form = form_class(user=main_user, today=TODAY, data={})

    assert form.errors == errors


@pytest.mark.parametrize(
    ("title", "existing", "message"),
    [
        ("Būstas", ["Būstas"], "„Būstas“ jau yra."),
        ("...", [], NO_LATIN_LETTER_OR_DIGIT),
        (None, [], REQUIRED),
        ("a" * 255, [], too_long(100, 255)),
        ("aa", [], too_short(3, 2)),
    ],
    ids=["identical_title", "empty_slug", "null", "too_long", "too_short"],
)
def test_income_type_title_error(main_user, title, existing, message):
    for existing_title in existing:
        IncomeTypeFactory(title=existing_title)

    form = IncomeTypeForm(
        user=main_user, today=TODAY, data={"title": title, "type": "salary"}
    )

    assert form.errors == {"title": [message]}


def test_income_year_initial_value(main_user):
    main_user.year = 2004

    form = IncomeForm(user=main_user, today=date(1974, 1, 1)).as_p()

    assert '<input type="text" name="date" value="2004-01-01"' in form


def test_income_form_widgets(main_user):
    form = IncomeForm(user=main_user, today=TODAY)

    assert form["date"].widget_type == "datepicker"
    assert form["remark"].field.widget.attrs["rows"] == 3


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("date", "Data"),
        ("account", "Sąskaita"),
        ("price", "Suma"),
        ("remark", "Pastaba"),
        ("income_type", "Pajamų rūšis"),
    ],
)
def test_income_form_labels(main_user, field, label):
    form = IncomeForm(user=main_user, today=TODAY)

    assert form[field].label == label


def test_income_select_first_account(main_user, second_user):
    main_user.year = 1999
    AccountFactory(title="A0", closed=1998)
    a3 = AccountFactory(title="A3")
    a2 = AccountFactory(title="A2")
    AccountFactory(title="A1", journal=second_user.journal)

    form = IncomeForm(user=main_user, today=TODAY)

    assert OPTIONS.findall(str(form["account"])) == [
        ("", "", PICK),
        (str(a2.pk), " selected", "A2"),
        (str(a3.pk), "", "A3"),
    ]


@pytest.mark.parametrize(
    ("posted", "cents"), [(0.01, 1), ("12,1", 1210)], ids=["dot", "decimal_comma"]
)
def test_income_valid_data(main_user, posted, cents):
    a = AccountFactory()
    t = IncomeTypeFactory()

    form = IncomeForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "2000-01-01",
            "price": posted,
            "remark": "remark",
            "account": a.pk,
            "income_type": t.pk,
        },
    )

    assert form.is_valid(), form.errors

    data = form.save()

    assert data.date == date(2000, 1, 1)
    assert data.price == cents
    assert data.remark == "remark"
    assert data.account == a
    assert data.income_type == t


def test_income_price_null(main_user):
    a = AccountFactory()
    t = IncomeTypeFactory()

    form = IncomeForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "2000-01-01",
            "price": "0",
            "remark": "remark",
            "account": a.pk,
            "income_type": t.pk,
        },
    )

    assert form.errors == {"price": [at_least("0.01")]}


@pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
def test_income_type_ignores_a_posted_journal(main_user, second_user, editing):
    obj = (
        IncomeTypeFactory(title="Mine", journal=main_user.journal) if editing else None
    )

    form = IncomeTypeForm(
        user=main_user,
        today=TODAY,
        instance=obj,
        data={"journal": second_user.journal.pk, "title": "Mine", "type": "salary"},
    )

    assert form.is_valid()

    assert form.save().journal == main_user.journal


@pytest.mark.parametrize("field", ["account", "income_type"])
def test_income_rejects_an_account_or_type_of_another_journal(
    main_user, second_user, field
):
    data = {
        "date": "1999-01-01",
        "price": 0.01,
        "account": AccountFactory(title="Mine", journal=main_user.journal).pk,
        "income_type": IncomeTypeFactory(title="Mine", journal=main_user.journal).pk,
    }
    foreign = {
        "account": AccountFactory(title="Theirs", journal=second_user.journal),
        "income_type": IncomeTypeFactory(title="Theirs", journal=second_user.journal),
    }
    data[field] = foreign[field].pk

    form = IncomeForm(user=main_user, today=TODAY, data=data)

    assert form.errors == {field: [INVALID_CHOICE]}


@pytest.mark.parametrize(
    ("posted", "errors"),
    [
        ("1999-12-31", {}),
        (
            "2000-03-01",
            {"date": [account_closed("Kasa", 1999)]},
        ),
    ],
    ids=["last_open_day", "after_close"],
)
def test_income_date_is_valid_up_to_the_accounts_closed_year(main_user, posted, errors):
    main_user.year = 1999
    form = IncomeForm(
        user=main_user,
        today=TODAY,
        data={
            "date": posted,
            "price": 0.01,
            "account": AccountFactory(title="Kasa", closed=1999).pk,
            "income_type": IncomeTypeFactory().pk,
        },
    )

    assert form.errors == errors
