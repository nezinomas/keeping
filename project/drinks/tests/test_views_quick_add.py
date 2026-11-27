import json
import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ...core.tests.utils import element, hook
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
        ({"tab": "index"}, "reloadIndex"),
        ({"tab": "data"}, "reloadData"),
        ({"tab": "history"}, "reloadHistory"),
        ({"tab": "trends"}, "reloadTrends"),
        ({"tab": "risk"}, "reloadRisk"),
        ({"tab": "habits"}, "reloadHabits"),
        # an unrecognised or missing tab lands on Overview
        ({"tab": "unknown"}, "reloadIndex"),
        ({}, "reloadIndex"),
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

    assert response.status_code == 422
    assert models.Drink.objects.count() == 0


def test_quick_add_get_returns_405(client_logged):
    url = reverse("drinks:quick_add")
    response = client_logged.get(url)

    assert response.status_code == 405


def quantity_input(html):
    """The quick-add quantity tag on its own, so attributes can be asserted."""
    start = html.index('<input type="text" name="quantity"')

    return html[start : html.index(">", start) + 1]


@pytest.mark.parametrize(
    "expected",
    [
        pytest.param(
            ('inputmode="decimal"',), id="quick_add_quantity_input_is_a_text_field"
        ),
        pytest.param(
            ("quantity.replace(',', '.')",),
            id="quick_add_quantity_rewrites_a_decimal_comma_on_the_model",
        ),
        # a second dot is no more parseable than a letter
        pytest.param(
            ("[^0-9.]", r"^(\d*\.?\d*).*"),
            id="quick_add_quantity_drops_what_is_not_a_number",
        ),
        # a native spin button is not focusable either; the arrow keys are the path
        pytest.param(
            ('@keydown.up.prevent="step(1)"', '@keydown.down.prevent="step(-1)"'),
            id="quick_add_quantity_steps_from_the_keyboard",
        ),
    ],
)
def test_quick_add_quantity_input_reads_a_decimal_and_steps_from_the_keyboard(
    client_logged, expected
):
    url = reverse("drinks:index")
    response = client_logged.get(url)
    tag = quantity_input(response.content.decode("utf-8"))

    assert [part for part in expected if part not in tag] == []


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
        "steps: { beer: 1, wine: 50, vodka: 10, stdav: 1 }" in html,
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
    found = sorted(
        (match.start(), field)
        for field, pattern in fields.items()
        if (match := re.search(pattern, html))
    )
    assert [field for _, field in found] == ["day", "drink_type", "quantity"]


def test_quick_add_has_a_day_select(client_logged):
    url = reverse("drinks:index")
    response = client_logged.get(url)
    html = response.content.decode("utf-8")

    assert re.search(rf'<div {hook("quick-add__day")}>\s*<select name="date"', html)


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
    assert re.findall(r'<option value="([^"]*)"( selected)?>([^<]*)</option>', day) == [
        ("1999-01-15", " selected", "Šiandien"),
        ("1999-01-14", "", "Vakar"),
        ("1999-01-13", "", "Trečiadienis"),
        ("1999-01-12", "", "Antradienis"),
        ("1999-01-11", "", "Pirmadienis"),
    ]
