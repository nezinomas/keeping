from datetime import date

import pytest
from django.forms.models import model_to_dict

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import (
    CONTROL,
    OPTIONS,
    PICK,
    REQUIRED,
    account_closed,
    at_least,
    count_queries,
    too_long,
)
from ... import forms
from .. import factories
from ..helpers import CANT_CLOSE, DEBT_FACTORIES, DEBT_TYPES

TODAY = date(2000, 2, 2)

FORMS = [
    pytest.param(forms.DebtForm, id="DebtForm"),
    pytest.param(forms.DebtReturnForm, id="DebtReturnForm"),
]

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


# a Lend's label is a row of test_debt_forms_label_their_fields_in_order
@pytest.mark.parametrize(
    "form_class, field",
    [
        pytest.param(forms.DebtForm, "name", id="debt"),
        pytest.param(forms.DebtReturnForm, "debt", id="return"),
    ],
)
def test_debt_forms_name_the_lender_of_a_borrow(main_user, form_class, field):
    form = form_class(user=main_user, today=TODAY, debt_type="borrow").as_p()

    assert f'<label for="id_{field}">Paskolos davėjas:</label>' in form


@pytest.mark.parametrize(
    "form_class, controls, labels",
    [
        pytest.param(
            forms.DebtForm,
            [
                ("input", "text", "date"),
                ("select", "", "account"),
                ("input", "text", "name"),
                ("input", "text", "price"),
                ("textarea", "", "remark"),
                ("input", "checkbox", "closed"),
                ("input", "hidden", "journal"),
            ],
            ["Data", "Sąskaita", "Paskolos gavėjas", "Suma", "Pastaba", "Grąžinta"],
            id="debt",
        ),
        pytest.param(
            forms.DebtReturnForm,
            [
                ("input", "text", "date"),
                ("select", "", "account"),
                ("select", "", "debt"),
                ("input", "text", "price"),
                ("textarea", "", "remark"),
            ],
            ["Data", "Sąskaita", "Paskolos gavėjas", "Suma", "Pastaba"],
            id="return",
        ),
    ],
)
def test_debt_forms_label_their_fields_in_order(
    main_user, form_class, controls, labels
):
    form = form_class(user=main_user, today=TODAY, debt_type="lend")

    assert CONTROL.findall(form.as_p()) == controls
    assert [field.label for field in form.visible_fields()] == labels


@pytest.mark.parametrize("form_class", FORMS)
def test_debt_forms_draw_the_date_picker(main_user, form_class):
    form = form_class(user=main_user, today=TODAY, debt_type="lend")

    assert form["date"].widget_type == "datepicker"


@pytest.mark.parametrize("form_class", FORMS)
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


def test_a_name_longer_than_its_column_is_refused(main_user):
    form = _new_form(main_user, name="A" * 101)

    assert form.errors == {"name": [too_long(100, 101)]}


def _dated_form(form_class, user, today, day, account):
    # both forms' fields: each reads its own
    data = {
        "date": day,
        "name": "Name",
        "debt": factories.LendFactory(name="Jonas", date=date(1999, 1, 1)).pk,
        "price": "1",
        "account": account.pk,
    }
    return form_class(user=user, today=today, debt_type="lend", data=data)


@pytest.mark.parametrize(
    "posted, errors",
    [
        pytest.param(
            "2000-03-01", {"date": [account_closed("Kasa", 1999)]}, id="after_closed"
        ),
        pytest.param("1999-12-31", {}, id="closed_year"),
    ],
)
@pytest.mark.parametrize("form_class", FORMS)
def test_debt_forms_date_after_the_account_closed(
    main_user, form_class, posted, errors
):
    main_user.year = 1999
    account = AccountFactory(title="Kasa", closed=1999)

    form = _dated_form(form_class, main_user, TODAY, posted, account)

    assert form.errors == errors


OUT_OF_YEARS = "Metai turi būti tarp 1997 ir 2000"


@pytest.mark.parametrize(
    "form_class, year",
    [
        pytest.param(forms.DebtForm, 1996, id="debt_before"),
        pytest.param(forms.DebtForm, 2001, id="debt_after"),
        pytest.param(
            forms.DebtReturnForm, 1996, id="return_before_the_years_and_the_debt"
        ),
        pytest.param(forms.DebtReturnForm, 2001, id="return_after"),
    ],
)
def test_debt_forms_date_out_of_the_years(main_user, form_class, year):
    main_user.journal.first_record = date(1997, 1, 1)
    main_user.journal.save()

    form = _dated_form(
        form_class, main_user, date(1999, 2, 2), f"{year}-12-02", AccountFactory()
    )

    assert form.errors == {"date": [OUT_OF_YEARS]}


def test_a_debt_moved_past_the_years_and_its_return_is_refused_once(main_user):
    main_user.journal.first_record = date(1997, 1, 1)
    main_user.journal.save()
    debt = _saved_lend(closed=False)
    factories.LendReturnFactory(debt=debt, date=date(1999, 6, 1))

    form = _edit_form(main_user, debt, {"date": "2002-01-01"})

    assert form.errors == {"date": ["Metai turi būti tarp 1997 ir 2001"]}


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


def _new_form(user, **posted):
    data = {
        "date": "1999-01-04",
        "name": "XXX",
        "account": AccountFactory(),
        "price": "12",
    }
    return forms.DebtForm(user=user, today=TODAY, debt_type="lend", data=data | posted)


@pytest.mark.parametrize(
    "hold_the_name",
    [
        pytest.param(_lend_of_another_journal, id="another_journal"),
        pytest.param(_borrow_of_this_journal, id="other_debt_type"),
    ],
)
def test_debt_name_held_elsewhere_is_free(main_user, second_user, hold_the_name):
    hold_the_name(second_user)

    form = _new_form(main_user)

    assert form.errors == {}


NAME_TAKEN = {"name": ["Vardas turi būti unikalus."]}
BELOW_RETURNED = "Skola negali būti mažesnė nei grąžinta suma."


def test_a_debt_with_no_name_looks_none_up(main_user):
    named, nameless = (
        count_queries(_new_form(main_user, name=name).is_valid) for name in ("XXX", "")
    )

    assert nameless == named - 1


@pytest.mark.parametrize("closed", [False, True], ids=["by_open", "by_closed"])
@pytest.mark.parametrize("debt_type", DEBT_TYPES)
def test_debt_unique_name(main_user, debt_type, closed):
    DEBT_FACTORIES[debt_type](name="XXX", closed=closed)
    obj = DEBT_FACTORIES[debt_type](name="YYY", date=date(1999, 1, 1))
    d = model_to_dict(obj)
    d["name"] = "XXX"

    form = forms.DebtForm(user=main_user, today=TODAY, debt_type=debt_type, data=d)

    assert not form.is_valid()
    assert form.errors == NAME_TAKEN


@pytest.mark.parametrize(
    "price, errors",
    [
        pytest.param("12", {}, id="valid_price"),
        pytest.param("0", {"price": [at_least("0.01")]}, id="invalid_price"),
    ],
)
def test_a_new_debt_cannot_be_closed(main_user, price, errors):
    form = _new_form(main_user, closed=True, price=price)

    assert form.errors == {"closed": [CANT_CLOSE], **errors}


def _edit_form(user, saved, changes):
    data = model_to_dict(saved) | {"price": "100"} | changes
    return forms.DebtForm(
        user=user, today=TODAY, debt_type="lend", instance=saved, data=data
    )


def _saved_lend(closed):
    saved = factories.LendFactory(
        date=date(1999, 1, 1),
        name="XXX",
        price=100_00,
        returned=100_00,
        closed=closed,
        remark="Old",
    )
    saved.refresh_from_db()
    return saved


@pytest.mark.parametrize(
    "namesake, closed, posted, errors",
    [
        ({"name": "XXX"}, True, {"closed": False}, NAME_TAKEN),
        ({"name": "XXX", "closed": True}, True, {"closed": False}, NAME_TAKEN),
        ({"name": "XXX"}, True, {"closed": False, "name": " XXX "}, NAME_TAKEN),
        ({"name": "YYY"}, False, {"name": "YYY"}, NAME_TAKEN),
        (
            {"name": "YYY"},
            False,
            {"closed": True, "price": "101"},
            {"closed": [CANT_CLOSE]},
        ),
        ({"name": "YYY"}, True, {"closed": False, "name": "YYY"}, NAME_TAKEN),
        ({"name": "XXX"}, True, {"closed": False, "name": ""}, {"name": [REQUIRED]}),
        (
            {"name": "XXX"},
            True,
            {"closed": False, "price": "abc"},
            {"price": ["Įveskite skaičių."], **NAME_TAKEN},
        ),
        ({"name": "YYY"}, True, {"price": "101"}, {"closed": [CANT_CLOSE]}),
        (
            {"name": "YYY"},
            True,
            {"closed": False, "price": "99"},
            {"price": [BELOW_RETURNED]},
        ),
        ({"name": "YYY"}, False, {"date": ""}, {"date": [REQUIRED]}),
    ],
    ids=[
        "reopened_beside_an_open_debt_of_its_name",
        "reopened_beside_a_closed_debt_of_its_name",
        "reopened_with_its_name_padded",
        "renamed_to_an_open_debts_name",
        "closed_before_it_is_returned",
        "reopened_and_renamed_to_an_open_debts_name",
        "reopened_without_a_name",
        "reopened_beside_its_name_at_an_invalid_price",
        "left_closed_above_what_is_returned",
        "reopened_below_what_is_returned",
        "without_a_date",
    ],
)
def test_debt_form_refuses_a_saved_debt(main_user, namesake, closed, posted, errors):
    factories.LendFactory(**namesake)

    form = _edit_form(main_user, _saved_lend(closed), posted)

    assert form.errors == errors


def _open_lend_of_this_journal(_second_user):
    factories.LendFactory(name="XXX")


def _open_lend_of_another_name(_second_user):
    factories.LendFactory(name="YYY")


@pytest.mark.parametrize(
    "hold_the_name, closed, posted",
    [
        (_open_lend_of_this_journal, False, {"remark": "New"}),
        (_open_lend_of_this_journal, True, {"remark": "New"}),
        (_open_lend_of_another_name, False, {"closed": True, "name": "YYY"}),
        (_borrow_of_this_journal, True, {"closed": False}),
        (_lend_of_another_journal, True, {"closed": False}),
        (lambda _second_user: None, False, {"name": "Xxx"}),
    ],
    ids=[
        "open_beside_a_namesake_saved_before",
        "left_closed_beside_an_open_namesake",
        "closed_and_renamed_to_an_open_debts_name",
        "reopened_beside_the_other_debt_type",
        "reopened_beside_another_journal",
        "own_name_in_another_case",
    ],
)
def test_debt_form_saves_a_saved_debt(
    main_user, second_user, hold_the_name, closed, posted
):
    hold_the_name(second_user)
    saved = _saved_lend(closed)
    kept = {"name": "XXX", "closed": closed, "remark": "Old"}

    form = _edit_form(main_user, saved, posted)

    assert form.errors == {}
    form.save()
    saved.refresh_from_db()
    assert model_to_dict(saved, fields=kept) == kept | posted


@pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
@pytest.mark.parametrize(
    "price, error",
    [
        pytest.param("abc", "Įveskite skaičių.", id="no_number"),
        pytest.param("0", at_least("0.01"), id="nought"),
    ],
)
def test_debt_edit_with_an_invalid_price_is_a_field_error(
    main_user, price, error, closed
):
    obj = factories.LendFactory(
        date=date(1999, 1, 1), price=10000, returned=5000, closed=closed
    )

    form = _edit_form(main_user, obj, {"price": price})

    assert form.errors == {"price": [error]}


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

    form = _edit_form(main_user, obj, {"price": price, "closed": closed})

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
