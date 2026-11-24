import re
from datetime import date
from pathlib import Path

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ....core.tests.utils import (
    clean_content,
    quick_add_pills,
    tab_fragment,
)
from ....expenses.models import Expense
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....plans.tests.factories import DayPlanFactory
from ...tabs import MONTH_TABS

pytestmark = pytest.mark.django_db

EXPANDED_DAY_SNAPSHOT = Path(__file__).parent / "snapshots" / "expanded_day.html"

PAGE_NAME = re.compile(
    r'<h1 class="visually-hidden"( hx-swap-oob="outerHTML:h1\.visually-hidden")?>'
    r"([^<]*)</h1>"
)
MONTHS_LINE_ITEM = re.compile(
    r'<button type="button" class="filter-line__item"( aria-current="true")?'
    r' hx-get="([^"]*)" hx-push-url="true" hx-target="#tab_content">([^<]*)</button>'
)
MONTHS = (
    "Sausis Vasaris Kovas Balandis Gegužė Birželis"
    " Liepa Rugpjūtis Rugsėjis Spalis Lapkritis Gruodis"
).split()


def _shown_month(content):
    return PAGE_NAME.search(content)[2]


@pytest.mark.parametrize(
    "url, shown",
    [
        pytest.param("/month/", "Gegužė", id="days"),
        pytest.param("/month/plan/", "Gegužė", id="plan"),
        pytest.param("/month/days/3/", "Kovas", id="a_month_picked"),
    ],
)
def test_a_month_tabs_fragment_names_the_shown_month_in_the_pages_heading(
    main_user, client_logged, url, shown
):
    main_user.month = 5
    main_user.save()

    content = tab_fragment(client_logged, url)

    assert PAGE_NAME.findall(content) == [
        (' hx-swap-oob="outerHTML:h1.visually-hidden"', shown)
    ]


def test_the_subnav_opens_dienos_at_the_remembered_month_whatever_month_is_shown(
    client_logged,
):
    content = client_logged.get(reverse("bookkeeping:month_days", args=[3])).content
    subnav = re.findall(
        r'<button\s+id="tab-(\w+)"[^>]*\shx-get="([^"]*)"', content.decode()
    )

    assert subnav == [("days", "/month/"), ("plan", "/month/plan/")]


def test_dienos_draws_the_months_line_of_the_viewed_year(main_user, client_logged):
    main_user.month = 3
    main_user.save()

    content = tab_fragment(client_logged, reverse("bookkeeping:month"))

    assert MONTHS_LINE_ITEM.findall(content) == [
        (' aria-current="true"' if month == 3 else "", f"/month/days/{month}/", name)
        for month, name in enumerate(MONTHS, start=1)
    ]


def test_planas_draws_no_months_line(client_logged):
    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)

    assert "filter-line" not in content


def test_the_month_page_offers_six_quick_add_pills_in_order(client_logged):
    content = client_logged.get(reverse("bookkeeping:month")).content.decode()

    assert quick_add_pills(content) == [
        ("button", "", f'hx-get="{reverse("expenses:new")}"', "Išlaidos"),
        ("a", "", f'href="{reverse("expenses:import")}"', "Importuoti čekį"),
        ("button", "", f'hx-get="{reverse("incomes:new")}"', "Pajamos"),
        ("button", "", f'hx-get="{reverse("savings:new")}"', "Taupymas"),
        ("button", "", f'hx-get="{reverse("transactions:new")}"', "Pervedimai"),
        (
            "button",
            "",
            f'hx-get="{reverse("drinks:new", args=["index"])}"',
            "Gertynės",
        ),
    ]
    assert 'id="month-add-buttons"' not in content


@time_machine.travel(date(1999, 12, 7), tick=False)
def test_dienos_draws_the_day_table_with_todays_day_marked(client_logged):
    content = tab_fragment(client_logged, reverse("bookkeeping:month"))

    assert re.findall(r'<table class="([^"]*)"', content) == [
        "main striped hover day-table"
    ]
    assert re.findall(r'id="row-(\d+)"\s+class="[^"]*\bcurrent-day\b', content) == ["7"]


@time_machine.travel(date(1999, 12, 4), tick=False)
def test_planas_averages_the_days_spent_up_to_today(client_logged):
    ExpenseFactory(date=date(1999, 12, 1), price=10000)

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)

    assert (
        re.search(r"Per dieną</td>\s*<td>[^<]*</td>\s*<td>([^<]*)</td>", content)[1]
        == "25,00"
    )


def _january_days(client):
    return tab_fragment(client, reverse("bookkeeping:month_days", args=[1]))


def test_view_month_day_over_budget_is_marked_as_a_loss(client_logged):
    ExpenseFactory(date=date(1999, 1, 1), price=100)

    text = _january_days(client_logged)

    assert re.search(r'<td data-sign="loss" class="day-warning[ "]', text)
    assert not re.search(r'<td\b[^>]*class="[^"]*\btable-danger\b', text)


def test_view_month_day_cells_within_budget_carry_no_sign(client_logged):
    DayPlanFactory(year=1999, month=1, price=1000000)
    ExpenseFactory(date=date(1999, 1, 1), price=1)

    text = _january_days(client_logged)
    cells = re.findall(r'<td([^>]*)class="day-(?:warning|negative)[ "]', text)

    assert cells
    assert all("data-sign" not in attrs for attrs in cells)


def test_view_month_negative_cumulative_balance_is_marked_as_a_loss(client_logged):
    ExpenseFactory(date=date(1999, 1, 1), price=100)

    text = _january_days(client_logged)

    assert re.search(r'<td data-sign="loss" class="day-negative[ "]', text)


def test_view_month_plan_table_rows_carry_their_sign(main_user, client_logged):
    main_user.month = 1
    main_user.save()
    ExpenseFactory(date=date(1999, 1, 1), price=100)

    text = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    signs = re.findall(r'<tr data-sign="(\w*)">', text)

    assert signs[:3] == ["gain", "loss", "gain"]


@pytest.mark.parametrize(
    "month, expect",
    [(1, 1), (13, 5), (0, 5)],
    ids=["a_month", "past_december", "before_january"],
)
def test_dienos_saves_the_month_it_opens(month, expect, main_user, client_logged):
    main_user.month = 5
    main_user.save()

    content = client_logged.get(
        reverse("bookkeeping:month_days", args=[month])
    ).content.decode()

    main_user.refresh_from_db()
    assert (main_user.month, _shown_month(content)) == (expect, MONTHS[expect - 1])


@pytest.mark.parametrize("tab", MONTH_TABS, ids=lambda tab: tab.name)
def test_a_month_opened_on_dienos_is_the_one_each_tab_opens_after(client_logged, tab):
    client_logged.get(reverse("bookkeeping:month_days", args=[1]))

    content = client_logged.get(tab.url).content.decode()

    assert _shown_month(content) == "Sausis"


def test_planas_leaves_the_remembered_month(main_user, client_logged):
    main_user.month = 3
    main_user.save()

    content = client_logged.get(MONTH_TABS["plan"].url).content.decode()

    main_user.refresh_from_db()
    assert (main_user.month, _shown_month(content)) == (3, "Kovas")


def _queries(client, url, count, day_of=lambda n: n):
    while Expense.objects.count() < count:
        n = Expense.objects.count() + 1
        food = ExpenseTypeFactory(title=f"Type {n}")
        ExpenseFactory(
            date=date(1999, 1, day_of(n)),
            expense_type=food,
            expense_name=ExpenseNameFactory(title=f"Name {n}", parent=food),
            attachment=f"1/1/1999.01_{n}.jpg",
        )
    with CaptureQueriesContext(connection) as ctx:
        client.get(url)
    return len(ctx)


@pytest.mark.parametrize("tab", MONTH_TABS, ids=lambda tab: tab.name)
def test_view_month_query_count_does_not_grow_with_the_expenses(
    main_user, client_logged, tab
):
    # the month each tab shows, so no request saves the user
    main_user.month = 1
    main_user.save()
    two = _queries(client_logged, tab.url, 2)

    assert _queries(client_logged, tab.url, 6) == two


def test_an_opened_day_costs_the_same_queries_for_2_expenses_as_for_6(client_logged):
    url = reverse("bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, 1)})
    two = _queries(client_logged, url, 2, day_of=lambda n: 1)

    assert _queries(client_logged, url, 6, day_of=lambda n: 1) == two


@pytest.mark.parametrize("dt", ["xx", "1970-13-01", "1970-12-32"])
def test_view_expand_day_expenses_wrong_dates(dt, client_logged):
    response = client_logged.get(f"/month/{dt}/")

    assert response.status_code == 404


def test_an_empty_opened_day_draws_its_notice_and_no_listener(client_logged):
    url = reverse("bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, 1)})
    actual = clean_content(client_logged.get(url).content.decode("utf-8"))

    assert '<div class="alert alert-warning">1999-01-01 dieną įrašų nėra</div>' in (
        actual
    )
    assert "hx-trigger" not in actual


def test_expanded_day_expenses_markup_unchanged(client_logged):
    # explicit pks: they reach the row colour and the urls, and a factory's varies
    food = ExpenseTypeFactory(pk=1, title="Food")
    drinks = ExpenseTypeFactory(pk=2, title="Drinks")
    ExpenseFactory(
        pk=1,
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Bread", parent=food),
        exception=True,
    )
    ExpenseFactory(
        pk=2,
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Milk", parent=food),
        attachment="1/1/1999.01_milk.jpg",
    )
    ExpenseFactory(
        pk=3,
        expense_type=drinks,
        expense_name=ExpenseNameFactory(title="Beer", parent=drinks),
        attachment="1/2/1999.01_beer.pdf",
    )

    url = reverse("bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, 1)})
    actual = client_logged.get(url).content.decode("utf-8")
    expected = EXPANDED_DAY_SNAPSHOT.read_text(encoding="utf-8")

    assert _without_whitespace(actual) == _without_whitespace(expected)


def _without_whitespace(html):
    return re.sub(r"\s+", " ", re.sub(r"\s*([<>])\s*", r"\1", html))


@pytest.mark.parametrize(
    "chart_type, script",
    [
        pytest.param("targets", "chart_month_targets.js", id="targets"),
        pytest.param("expenses", "chart_month_expenses.js", id="expenses"),
        pytest.param("xxx", "chart_month_expenses.js", id="unknown_is_expenses"),
    ],
)
def test_view_month_chart_loads_its_script(client_logged, chart_type, script):
    url = reverse("bookkeeping:month_chart", kwargs={"chart_type": chart_type})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.search(rf'<script\b[^>]*\bsrc="/static/js/{script}"></script>', content)


def test_view_month_chart_sends_anonymous_to_login(client):
    url = reverse("bookkeeping:month_chart", kwargs={"chart_type": "xxx"})
    response = client.get(url)

    assert response.status_code == 302
    assert response.url == f"{reverse('users:login')}?next={url}"
