import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ...core.tests.utils import (
    ATTRIBUTE,
    NOT_A_NUMBER,
    OPTIONS,
    TWO_DECIMALS,
    element,
    hook,
    parts_in_order,
    quantity_at_most,
)
from .. import models

pytestmark = pytest.mark.django_db

NOT_OVER_ZERO = "Kiekis turi būti didesnis už nulį."


@pytest.mark.parametrize(
    "drink_type, year, data, saved",
    [
        pytest.param(
            "beer",
            1999,
            {"quantity": 2.5, "option": "beer", "date": "1999-01-01"},
            ("beer", 6.25, date(1999, 1, 1)),
            id="the_posted_drink",
        ),
        # pasted, so no key has turned its comma into a point
        pytest.param(
            "beer",
            1999,
            {"quantity": "2,5", "option": "beer", "date": "1999-01-01"},
            ("beer", 6.25, date(1999, 1, 1)),
            id="a_decimal_comma",
        ),
        # either mark is a decimal one, three digits after a nought too
        pytest.param(
            "beer",
            1999,
            {"quantity": "0.500", "option": "beer", "date": "1999-01-01"},
            ("beer", 1.25, date(1999, 1, 1)),
            id="three_decimals",
        ),
        pytest.param(
            "wine",
            1999,
            {"quantity": 8, "date": "1999-01-01"},
            ("wine", 64.0, date(1999, 1, 1)),
            id="no_option_takes_the_users_drink_type",
        ),
        pytest.param(
            "beer",
            1999,
            {"quantity": 2.5, "option": "beer", "date": "1999-01-13"},
            ("beer", 6.25, date(1999, 1, 13)),
            id="the_chosen_day",
        ),
        pytest.param(
            "beer",
            2000,
            {"quantity": 2.5, "option": "beer"},
            ("beer", 6.25, date(2000, 1, 15)),
            id="no_date_takes_todays_day_in_the_header_year",
        ),
        pytest.param(
            "beer",
            1999,
            {"quantity": "10000", "option": "beer", "date": "1999-01-01"},
            ("beer", 50, date(1999, 1, 1)),
            id="at_the_limit",
        ),
        pytest.param(
            "beer",
            1999,
            {"quantity": "500", "option": "beer", "date": "1999-01-01"},
            ("beer", 2.5, date(1999, 1, 1)),
            id="a_bottle_of_beer_in_ml",
        ),
        pytest.param(
            "beer",
            1999,
            {"quantity": "150", "option": "wine", "date": "1999-01-01"},
            ("wine", 1.6, date(1999, 1, 1)),
            id="a_glass_of_wine_in_ml",
        ),
    ],
)
@time_machine.travel("1999-01-15")
def test_quick_add_post_stores_the_drink(
    client_logged, main_user, drink_type, year, data, saved
):
    main_user.drink_type = drink_type
    main_user.year = year
    main_user.save()

    response = client_logged.post(reverse("drinks:quick_add"), data)

    stored = models.Drink.objects.filter(user=main_user).values_list(
        "option", "stdav", "date"
    )
    assert (response.status_code, list(stored)) == (204, [saved])


@pytest.mark.parametrize(
    "quantity, words",
    [
        pytest.param({}, NOT_OVER_ZERO, id="missing"),
        pytest.param({"quantity": ""}, NOT_OVER_ZERO, id="empty"),
        pytest.param({"quantity": "invalid"}, NOT_A_NUMBER, id="invalid"),
        pytest.param({"quantity": "0"}, NOT_OVER_ZERO, id="zero"),
        pytest.param({"quantity": "-5"}, NOT_OVER_ZERO, id="negative"),
        # as the box posts a typed 1.500,50
        pytest.param({"quantity": "1.500.50"}, NOT_A_NUMBER, id="two_marks"),
        pytest.param({"quantity": "10.000"}, TWO_DECIMALS, id="maybe_thousands"),
        pytest.param({"quantity": "inf"}, NOT_A_NUMBER, id="infinite"),
        pytest.param({"quantity": "nan"}, NOT_A_NUMBER, id="not_a_number"),
        pytest.param({"quantity": "9" * 400}, NOT_A_NUMBER, id="too_long_for_a_float"),
    ],
)
def test_quick_add_post_unusable_quantity_returns_422(quantity, words, client_logged):
    data = {"option": "beer", "date": "1999-01-01", **quantity}

    url = reverse("drinks:quick_add")
    response = client_logged.post(url, data)

    assert (
        response.status_code,
        response.content.decode("utf-8"),
        models.Drink.objects.count(),
    ) == (422, words, 0)


@pytest.mark.parametrize("lang", ["lt", "en"])
@pytest.mark.parametrize("quantity", ["10000,5", "9" * 60])
@pytest.mark.parametrize(
    "day",
    [
        pytest.param("1999-01-01", id="a_day_in_range"),
        # the quantity's refusal is the one told, as for an unusable quantity
        pytest.param("1980-01-01", id="a_day_refused_too"),
    ],
)
@time_machine.travel("1999-01-15")
def test_quick_add_post_past_the_limit_names_the_limit(
    client_logged, main_user, day, quantity, lang
):
    main_user.journal.lang = lang
    main_user.journal.save()
    data = {"option": "beer", "date": day, "quantity": quantity}

    response = client_logged.post(reverse("drinks:quick_add"), data)

    assert (
        response.status_code,
        response.content.decode("utf-8"),
        models.Drink.objects.count(),
    ) == (422, quantity_at_most(10000, lang), 0)


@time_machine.travel("2010-01-15")
def test_quick_add_post_refused_for_its_date_names_the_date(client_logged):
    data = {"option": "beer", "date": "1980-01-01", "quantity": "1"}

    response = client_logged.post(reverse("drinks:quick_add"), data)

    assert (
        response.status_code,
        response.content.decode("utf-8"),
        models.Drink.objects.count(),
    ) == (422, "Metai turi būti tarp 1999 ir 2011", 0)


def quantity_attributes(html):
    """(name, value) of each attribute of each quick-add quantity input."""
    return [
        pair
        for tag in re.findall(r'<input type="text" name="quantity"[^>]*>', html)
        for pair in ATTRIBUTE.findall(tag)
    ]


@pytest.mark.parametrize(
    "attribute, value",
    [
        pytest.param("inputmode", "decimal", id="a_decimal_keypad"),
        # as core's DecimalCommaWidget cleans its box; the rest stays, for the view to
        # refuse
        pytest.param(
            "@keyup",
            "quantity = cleaned(quantity)",
            id="keeps_a_number",
        ),
        # a native spin button is not focusable either; the arrow keys are the path
        pytest.param("@keydown.up.prevent", "step(1)", id="up_steps_up"),
        pytest.param("@keydown.down.prevent", "step(-1)", id="down_steps_down"),
    ],
)
@pytest.mark.no_main_user
def test_the_quick_add_quantity_input_takes_a_typed_number(
    index_page, attribute, value
):
    assert [v for name, v in quantity_attributes(index_page) if name == attribute] == [
        value
    ]


def test_quick_add_quantity_arrows_step_by_drink_type(client_logged):
    # a text field has no native spinner, so the steps are drawn and driven here
    url = reverse("drinks:index")
    response = client_logged.get(url)
    html = response.content.decode("utf-8")

    arrows = re.findall(
        rf'<button type="button" {hook(r"quick-add__spin-(up|down)")}[^>]*'
        r'\s@click="step\((-?1)\)"',
        html,
    )
    assert (
        bool(
            re.search(
                rf'<div {hook("quick-add")} id="quick-add" x-data="[^"]*'
                r"steps: \{ beer: 1, wine: 50, vodka: 10, stdav: 1 \}",
                html,
            )
        ),
        arrows,
    ) == (True, [("up", "1"), ("down", "-1")])


def test_quick_add_fields_run_day_then_drink_type_then_quantity(client_logged):
    url = reverse("drinks:index")
    response = client_logged.get(url)
    html = response.content.decode("utf-8")

    fields = {
        "day": element("div", "quick-add__day"),
        "drink_type": element("div", "quick-add__type"),
        "quantity": element("input", "quick-add__qty"),
    }
    assert parts_in_order(html, fields) == ["day", "drink_type", "quantity"]


@pytest.mark.parametrize(
    "year",
    [
        pytest.param(1999, id="the_running_year"),
        pytest.param(1998, id="another_year_browsed"),
    ],
)
def test_quick_add_day_select_offers_today_and_the_four_days_before_it(
    client_logged, main_user, year
):
    main_user.year = year
    main_user.save()

    with time_machine.travel("1999-01-15"):
        html = client_logged.get(reverse("drinks:index")).content.decode("utf-8")

    day = re.search(rf"<div {hook('quick-add__day')}>.*?</select>", html, re.S)[0]
    assert OPTIONS.findall(day) == [
        ("1999-01-15", " selected", "Šiandien"),
        ("1999-01-14", "", "Vakar"),
        ("1999-01-13", "", "Trečiadienis"),
        ("1999-01-12", "", "Antradienis"),
        ("1999-01-11", "", "Pirmadienis"),
    ]
