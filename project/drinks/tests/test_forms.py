import re
from datetime import date

import pytest

from ...core.tests.utils import (
    NOT_A_NUMBER,
    REQUIRED,
    TWO_DECIMALS,
    at_least,
    at_most,
)
from ..forms import (
    DrinkCompareForm,
    DrinkForm,
    DrinkTargetForm,
    TypicalYearForm,
)
from .factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db

TODAY = date(1999, 1, 1)
DIFFERENT = "Metai turi būti skirtingi"
AT_LEAST = at_least(1974)
AT_MOST = at_most(2100)
WHOLE = "Įveskite pilną skaičių."


def _no_records(year):
    return f"{year} metais įrašų nėra."


@pytest.mark.parametrize(
    "form_class, shown",
    [
        pytest.param(
            DrinkForm,
            [
                '<input type="text" name="date"',
                '<input type="text" name="stdav"',
                '<select name="option"',
            ],
            id="drink",
        ),
        pytest.param(
            DrinkTargetForm,
            [
                '<input type="text" name="year"',
                '<input type="text" name="quantity"',
                '<select name="drink_type"',
            ],
            id="drink_target",
        ),
    ],
)
def test_init_fields(main_user, form_class, shown):
    form = form_class(user=main_user, today=TODAY).as_p()

    assert ([f for f in shown if f in form], '<select name="user"' in form) == (
        shown,
        False,
    )


@pytest.mark.parametrize(
    "form_class, field",
    [(DrinkForm, "stdav"), (DrinkTargetForm, "quantity")],
)
def test_quantity_rewrites_a_decimal_comma(main_user, form_class, field):
    form = form_class(user=main_user, today=TODAY).as_p()

    (element,) = re.findall(rf'<input[^>]*name="{field}"[^>]*>', form)
    pieces = [
        'inputmode="decimal"',
        "@keyup=",
        "$el.value.replace(",
        "/[\\s€]/g",
    ]
    assert [piece for piece in pieces if piece in element] == pieces


@pytest.mark.parametrize("typed", ["1.", ".5"])
def test_drink_quantity_accepts_a_dot_at_either_end(main_user, typed):
    form = DrinkForm(
        user=main_user,
        today=TODAY,
        data={"date": "1999-01-01", "option": "beer", "stdav": typed},
    )

    assert form.is_valid(), form.errors


@pytest.mark.parametrize(
    "form_class, field",
    [(DrinkForm, "stdav"), (DrinkTargetForm, "quantity")],
)
def test_a_quantity_with_two_marks_is_refused(main_user, form_class, field):
    form = form_class(user=main_user, today=TODAY, data={field: "1.500.50"})

    assert form.errors[field] == [NOT_A_NUMBER]


# 1.500 may be a thousand and a half: the page groups thousands so
@pytest.mark.parametrize(
    "typed", ["10.000", "1.500", "1,500", "1 0.000", "+1.500", "01.500"]
)
@pytest.mark.parametrize(
    "form_class, field",
    [(DrinkForm, "stdav"), (DrinkTargetForm, "quantity")],
)
def test_a_quantity_that_may_be_thousands_is_refused(
    main_user, form_class, field, typed
):
    form = form_class(user=main_user, today=TODAY, data={field: typed})

    assert form.errors[field] == [TWO_DECIMALS]


# stored before 1.125 was refused
@pytest.mark.parametrize(
    "form_class, factory, field, others",
    [
        pytest.param(
            DrinkForm,
            DrinkFactory,
            "stdav",
            {"date": "1999-01-01", "option": "stdav"},
            id="drink",
        ),
        pytest.param(
            DrinkTargetForm,
            DrinkTargetFactory,
            "quantity",
            {"year": 1999, "drink_type": "stdav"},
            id="target",
        ),
    ],
)
def test_a_stored_third_decimal_is_saved_untouched(
    main_user, form_class, factory, field, others
):
    kind = "option" if field == "stdav" else "drink_type"
    row = factory(user=main_user, **{field: 1.125, kind: "stdav"})
    opened = str(form_class(instance=row, user=main_user, today=TODAY)[field].value())

    data = others | {field: opened}
    form = form_class(data=data, instance=row, user=main_user, today=TODAY)

    assert (form.errors, getattr(form.save(), field)) == ({}, 1.125)


@pytest.mark.parametrize(
    "typed, read",
    [("0.125", 0.125), ("0,5", 0.5), ("1.25", 1.25), ("1500,50", 1500.5)],
)
def test_a_quantity_with_a_decimal_mark_is_read(main_user, typed, read):
    data = {"year": 1999, "drink_type": "beer", "quantity": typed}
    form = DrinkTargetForm(user=main_user, today=TODAY, data=data)

    assert (form.errors, form.cleaned_data["quantity"]) == ({}, read)


@pytest.mark.parametrize(
    "form_class, field, expected",
    [
        pytest.param(
            DrinkForm,
            "stdav",
            [
                "1 Alus = 0.5L",
                "1 Vynas = 0.75L",
                "1 Degtinė = 1L",
                "",
                "Įvedus daugiau nei 20, bus manoma kad tai yra mililitrai.",
            ],
            id="drink_stdav",
        ),
        # the target's quantity reads in the unit its drink type counts
        pytest.param(
            DrinkTargetForm,
            "quantity",
            [
                "<b>ml</b> - jei gėrimo tipas yra Alus / Vynas / Degtinė",
                "<b>vnt</b> - jei gėrimo tipas yra Std Av",
            ],
            id="target_quantity",
        ),
    ],
)
def test_drink_help_text(main_user, form_class, field, expected):
    form = form_class(user=main_user, today=TODAY).as_p()

    (help_text,) = re.findall(
        rf'<span\b[^>]*id="id_{field}_helptext"[^>]*>(.*?)</span>', form, re.S
    )
    assert [line.strip() for line in help_text.split("<br>")] == expected


def test_drink_date_widget(main_user):
    form = DrinkForm(user=main_user, today=TODAY)

    assert form["date"].widget_type == "datepicker"


def test_drink_option_initial_value(main_user):
    form = DrinkForm(user=main_user, today=TODAY).as_p()

    assert '<option value="beer" selected>Alus</option>' in form


@pytest.mark.parametrize(
    "day, ml, drink_type, expect_stdav, expect_converted_from_ml",
    [
        # DrinkQuantity owns the rule; one row per branch the form forwards
        pytest.param(TODAY, 1, "beer", 2.5, False, id="a_count_of_drinks"),
        pytest.param(TODAY, 500, "beer", 2.5, True, id="over_20_read_as_ml"),
        pytest.param(TODAY, 21, "stdav", 21, False, id="stdav_never_ml"),
        pytest.param(date(1999, 1, 2), 1, "beer", 2.5, False, id="dated_after_today"),
    ],
)
def test_drink_form_saves_the_users_drink(
    main_user, day, ml, drink_type, expect_stdav, expect_converted_from_ml
):
    form = DrinkForm(
        user=main_user,
        today=TODAY,
        data={"date": day.isoformat(), "stdav": ml, "option": drink_type},
    )

    saved = form.save()

    assert (
        saved.date,
        saved.option,
        round(saved.stdav, 2),
        saved.converted_from_ml,
        saved.user,
    ) == (
        day,
        drink_type,
        expect_stdav,
        expect_converted_from_ml,
        main_user,
    )


@pytest.mark.parametrize("qty", ["0", "-1"], ids=["zero", "below_zero"])
def test_drink_quantity_must_be_at_least_a_tenth(main_user, qty):
    form = DrinkForm(
        user=main_user,
        today=TODAY,
        data={"date": "1999-01-01", "option": "beer", "stdav": qty},
    )

    assert form.errors == {"stdav": [at_least("0.1")]}


@pytest.mark.parametrize("year", [1997, 2001])
def test_drink_invalid_date(main_user, year):
    main_user.journal.first_record = date(1998, 5, 5)

    form = DrinkForm(
        user=main_user,
        today=date(1999, 2, 2),
        data={"date": f"{year}-01-01", "stdav": 1.0, "option": "beer"},
    )

    assert form.errors == {"date": ["Metai turi būti tarp 1998 ir 2000"]}


@pytest.mark.parametrize(
    "form_class, fields",
    [
        pytest.param(DrinkForm, ["date", "option", "stdav"], id="drink"),
        pytest.param(
            DrinkTargetForm, ["year", "drink_type", "quantity"], id="drink_target"
        ),
    ],
)
def test_blank_data(main_user, form_class, fields):
    form = form_class(user=main_user, today=TODAY, data={})

    assert form.errors == dict.fromkeys(fields, [REQUIRED])


@pytest.mark.parametrize(
    "year, type, qty, expect",
    [
        (1974, "beer", 500, (1974, 2.5)),
        (1974, "wine", 750, (1974, 8)),
        (1974, "vodka", 1000, (1974, 40)),
        (2000, "beer", 1, (2000, 0.005)),
        (2000, "beer", "€ 1 500,50", (2000, 7.5025)),
        pytest.param(2000, "stdav", 0.5, (2000, 0.5), id="just_above_zero"),
    ],
)
def test_drink_target_valid_data(main_user, year, type, qty, expect):
    form = DrinkTargetForm(
        user=main_user,
        today=TODAY,
        data={"year": year, "quantity": qty, "drink_type": type},
    )

    assert form.errors == {}
    saved = form.save()
    assert (saved.year, saved.quantity, saved.user) == (*expect, main_user)


@pytest.mark.parametrize(
    "qty", [pytest.param(0, id="zero"), pytest.param(-1, id="below_zero")]
)
def test_drink_target_quantity_must_be_above_zero(main_user, qty):
    # a set Limit cannot carry 0 (DailyLimit raises), so the target cannot either
    form = DrinkTargetForm(
        user=main_user,
        today=TODAY,
        data={"year": 2000, "quantity": qty, "drink_type": "beer"},
    )

    assert form.errors == {"quantity": ["Kiekis turi būti didesnis už nulį."]}


def test_drink_target_year_validation(main_user):
    DrinkTargetFactory(year=1999)

    form = DrinkTargetForm(
        user=main_user,
        today=TODAY,
        data={"year": 1999, "quantity": 200, "drink_type": "beer"},
    )

    assert form.errors == {"year": ["1999 metai jau turi tikslą."]}


@pytest.mark.parametrize(
    ("form_class", "data"),
    [
        (DrinkForm, {"date": "1999-01-01", "stdav": 1.0, "option": "beer"}),
        (DrinkTargetForm, {"year": 2000, "quantity": 1, "drink_type": "beer"}),
    ],
    ids=["drink", "drink_target"],
)
def test_a_posted_user_is_ignored(main_user, second_user, form_class, data):
    form = form_class(
        user=main_user, today=TODAY, data={**data, "user": second_user.pk}
    )

    assert form.is_valid()

    assert form.save().user == main_user


@pytest.mark.parametrize(
    "form_class, fields",
    [
        (DrinkCompareForm, ["year1", "year2"]),
        (TypicalYearForm, ["year_from", "year_to"]),
    ],
)
def test_year_forms_init_fields(main_user, form_class, fields):
    form = form_class(user=main_user, today=TODAY).as_p()

    assert re.findall(r'<input type="number" name="(\w+)"', form) == fields


@pytest.mark.parametrize(
    "form_class, first, second, errors",
    [
        pytest.param(
            DrinkCompareForm,
            None,
            None,
            {"year1": [REQUIRED], "year2": [REQUIRED]},
            id="compare-none",
        ),
        pytest.param(
            DrinkCompareForm,
            None,
            1111,
            {"year1": [REQUIRED], "year2": [AT_LEAST]},
            id="compare-first_none",
        ),
        pytest.param(
            DrinkCompareForm,
            1111,
            None,
            {"year1": [AT_LEAST], "year2": [REQUIRED]},
            id="compare-second_none",
        ),
        pytest.param(
            DrinkCompareForm,
            11111,
            11111,
            {"year1": [AT_MOST], "year2": [AT_MOST]},
            id="compare-too_big",
        ),
        pytest.param(
            DrinkCompareForm,
            "xxx",
            "xxx",
            {"year1": [WHOLE], "year2": [WHOLE]},
            id="compare-text",
        ),
        pytest.param(
            TypicalYearForm,
            None,
            None,
            {"year_from": [REQUIRED], "year_to": [REQUIRED]},
            id="typical_year-none",
        ),
        pytest.param(
            TypicalYearForm,
            None,
            2000,
            {"year_from": [REQUIRED], "year_to": [_no_records(2000)]},
            id="typical_year-first_none",
        ),
        pytest.param(
            TypicalYearForm,
            2000,
            "",
            {"year_from": [_no_records(2000)], "year_to": [REQUIRED]},
            id="typical_year-second_blank",
        ),
        pytest.param(
            TypicalYearForm,
            111,
            111,
            {"year_from": [AT_LEAST], "year_to": [AT_LEAST]},
            id="typical_year-too_small",
        ),
        pytest.param(
            TypicalYearForm,
            11111,
            11111,
            {"year_from": [AT_MOST], "year_to": [AT_MOST]},
            id="typical_year-too_big",
        ),
    ],
)
def test_year_forms_invalid(main_user, form_class, first, second, errors):
    data = dict(zip(form_class.field_order, (first, second), strict=True))
    form = form_class(user=main_user, today=TODAY, data=data)

    assert form.errors == errors


def test_typical_year_boxes_open_on_the_widest_pooled_range(main_user):
    # nothing is pooled until this form is submitted, so the boxes propose the
    # widest range there is rather than leaving the user to type one
    DrinkFactory(date=date(1999, 1, 1))
    DrinkFactory(date=date(2005, 1, 1))
    DrinkFactory(date=date(2006, 1, 1))  # dated ahead of today: no records yet

    form = TypicalYearForm(user=main_user, today=date(2005, 6, 1)).as_p()

    assert 'name="year_from" value="1999"' in form
    assert 'name="year_to" value="2005"' in form


@pytest.mark.parametrize(
    "form_class, first, second, errors",
    [
        pytest.param(
            DrinkCompareForm,
            2000,
            2001,
            {"year2": [_no_records(2001)]},
            id="compare-second_empty",
        ),
        pytest.param(
            DrinkCompareForm,
            2001,
            2001,
            {"year1": [_no_records(2001)], "year2": [_no_records(2001)]},
            id="compare-same_year",
        ),
        pytest.param(
            DrinkCompareForm,
            2000,
            2000,
            {"year1": [DIFFERENT], "year2": [DIFFERENT]},
            id="compare-same_real_year",
        ),
        pytest.param(
            DrinkCompareForm,
            2001,
            2002,
            {"year1": [_no_records(2001)], "year2": [_no_records(2002)]},
            id="compare-both_empty",
        ),
        pytest.param(
            DrinkCompareForm,
            2002,
            2003,
            {"year1": [_no_records(2002)]},
            id="compare-first_empty",
        ),
        pytest.param(DrinkCompareForm, 2000, 2003, {}, id="compare-valid"),
        pytest.param(DrinkCompareForm, 2003, 2000, {}, id="compare-reversed"),
        pytest.param(TypicalYearForm, 2000, 2003, {}, id="typical_year-valid"),
        # pooling one year is a reading, not a mistake
        pytest.param(TypicalYearForm, 2000, 2000, {}, id="typical_year-one_year"),
        # reversed, reported as such and never silently swapped
        pytest.param(
            TypicalYearForm,
            2003,
            2000,
            {"year_from": ["Metai turi būti didėjimo tvarka"]},
            id="typical_year-reversed",
        ),
        pytest.param(
            TypicalYearForm,
            2004,
            2003,
            {"year_from": [_no_records(2004)]},
            id="typical_year-reversed_from_empty",
        ),
        pytest.param(
            TypicalYearForm,
            2003,
            2001,
            {"year_to": [_no_records(2001)]},
            id="typical_year-reversed_to_empty",
        ),
        pytest.param(
            TypicalYearForm,
            2001,
            2003,
            {"year_from": [_no_records(2001)]},
            id="typical_year-from_empty",
        ),
        pytest.param(
            TypicalYearForm,
            2000,
            2002,
            {"year_to": [_no_records(2002)]},
            id="typical_year-to_empty",
        ),
    ],
)
def test_year_forms_clean_years_fields(main_user, form_class, first, second, errors):
    DrinkFactory(date=date(2000, 1, 1))
    DrinkFactory(date=date(2003, 1, 1))

    data = dict(zip(form_class.field_order, (first, second), strict=True))
    form = form_class(user=main_user, today=date(2003, 1, 1), data=data)

    assert form.errors == errors


@pytest.mark.parametrize(
    "form_class, field",
    [
        pytest.param(DrinkCompareForm, "year2", id="compare"),
        pytest.param(TypicalYearForm, "year_to", id="typical_year"),
    ],
)
def test_year_forms_refuse_a_year_whose_drinks_are_all_ahead(
    main_user, form_class, field
):
    DrinkFactory(date=date(2000, 1, 1))
    DrinkFactory(date=date(2003, 1, 2))

    data = dict(zip(form_class.field_order, (2000, 2003), strict=True))
    form = form_class(user=main_user, today=date(2003, 1, 1), data=data)

    assert form.errors == {field: [_no_records(2003)]}
