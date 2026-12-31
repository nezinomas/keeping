import re
from datetime import date

import pytest

from ...core.tests.utils import (
    EXPANDS,
    NO_LATIN_LETTER_OR_DIGIT,
    NOT_A_NUMBER,
    OPTIONS,
    PICK,
    REQUIRED,
    at_least,
    field_value,
    slug_taken,
)
from ..forms import CountForm, CountTypeForm
from .factories import CountTypeFactory

TODAY = date(2000, 2, 2)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "form_class, inputs, selects",
    [
        pytest.param(
            CountForm,
            [("text", "date"), ("text", "quantity")],
            ["count_type"],
            id="count",
        ),
        pytest.param(CountTypeForm, [("text", "title")], [], id="counter"),
    ],
)
def test_form_init_fields(main_user, form_class, inputs, selects):
    form = form_class(user=main_user, today=TODAY).as_p()

    assert (
        re.findall(r'<input type="(text|number)" name="([^"]*)"', form),
        re.findall(r'<select name="([^"]*)"', form),
    ) == (inputs, selects)


@pytest.mark.parametrize(
    "field, expected",
    [
        pytest.param("date", "1997-01-01", id="date_in_the_users_year"),
        pytest.param("quantity", "1", id="quantity_one"),
    ],
)
def test_form_initial_value(main_user, field, expected):
    main_user.year = 1997

    form = CountForm(user=main_user, today=date(1974, 1, 1)).as_p()

    assert field_value(form, field) == expected


def test_form_date_widget(main_user):
    form = CountForm(user=main_user, today=TODAY)

    assert form["date"].widget_type == "datepicker"


def _count_data():
    counter = CountTypeFactory(title="Xxx")
    return (
        {"date": "1999-01-01", "count_type": counter, "quantity": 1.0},
        {"date": date(1999, 1, 1), "quantity": 1.0, "count_type": counter},
    )


def _counter_data():
    return {"title": "XXXXX"}, {"title": "XXXXX", "slug": "xxxxx"}


@pytest.mark.parametrize(
    "form_class, make",
    [
        pytest.param(CountForm, _count_data, id="count"),
        pytest.param(CountTypeForm, _counter_data, id="counter"),
    ],
)
def test_form_saves_its_data_for_its_user(main_user, form_class, make):
    data, expected = make()

    saved = form_class(user=main_user, today=TODAY, data=data).save()

    assert {field: getattr(saved, field) for field in [*expected, "user"]} == {
        **expected,
        "user": main_user,
    }


@pytest.mark.parametrize(
    "typed, stored",
    [("2,5", 2.5), ("2.5", 2.5), (" 1 0,50", 10.5), ("100", 100)],
    ids=["comma", "point", "spaces", "at_the_limit"],
)
def test_count_quantity_is_stored_as_typed(main_user, typed, stored):
    data, _ = _count_data()

    form = CountForm(user=main_user, today=TODAY, data={**data, "quantity": typed})

    assert form.errors == {}
    assert form.save().quantity == stored


@pytest.mark.parametrize(
    "typed, error",
    [
        pytest.param("0", at_least("0.1"), id="zero"),
        pytest.param("-1", at_least("0.1"), id="below_zero"),
        pytest.param("1.500,50", NOT_A_NUMBER, id="two_marks"),
    ],
)
def test_an_unusable_count_quantity_is_refused(main_user, typed, error):
    data, _ = _count_data()

    form = CountForm(user=main_user, today=TODAY, data={**data, "quantity": typed})

    assert form.errors == {"quantity": [error]}


@pytest.mark.parametrize("year", [1996, 2000])
def test_form_invalid_date(year, main_user):
    main_user.journal.first_record = date(1997, 1, 1)
    obj = CountTypeFactory(title="xxx")

    form = CountForm(
        user=main_user,
        today=date(1998, 2, 2),
        data={"date": f"{year}-01-01", "count_type": obj, "quantity": 1.0},
    )

    assert form.errors == {"date": ["Metai turi būti tarp 1997 ir 1999"]}


@pytest.mark.parametrize(
    "form_class, data, errors",
    [
        pytest.param(
            CountForm,
            {},
            {"date": [REQUIRED], "quantity": [REQUIRED], "count_type": [REQUIRED]},
            id="count_blank_data",
        ),
        pytest.param(
            CountForm,
            {"date": "1999-01-01", "quantity": 1.0},
            {"count_type": [REQUIRED]},
            id="count_no_counter",
        ),
        pytest.param(CountTypeForm, {}, {"title": [REQUIRED]}, id="counter_blank"),
    ],
)
def test_form_names_each_missing_field(main_user, form_class, data, errors):
    form = form_class(user=main_user, today=TODAY, data=data)

    assert form.errors == errors


@pytest.mark.parametrize(
    "existing, title, errors",
    [
        pytest.param(
            [],
            "---",
            [NO_LATIN_LETTER_OR_DIGIT],
            id="empty_slug",
        ),
        pytest.param(
            [],
            "Pienas ½ l",
            [EXPANDS],
            id="expanding_character",
        ),
        pytest.param(
            ["Būstas"],
            "Būstas",
            ["„Būstas“ jau yra."],
            id="identical_title_names_the_existing_one",
        ),
        pytest.param(
            ["Būstas"],
            "Bustas",
            [slug_taken("Būstas")],
            id="slug_taken",
        ),
    ],
)
def test_count_type_title_rejected(existing, title, errors, main_user):
    for existing_title in existing:
        CountTypeFactory(title=existing_title, user=main_user)

    form = CountTypeForm(user=main_user, today=TODAY, data={"title": title})

    assert form.errors == {"title": errors}


ROUTE_NAMES = [
    "none",
    "None",
    "type",
    "Type",
    "update",
    "Update",
    "delete",
    "Delete",
    "index",
    "Index",
    "data",
    "Data",
    "history",
    "History",
    "empty",
    "Empty",
]


@pytest.mark.parametrize(
    "existing, title",
    [
        # a route's name no longer collides with a Counter's address
        *[pytest.param("none", name, id=name) for name in ROUTE_NAMES],
        pytest.param("second_users", "Bustas", id="same_slug_for_second_user_is_valid"),
        pytest.param("edited", "Būstas", id="edit_keeping_its_slug-Būstas"),
        pytest.param("edited", "BŪSTAS", id="edit_keeping_its_slug-BŪSTAS"),
    ],
)
def test_a_counter_title_is_accepted(main_user, second_user, existing, title):
    # "Būstas" exists nowhere, as the second user's, or as the Counter edited
    instance = {}
    if existing == "second_users":
        CountTypeFactory(title="Būstas", user=second_user)
    if existing == "edited":
        instance = {"instance": CountTypeFactory(title="Būstas", user=main_user)}

    form = CountTypeForm(user=main_user, today=TODAY, data={"title": title}, **instance)

    assert form.is_valid()


def test_form_offers_only_the_users_own_counters(main_user, second_user):
    own = CountTypeFactory(title="T1")
    CountTypeFactory(title="T2", user=second_user)

    form = CountForm(user=main_user, today=TODAY, data={}).as_p()

    assert OPTIONS.findall(form) == [
        ("", " selected", PICK),
        (str(own.pk), "", "T1"),
    ]


def test_form_preselects_the_counter_of_its_pk(main_user):
    # T2, not the first Counter: a lost pk filter would preselect T1
    CountTypeFactory(title="T1")
    selected = CountTypeFactory(title="T2")

    form = CountForm(user=main_user, today=TODAY, counter_pk=selected.pk).as_p()

    assert f'<option value="{selected.pk}" selected>T2</option>' in form


@pytest.mark.parametrize("form_class", [CountForm, CountTypeForm])
def test_a_posted_user_is_ignored(main_user, second_user, form_class):
    count_type = CountTypeFactory(title="Yyy")
    data = {
        "title": "Xxx",
        "date": "1999-01-01",
        "quantity": 1,
        "count_type": count_type.pk,
    }

    form = form_class(
        user=main_user, today=TODAY, data={**data, "user": second_user.pk}
    )

    # save() raises on an invalid form, so its user is read only on a valid one
    assert form.save().user == main_user


def test_the_record_form_labels_its_counter_field_counter(main_user):
    # Q23.10: the Counter the Record belongs to, not a "count type"
    form = CountForm(user=main_user, today=TODAY).as_p()

    assert re.findall(r'<label for="id_count_type">([^<]*)</label>', form) == [
        "Skaitiklis:"
    ]
