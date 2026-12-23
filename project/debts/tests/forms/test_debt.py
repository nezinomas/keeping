from datetime import date

import pytest
from django.forms.models import model_to_dict

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import (
    ACCOUNT_CLOSED,
    OPTIONS,
    PICK,
    REQUIRED,
    TOO_SHORT_OF_3,
    too_long,
)
from ....users.tests.factories import UserFactory
from ... import forms
from .. import factories
from ..helpers import CANT_CLOSE, DEBT_FACTORIES, DEBT_TYPES

TODAY = date(2000, 2, 2)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


def test_debt_init_fields(main_user):
    form = forms.DebtForm(user=main_user, today=TODAY, debt_type="lend").as_p()

    assert '<input type="text" name="date"' in form
    assert '<select name="account"' in form
    assert '<input type="text" name="name"' in form
    assert '<input type="text" name="price"' in form
    assert '<input type="checkbox" name="closed"' in form
    assert '<textarea name="remark"' in form

    assert '<input type="hidden" name="journal"' in form
    assert '<input type="number" name="returned"' not in form


@pytest.mark.parametrize(
    "debt_type, label",
    [
        pytest.param("lend", "Paskolos gavėjas", id="lend"),
        pytest.param("borrow", "Paskolos davėjas", id="borrow"),
    ],
)
def test_debt_name_field_label(main_user, debt_type, label):
    form = forms.DebtForm(user=main_user, today=TODAY, debt_type=debt_type).as_p()

    assert f'<label for="id_name">{label}:</label>' in form


@pytest.mark.parametrize(
    "form_class, fields",
    [
        pytest.param(
            forms.DebtForm,
            [
                ("date", "Data"),
                ("account", "Sąskaita"),
                ("name", "Paskolos gavėjas"),
                ("price", "Suma"),
                ("remark", "Pastaba"),
                ("closed", "Grąžinta"),
            ],
            id="debt",
        ),
        pytest.param(
            forms.DebtReturnForm,
            [
                ("date", "Data"),
                ("account", "Sąskaita"),
                ("debt", "Paskolos gavėjas"),
                ("price", "Suma"),
                ("remark", "Pastaba"),
            ],
            id="return",
        ),
    ],
)
def test_debt_forms_label_their_fields_in_order(main_user, form_class, fields):
    form = form_class(user=main_user, today=TODAY, debt_type="lend")

    assert [(field.name, field.label) for field in form.visible_fields()] == fields


def test_debt_initial_values(main_user):
    UserFactory()

    form = forms.DebtForm(
        user=main_user, today=date(1974, 1, 1), debt_type="lend"
    ).as_p()

    assert '<input type="text" name="date" value="1999-01-01"' in form


@pytest.mark.parametrize(
    "form_class", [forms.DebtForm, forms.DebtReturnForm], ids=lambda c: c.__name__
)
def test_debt_forms_date_and_remark_widgets(main_user, form_class):
    form = form_class(user=main_user, today=TODAY, debt_type="lend")

    assert form["date"].widget_type == "datepicker"
    assert form["remark"].field.widget.attrs["rows"] == 3


@pytest.mark.parametrize(
    "form_class", [forms.DebtForm, forms.DebtReturnForm], ids=lambda c: c.__name__
)
def test_debt_forms_select_first_account(main_user, second_user, form_class):
    main_user.year = 1999
    AccountFactory(title="A0", closed=1998)
    AccountFactory(title="A1", journal=second_user.journal)
    # made before A2: the first by title is not the first made
    a3 = AccountFactory(title="A3")
    a2 = AccountFactory(title="A2")

    form = form_class(user=main_user, today=TODAY, debt_type="lend")

    assert OPTIONS.findall(str(form["account"])) == [
        ("", "", PICK),
        (str(a2.pk), " selected", "A2"),
        (str(a3.pk), "", "A3"),
    ]


@pytest.mark.parametrize(
    "name, error",
    [
        pytest.param(
            "AA",
            TOO_SHORT_OF_3.format(2),
            id="too_short",
        ),
        pytest.param(
            "A" * 101,
            too_long(100, 101),
            id="too_long",
        ),
    ],
)
def test_debt_name_length_rejected(main_user, name, error):
    form = forms.DebtForm(
        user=main_user,
        today=TODAY,
        debt_type="lend",
        data={
            "date": "1999-01-01",
            "name": name,
            "price": "1",
            "account": AccountFactory(),
        },
    )

    assert form.errors == {"name": [error]}


@pytest.mark.parametrize(
    "price, cents",
    [
        pytest.param("0.01", 1, id="point"),
        pytest.param("12,1", 1210, id="decimal_comma"),
    ],
)
def test_debt_valid_data(main_user, price, cents):
    a = AccountFactory()

    form = forms.DebtForm(
        user=main_user,
        today=TODAY,
        debt_type="lend",
        data={
            "date": "1999-01-01",
            "name": "Name",
            "price": price,
            "account": a.pk,
            "closed": False,
            "remark": "Rm",
        },
    )

    assert form.is_valid(), form.errors

    e = form.save()

    assert e.date == date(1999, 1, 1)
    assert e.price == cents
    assert e.returned == 0
    assert e.account == a
    assert e.remark == "Rm"
    assert not e.closed


@pytest.mark.parametrize(
    "posted, errors",
    [
        pytest.param("2000-03-01", {"date": [ACCOUNT_CLOSED]}, id="after_closed"),
        pytest.param("1999-12-31", {}, id="closed_year"),
    ],
)
def test_debt_date_after_the_account_closed(main_user, posted, errors):
    main_user.year = 1999
    a = AccountFactory(closed=1999)

    form = forms.DebtForm(
        user=main_user,
        today=TODAY,
        debt_type="lend",
        data={"date": posted, "name": "Name", "price": "1", "account": a.pk},
    )

    assert form.errors == errors


@pytest.mark.parametrize("year", [1996, 2001])
def test_debt_invalid_date(year, main_user):
    main_user.journal.first_record = date(1997, 1, 1)
    main_user.journal.save()
    a = AccountFactory()

    form = forms.DebtForm(
        user=main_user,
        today=date(1999, 2, 2),
        debt_type="lend",
        data={
            "date": f"{year}-01-01",
            "name": "Name",
            "price": "1",
            "account": a.pk,
            "closed": False,
            "remark": "Rm",
        },
    )

    assert form.errors == {"date": ["Metai turi būti tarp 1997 ir 2000"]}


@pytest.mark.parametrize(
    "form_class, fields",
    [
        pytest.param(forms.DebtForm, ("date", "name", "price", "account"), id="debt"),
        pytest.param(
            forms.DebtReturnForm, ("date", "debt", "account", "price"), id="return"
        ),
    ],
)
def test_form_blank_data_requires(main_user, form_class, fields):
    form = form_class(user=main_user, today=TODAY, debt_type="lend", data={})

    assert form.errors == {field: [REQUIRED] for field in fields}


def _lend_of_another_journal(second_user):
    factories.LendFactory(
        name="XXX",
        journal=second_user.journal,
        account=AccountFactory(journal=second_user.journal, title="a2"),
    )


def _borrow_of_this_journal(_second_user):
    factories.BorrowFactory(name="XXX")


@pytest.mark.parametrize(
    "hold_the_name",
    [
        pytest.param(_lend_of_another_journal, id="another_journal"),
        pytest.param(_borrow_of_this_journal, id="other_debt_type"),
    ],
)
def test_debt_name_held_elsewhere_is_free(main_user, second_user, hold_the_name):
    hold_the_name(second_user)

    form = forms.DebtForm(
        user=main_user,
        today=TODAY,
        debt_type="lend",
        data={
            "date": "1999-01-04",
            "name": "XXX",
            "account": AccountFactory(),
            "price": "12",
        },
    )

    assert form.errors == {}


@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_unique_name(main_user, debt_type):
    DEBT_FACTORIES[debt_type](name="XXX")
    obj = DEBT_FACTORIES[debt_type](name="YYY", date=date(1999, 1, 1))
    d = model_to_dict(obj)
    d["name"] = "XXX"

    form = forms.DebtForm(user=main_user, today=TODAY, debt_type=debt_type, data=d)

    assert not form.is_valid()
    assert form.errors == {"name": ["Vardas turi būti unikalus."]}


def _reopened_beside_its_name():
    factories.LendFactory(name="XXX")
    obj = factories.LendFactory(name="XXX", closed=True)
    obj.closed = False
    return obj


@pytest.mark.parametrize(
    "saved, errors",
    [
        pytest.param(
            _reopened_beside_its_name,
            {"name": ["Vardas turi būti unikalus."]},
            id="reopened_beside_an_open_debt_of_its_name",
        ),
        pytest.param(
            lambda: factories.LendFactory(name="Xxx", closed=True),
            {"closed": [CANT_CLOSE]},
            id="closed_before_it_is_returned",
        ),
    ],
)
def test_debt_form_refuses_a_saved_debt(main_user, saved, errors):
    form = forms.DebtForm(
        user=main_user, today=TODAY, debt_type="lend", data=model_to_dict(saved())
    )

    assert not form.is_valid()
    assert form.errors == errors


@pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
@pytest.mark.parametrize("price", ["abc", "0"])
def test_debt_edit_with_an_invalid_price_is_a_field_error(main_user, price, closed):
    obj = factories.LendFactory(price=10000, returned=5000, closed=closed)
    data = model_to_dict(obj) | {"price": price}

    form = forms.DebtForm(
        user=main_user, today=TODAY, debt_type="lend", instance=obj, data=data
    )

    assert list(form.errors) == ["price"]


BELOW_RETURNED = "Skola negali būti mažesnė nei grąžinta suma."


@pytest.mark.parametrize(
    "price, closed, errors",
    [
        pytest.param("50", False, {}, id="equal_to_returned"),
        pytest.param("49.99", False, {"price": [BELOW_RETURNED]}, id="below"),
        pytest.param("50", True, {}, id="closed_at_what_is_returned"),
        pytest.param(
            "49.99",
            True,
            {"closed": [CANT_CLOSE], "price": [BELOW_RETURNED]},
            id="closed_below",
        ),
    ],
)
def test_debt_edit_is_held_to_what_is_returned(main_user, price, closed, errors):
    obj = factories.LendFactory(date=date(1999, 1, 1), price=10000, returned=5000)
    data = model_to_dict(obj) | {"price": price, "closed": closed}

    form = forms.DebtForm(
        user=main_user, today=TODAY, debt_type="lend", instance=obj, data=data
    )

    assert form.errors == errors


def _debt_data(account, second_user):
    return {
        "journal": second_user.journal.pk,
        "date": "1999-01-01",
        "name": "Name",
        "price": "0.01",
        "account": account.pk,
        "closed": False,
        "remark": "Rm",
    }


@pytest.mark.parametrize(
    "instance_of",
    [
        pytest.param(lambda user, account: None, id="create"),
        pytest.param(
            lambda user, account: factories.LendFactory(
                journal=user.journal, account=account
            ),
            id="edit",
        ),
    ],
)
def test_debt_ignores_a_posted_journal(main_user, second_user, instance_of):
    a = AccountFactory(title="Mine", journal=main_user.journal)

    form = forms.DebtForm(
        user=main_user,
        today=TODAY,
        debt_type="lend",
        instance=instance_of(main_user, a),
        data=_debt_data(a, second_user),
    )

    assert form.is_valid()

    saved = form.save()
    saved.refresh_from_db()

    assert saved.journal == main_user.journal
