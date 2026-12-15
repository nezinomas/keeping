import re
from datetime import date

import pytest

from ...core.tests.utils import at_least
from ..forms import (
    DrinkCompareForm,
    DrinkForm,
    DrinkTargetForm,
    QuickAddForm,
    TypicalYearForm,
)
from ..models import Drink
from .factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db

TODAY = date(1999, 1, 1)
REQUIRED = "Šis laukas yra privalomas."
DIFFERENT = "Metai turi būti skirtingi"
AT_LEAST = at_least(1974)
AT_MOST = "Įsitikinkite, kad reikšmė yra mažesnė arba lygi 2100."
WHOLE = "Įveskite pilną skaičių."


def _no_records(year):
    return f"{year} metais įrašų nėra."


@pytest.mark.parametrize(
    "form_class, shown, hidden",
    [
        pytest.param(
            DrinkForm,
            [
                '<input type="text" name="date"',
                '<input type="text" name="stdav"',
                '<select name="option"',
            ],
            ['<select name="user"', 'name="counter_type"'],
            id="drink",
        ),
        pytest.param(
            DrinkTargetForm,
            [
                '<input type="text" name="year"',
                '<input type="text" name="quantity"',
                '<select name="drink_type"',
            ],
            ['<select name="user"'],
            id="drink_target",
        ),
    ],
)
def test_init_fields(main_user, form_class, shown, hidden):
    form = form_class(user=main_user, today=TODAY).as_p()

    assert ([f for f in shown if f in form], [f for f in hidden if f in form]) == (
        shown,
        [],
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
        "[^0-9.]",
        r"^(\d*\.?\d*).*",
    ]
    assert [piece for piece in pieces if piece in element] == pieces


@pytest.mark.parametrize("typed", ["1", "1.5", "0.75", "500", "1.", ".5"])
def test_drink_quantity_accepts_every_shape_the_widget_allows(main_user, typed):
    # the keyup filter leaves digits and one dot, so a trailing or leading dot
    # is reachable and has to parse
    form = DrinkForm(
        user=main_user,
        today=TODAY,
        data={"date": "1999-01-01", "option": "beer", "stdav": typed},
    )

    assert form.is_valid(), form.errors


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


def test_drink_year_initial_value(main_user):
    main_user.year = 1998

    form = DrinkForm(user=main_user, today=date(1974, 1, 1)).as_p()

    assert '<input type="text" name="date" value="1998-01-01"' in form


def test_drink_date_widget(main_user):
    form = DrinkForm(user=main_user, today=TODAY)

    assert form["date"].widget_type == "datepicker"


def test_drink_option_initial_value(main_user):
    form = DrinkForm(user=main_user, today=TODAY).as_p()

    assert '<option value="beer" selected>Alus</option>' in form


@pytest.mark.parametrize(
    "ml, drink_type, expect_stdav, expect_converted_from_ml",
    [
        # DrinkQuantity owns the rule; one row per branch the form forwards
        pytest.param(1, "beer", 2.5, False, id="a_count_of_drinks"),
        pytest.param(500, "beer", 2.5, True, id="over_20_read_as_ml"),
        pytest.param(21, "stdav", 21, False, id="stdav_never_ml"),
    ],
)
def test_drink_form_saves_the_users_drink(
    main_user, ml, drink_type, expect_stdav, expect_converted_from_ml
):
    form = DrinkForm(
        user=main_user,
        today=TODAY,
        data={"date": "1999-01-01", "stdav": ml, "option": drink_type},
    )

    saved = form.save()

    assert (
        saved.date,
        saved.option,
        round(saved.stdav, 2),
        saved.converted_from_ml,
        saved.user,
        saved.counter_type,
    ) == (
        date(1999, 1, 1),
        drink_type,
        expect_stdav,
        expect_converted_from_ml,
        main_user,
        "drinks",
    )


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


def test_quick_add_reads_the_quantity_the_bar_posts(main_user):
    form = QuickAddForm.from_post(
        {"quantity": "2.5", "option": "beer", "date": "1999-01-01"}, main_user, TODAY
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["stdav"] == pytest.approx(6.25, rel=0.01)


@pytest.mark.parametrize(
    "post, field, expect",
    [
        pytest.param(
            {"quantity": "1", "date": "1999-01-01"},
            "option",
            "wine",
            id="option_the_users_drink_type",
        ),
        pytest.param(
            {"quantity": "1", "option": "beer"},
            "date",
            date(1999, 6, 1),
            id="date_the_header_year_on_todays_day",
        ),
    ],
)
def test_quick_add_without_a_field_falls_back(main_user, post, field, expect):
    main_user.drink_type = "wine"
    main_user.year = 1999

    form = QuickAddForm.from_post(post, main_user, date(2000, 6, 1))

    assert form.is_valid(), form.errors
    assert form.cleaned_data[field] == expect


def test_quick_add_without_a_quantity_is_invalid(main_user):
    form = QuickAddForm.from_post(
        {"option": "beer", "date": "1999-01-01"}, main_user, TODAY
    )

    assert form.errors == {"stdav": [REQUIRED]}


def test_quick_add_saves_a_drink(main_user):
    form = QuickAddForm.from_post(
        {"quantity": "1", "option": "wine", "date": "1999-01-01"}, main_user, TODAY
    )
    form.save()

    assert list(Drink.objects.values_list("date", "option", "user")) == [
        (date(1999, 1, 1), "wine", main_user.pk)
    ]


def test_drink_target_year_initial_value(main_user):
    main_user.year = 2000

    form = DrinkTargetForm(user=main_user, today=date(1974, 1, 1)).as_p()

    assert '<input type="text" name="year" value="2000"' in form


@pytest.mark.parametrize(
    "year, type, qty, expect",
    [
        (1974, "beer", 500, (1974, 2.5)),
        (1974, "wine", 750, (1974, 8)),
        (1974, "vodka", 1000, (1974, 40)),
        ("2000", "beer", 1, (2000, 0.005)),
        (2000, "beer", 1, (2000, 0.005)),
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
            {"year1": [REQUIRED, DIFFERENT], "year2": [REQUIRED, DIFFERENT]},
            id="compare-none",
        ),
        pytest.param(
            DrinkCompareForm,
            "",
            "",
            {"year1": [REQUIRED, DIFFERENT], "year2": [REQUIRED, DIFFERENT]},
            id="compare-blank",
        ),
        pytest.param(
            DrinkCompareForm,
            None,
            1111,
            {"year1": [REQUIRED, DIFFERENT], "year2": [AT_LEAST, DIFFERENT]},
            id="compare-first_none",
        ),
        pytest.param(
            DrinkCompareForm,
            "",
            1111,
            {"year1": [REQUIRED, DIFFERENT], "year2": [AT_LEAST, DIFFERENT]},
            id="compare-first_blank",
        ),
        pytest.param(
            DrinkCompareForm,
            1111,
            None,
            {"year1": [AT_LEAST, DIFFERENT], "year2": [REQUIRED, DIFFERENT]},
            id="compare-second_none",
        ),
        pytest.param(
            DrinkCompareForm,
            1111,
            "",
            {"year1": [AT_LEAST, DIFFERENT], "year2": [REQUIRED, DIFFERENT]},
            id="compare-second_blank",
        ),
        pytest.param(
            DrinkCompareForm,
            111,
            111,
            {"year1": [AT_LEAST, DIFFERENT], "year2": [AT_LEAST, DIFFERENT]},
            id="compare-too_small",
        ),
        pytest.param(
            DrinkCompareForm,
            11111,
            11111,
            {"year1": [AT_MOST, DIFFERENT], "year2": [AT_MOST, DIFFERENT]},
            id="compare-too_big",
        ),
        pytest.param(
            DrinkCompareForm,
            "xxx",
            "xxx",
            {"year1": [WHOLE, DIFFERENT], "year2": [WHOLE, DIFFERENT]},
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
            "",
            "",
            {"year_from": [REQUIRED], "year_to": [REQUIRED]},
            id="typical_year-blank",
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
        pytest.param(
            TypicalYearForm,
            "xxx",
            "xxx",
            {"year_from": [WHOLE], "year_to": [WHOLE]},
            id="typical_year-text",
        ),
    ],
)
def test_year_forms_invalid(main_user, form_class, first, second, errors):
    data = dict(zip(form_class.field_order, (first, second), strict=True))
    form = form_class(user=main_user, today=TODAY, data=data)

    assert form.errors == errors


def test_typical_year_boxes_open_on_the_users_full_span(main_user):
    # nothing is pooled until this form is submitted, so the boxes propose the
    # widest range there is rather than leaving the user to type one
    DrinkFactory(date=date(1999, 1, 1))
    DrinkFactory(date=date(2005, 1, 1))

    form = TypicalYearForm(user=main_user, today=TODAY).as_p()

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
            {
                "year1": [_no_records(2001), DIFFERENT],
                "year2": [_no_records(2001), DIFFERENT],
            },
            id="compare-same_year",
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
        pytest.param(TypicalYearForm, 2000, 2003, {}, id="typical_year-valid"),
        # pooling one year is a reading, not a mistake
        pytest.param(TypicalYearForm, 2000, 2000, {}, id="typical_year-one_year"),
        pytest.param(TypicalYearForm, 2003, 2003, {}, id="typical_year-last_year"),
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
        pytest.param(
            TypicalYearForm,
            1999,
            2003,
            {"year_from": [_no_records(1999)]},
            id="typical_year-outside",
        ),
    ],
)
def test_year_forms_clean_years_fields(main_user, form_class, first, second, errors):
    DrinkFactory(date=date(2000, 1, 1))
    DrinkFactory(date=date(2003, 1, 1))

    data = dict(zip(form_class.field_order, (first, second), strict=True))
    form = form_class(user=main_user, today=TODAY, data=data)

    assert form.errors == errors


def test_drink_filter_opens_on_the_header_year(main_user):
    main_user.year = 2000

    form = DrinkCompareForm(user=main_user, today=TODAY).as_p()

    assert '<input type="number" name="year2" value="2000"' in form
