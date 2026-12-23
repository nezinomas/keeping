from datetime import date

import pytest

from ...core.tests.utils import (
    INVALID_CHOICE,
    NO_AMOUNT,
    NO_LATIN_LETTER_OR_DIGIT,
    REQUIRED,
    at_least,
    too_long,
    too_short,
)
from ..forms import PensionForm, PensionTypeForm
from .factories import PensionTypeFactory

TODAY = date(1999, 2, 2)

pytestmark = pytest.mark.django_db


def test_pension_type_init_fields(main_user):
    form = PensionTypeForm(user=main_user, today=TODAY).as_p()

    assert '<input type="text" name="title"' in form
    assert ">Fondo pavadinimas:</label>" in form
    assert '<input type="hidden" name="journal"' in form
    assert '<select name="journal"' not in form
    assert 'name="closed"' not in form


def test_pension_type_valid_data(main_user):
    form = PensionTypeForm(
        user=main_user,
        today=TODAY,
        data={
            "title": "Title",
        },
    )

    assert form.is_valid()

    data = form.save()

    assert data.title == "Title"
    assert data.journal == main_user.journal


@pytest.mark.parametrize(
    ("data", "existing", "message"),
    [
        ({"title": "Būstas"}, ["Būstas"], "„Būstas“ jau yra."),
        ({"title": "..."}, [], NO_LATIN_LETTER_OR_DIGIT),
        ({}, [], REQUIRED),
        ({"title": None}, [], REQUIRED),
        ({"title": "a" * 255}, [], too_long(100, 255)),
        ({"title": "aa"}, [], too_short(3, 2)),
    ],
    ids=["identical_title", "empty_slug", "blank", "null", "too_long", "too_short"],
)
def test_pension_type_title_error(main_user, data, existing, message):
    for existing_title in existing:
        PensionTypeFactory(title=existing_title)

    form = PensionTypeForm(user=main_user, today=TODAY, data=data)

    assert form.errors == {"title": [message]}


def test_pension_init_fields(main_user):
    form = PensionForm(user=main_user, today=TODAY).as_p()

    assert '<input type="text" name="date"' in form
    assert '<select name="pension_type"' in form
    assert '<input type="text" name="price"' in form
    assert '<input type="text" name="fee"' in form
    assert '<textarea name="remark"' in form


@pytest.mark.parametrize(
    ("field", "label"),
    [
        ("date", "Data"),
        ("pension_type", "Fondas"),
        ("price", "Suma"),
        ("fee", "Mokestis"),
        ("remark", "Pastaba"),
    ],
)
def test_pension_form_labels(main_user, field, label):
    form = PensionForm(user=main_user, today=TODAY)

    assert form[field].label == label


@pytest.mark.parametrize(
    "posted, price, fee",
    [
        ({"price": 0.01}, 1, 0),
        ({"fee": 0.01}, 0, 1),
        ({"price": "0.01", "fee": ""}, 1, 0),
        ({"price": "", "fee": "0.01"}, 0, 1),
        ({"price": 0.01, "fee": 0.01}, 1, 1),
        ({"price": "12,1", "fee": "0,55"}, 1210, 55),
    ],
    ids=["no_fee", "no_price", "empty_fee", "empty_price", "both", "decimal_comma"],
)
def test_pension_saves_price_and_fee_in_cents(main_user, posted, price, fee):
    t = PensionTypeFactory()

    form = PensionForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "2000-01-01",
            "remark": "remark",
            "pension_type": t.pk,
            **posted,
        },
    )
    assert form.is_valid()

    data = form.save()
    data.refresh_from_db()

    assert data.date == date(2000, 1, 1)
    assert data.price == price
    assert data.fee == fee
    assert data.remark == "remark"
    assert data.pension_type.title == t.title


@pytest.mark.parametrize("year", [1996, 2001])
def test_pension_invalid_date(main_user, year):
    main_user.journal.first_record = date(1997, 1, 1)
    main_user.journal.save()
    t = PensionTypeFactory()

    form = PensionForm(
        user=main_user,
        today=TODAY,
        data={
            "date": f"{year}-01-01",
            "price": "1.0",
            "fee": "0.0",
            "remark": "remark",
            "pension_type": t.pk,
        },
    )

    assert form.errors == {"date": ["Metai turi būti tarp 1997 ir 2000"]}


def test_pension_initial_date_is_today_in_the_users_year(main_user):
    main_user.year = 2003

    form = PensionForm(user=main_user, today=date(2005, 3, 4)).as_p()

    assert '<input type="text" name="date" value="2003-03-04"' in form


def test_pension_date_widget(main_user):
    form = PensionForm(user=main_user, today=TODAY)

    assert form["date"].widget_type == "datepicker"


def test_pension_blank_data(main_user):
    form = PensionForm(user=main_user, today=TODAY, data={})

    assert form.errors == {
        "date": [REQUIRED],
        "price": [NO_AMOUNT],
        "fee": [NO_AMOUNT],
        "pension_type": [REQUIRED],
    }


NOT_NEGATIVE = at_least(0)


@pytest.mark.parametrize(
    "posted, errors",
    [
        ({"price": "0", "fee": "0"}, {"price": [NO_AMOUNT], "fee": [NO_AMOUNT]}),
        ({"price": "-10"}, {"price": [NOT_NEGATIVE, NO_AMOUNT], "fee": [NO_AMOUNT]}),
        ({"fee": "-10"}, {"price": [NO_AMOUNT], "fee": [NOT_NEGATIVE, NO_AMOUNT]}),
    ],
    ids=["zero", "negative_price", "negative_fee"],
)
def test_pension_price_and_fee_need_a_positive_one(main_user, posted, errors):
    t = PensionTypeFactory()

    form = PensionForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "2000-01-01",
            "remark": "remark",
            "pension_type": t.pk,
            **posted,
        },
    )

    assert form.errors == errors


@pytest.mark.parametrize("editing", [False, True], ids=["create", "edit"])
def test_pension_type_ignores_a_posted_journal(main_user, second_user, editing):
    obj = (
        PensionTypeFactory(title="Mine", journal=main_user.journal) if editing else None
    )

    form = PensionTypeForm(
        user=main_user,
        today=TODAY,
        instance=obj,
        data={"journal": second_user.journal.pk, "title": "Mine"},
    )

    assert form.is_valid()

    assert form.save().journal == main_user.journal


def test_pension_rejects_a_type_of_another_journal(main_user, second_user):
    form = PensionForm(
        user=main_user,
        today=TODAY,
        data={
            "date": "1999-01-01",
            "price": 0.01,
            "pension_type": PensionTypeFactory(
                title="Theirs", journal=second_user.journal
            ).pk,
        },
    )

    assert form.errors == {"pension_type": [INVALID_CHOICE]}
