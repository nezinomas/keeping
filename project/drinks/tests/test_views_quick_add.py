import json
import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ...core.tests.utils import ATTRIBUTE, OPTIONS, element, hook, parts_in_order
from .. import models

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "drink_type, data, saved",
    [
        pytest.param(
            "beer",
            {"quantity": 2.5, "option": "beer", "date": "1999-01-01"},
            ("beer", 6.25, date(1999, 1, 1)),
            id="the_posted_drink",
        ),
        pytest.param(
            "wine",
            {"quantity": 8, "date": "1999-01-01"},
            ("wine", 64.0, date(1999, 1, 1)),
            id="no_option_takes_the_users_drink_type",
        ),
        pytest.param(
            "beer",
            {"quantity": 2.5, "option": "beer", "date": "1999-01-13"},
            ("beer", 6.25, date(1999, 1, 13)),
            id="the_chosen_day",
        ),
        pytest.param(
            "beer",
            {"quantity": 2.5, "option": "beer"},
            ("beer", 6.25, date(1999, 1, 15)),
            id="no_date_takes_today",
        ),
    ],
)
@time_machine.travel("1999-01-15")
def test_quick_add_post_stores_the_drink(
    client_logged, main_user, drink_type, data, saved
):
    main_user.drink_type = drink_type
    main_user.save()

    response = client_logged.post(reverse("drinks:quick_add"), {**data, "tab": "index"})

    stored = models.Drink.objects.values_list("option", "stdav", "date")
    assert (response.status_code, list(stored)) == (204, [saved])


@pytest.mark.parametrize(
    "fields, trigger",
    [
        pytest.param({"tab": "index"}, "reloadIndex", id="index"),
        pytest.param({"tab": "data"}, "reloadData", id="data"),
        pytest.param({"tab": "history"}, "reloadHistory", id="history"),
        pytest.param({"tab": "trends"}, "reloadTrends", id="trends"),
        pytest.param({"tab": "risk"}, "reloadRisk", id="risk"),
        pytest.param({"tab": "habits"}, "reloadHabits", id="habits"),
        # an unrecognised or missing tab lands on Overview
        pytest.param({"tab": "unknown"}, "reloadIndex", id="unknown"),
        pytest.param({}, "reloadIndex", id="missing"),
    ],
)
def test_quick_add_post_reloads_the_tab_it_was_fired_from(
    fields, trigger, client_logged
):
    data = {"quantity": 2.5, "option": "beer", "date": "1999-01-01", **fields}
    url = reverse("drinks:quick_add")
    response = client_logged.post(url, data)

    assert (response.status_code, json.loads(response.headers["HX-Trigger"])) == (
        204,
        {trigger: {}},
    )


@pytest.mark.parametrize(
    "quantity",
    [
        pytest.param({}, id="missing"),
        pytest.param({"quantity": ""}, id="empty"),
        pytest.param({"quantity": "invalid"}, id="invalid"),
    ],
)
def test_quick_add_post_unusable_quantity_returns_422(quantity, client_logged):
    data = {"option": "beer", "date": "1999-01-01", "tab": "index", **quantity}

    url = reverse("drinks:quick_add")
    response = client_logged.post(url, data)

    assert (response.status_code, models.Drink.objects.count()) == (422, 0)


def quantity_attributes(html):
    """(name, value) of each attribute of each quick-add quantity input."""
    return [
        pair
        for tag in re.findall(r'<input type="text" name="quantity"[^>]*>', html)
        for pair in ATTRIBUTE.findall(tag)
    ]


@pytest.fixture(name="index_page", scope="module")
def fixture_index_page(django_db_setup, draw_once):
    with draw_once(date(1999, 1, 1)) as (_, client):
        return client.get(reverse("drinks:index")).content.decode("utf-8")


@pytest.mark.parametrize(
    "attribute, value",
    [
        pytest.param("inputmode", "decimal", id="a_decimal_keypad"),
        # a decimal comma read as a dot; a second dot no more parseable than a letter
        pytest.param(
            "@keyup",
            "quantity = quantity.replace(',', '.').replace(/[^0-9.]/g, '')"
            r".replace(/^(\d*\.?\d*).*/, '$1')",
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
