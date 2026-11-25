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
OPENED_DAY_URL = reverse(
    "bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, 1)}
)
# a day row's and the total row's Taupymas cell with nothing saved
BLANK_SAVINGS = ('class="main__figure main__group-start" data-cell="empty"', "")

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


def _text(html):
    return re.sub(r"<[^>]+>", "", html).strip()


def test_the_day_table_is_a_band_headed_paper_table_opening_days_with_no_script(
    client_logged,
):
    ExpenseTypeFactory(title="Laisvalaikis")
    ExpenseTypeFactory(title="Transportas")

    content = tab_fragment(client_logged, reverse("bookkeeping:month"))
    head = re.search(r"<thead>(.*?)</thead>", content, re.S)[1]

    assert re.findall(r'<table class="([^"]*)"', content) == ["main hover day-table"]
    assert [
        [
            (" ".join(attrs.split()), _text(cell))
            for attrs, cell in re.findall(r"<th([^>]*)>(.*?)</th>", row, re.S)
        ]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", head, re.S)
    ] == [
        [
            ("", ""),
            ('colspan="2"', "Išlaidos"),
            ('class="main__group-start"', ""),
            ('class="main__group-start"', ""),
            ('colspan="2" class="main__group-start"', "Dienos planas"),
        ],
        [
            ("", "Diena"),
            ("", "Laisvalaikis"),
            ("", "Transportas"),
            ('class="main__group-start day-table__total"', "Viso"),
            ('class="main__group-start"', "Taupymas"),
            ('class="main__group-start"', "Diena"),
            ("", "Likutis"),
        ],
    ]
    assert re.findall(r"<tbody([^>]*)>", content) == [' x-data="{ open: {} }"']
    assert re.findall(r"<tfoot>\s*<tr([^>]*)>", content) == [' class="main__total"']
    assert "<script" not in re.search(r"</table>(.*)", content, re.S)[1]


def _days_marked(content, attribute):
    return [
        day
        for day, attrs in re.findall(r'<tr\s+id="row-(\d+)"([^>]*)>', content)
        if re.search(rf"(?<=\s){re.escape(attribute)}(?=\s|$)", attrs)
    ]


@time_machine.travel(date(1999, 12, 7), tick=False)
def test_dienos_draws_the_day_table_with_its_weeks_weekends_and_today(client_logged):
    content = tab_fragment(client_logged, reverse("bookkeeping:month"))

    assert {
        state: _days_marked(content, state)
        for state in ('data-day="week-start"', 'data-day="weekend"', "data-today")
    } == {
        'data-day="week-start"': ["6", "13", "20", "27"],
        'data-day="weekend"': ["4", "5", "11", "12", "18", "19", "25", "26"],
        "data-today": ["7"],
    }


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


def _day_plan_cells(text):
    """Each day's *Diena* and *Likutis* cells: their attributes and their figure."""
    rows = re.findall(r'<tr\s+id="row-(\d+)"[^>]*>(.*?)</tr>', text, re.S)
    return {
        day: [
            (attrs, _text(cell))
            for attrs, cell in re.findall(r"<td([^>]*)>(.*?)</td>", row, re.S)[-2:]
        ]
        for day, row in rows
    }


def _days_with(cells, column, state):
    return [day for day, row in cells.items() if state in row[column][0]]


def _first_figures(cells, column):
    return [cells[day][column][1] for day in ("1", "2")]


@pytest.mark.parametrize(
    "day_plan, price, over_plan, behind_plan, day_left, running_left",
    [
        pytest.param(
            0,
            100,
            ["1"],
            [str(day) for day in range(1, 32)],
            ["-1,00", "0,00"],
            ["-1,00", "-1,00"],
            id="over_plan_on_its_day_behind_plan_from_it_on",
        ),
        pytest.param(
            1000000,
            1,
            [],
            [],
            ["9.999,99", "10.000,00"],
            ["9.999,99", "19.999,99"],
            id="within_plan",
        ),
    ],
)
def test_view_month_day_table_draws_day_and_running_left_with_their_plan_states(
    client_logged, day_plan, price, over_plan, behind_plan, day_left, running_left
):
    DayPlanFactory(year=1999, month=1, price=day_plan)
    ExpenseFactory(date=date(1999, 1, 1), price=price)

    cells = _day_plan_cells(_january_days(client_logged))

    assert (
        _days_with(cells, 0, 'data-plan="over"'),
        _days_with(cells, 1, 'data-plan="behind"'),
        _days_with(cells, 0, 'data-plan="behind"')
        + _days_with(cells, 1, 'data-plan="over"'),
        _first_figures(cells, 0),
        _first_figures(cells, 1),
    ) == (over_plan, behind_plan, [], day_left, running_left)


def test_view_month_day_row_draws_each_cells_attributes_and_text(client_logged):
    DayPlanFactory(year=1999, month=1, price=0)
    ExpenseFactory(date=date(1999, 1, 1), price=100)

    row = re.search(r'id="row-1"(.*?)</tr>', _january_days(client_logged), re.S)[1]

    assert [
        (" ".join(attrs.split()), cell.strip())
        for attrs, cell in re.findall(r"<td(.*?)>(.*?)</td>", row, re.S)
    ] == [
        (
            'class="day-table__day" @click="open[1] = !open[1]"'
            f' hx-get="{OPENED_DAY_URL}" hx-target="#row-1" hx-swap="afterend"'
            ' hx-trigger="click once"',
            '01<span class="day-table__weekday">Pn</span>'
            '<i class="bi bi-chevron-right day-table__open"></i>',
        ),
        ('class="main__figure" data-cell=""', "1,00"),
        (
            'class="main__figure main__group-start day-table__total" data-cell=""',
            "1,00",
        ),
        BLANK_SAVINGS,
        (
            'class="main__figure main__group-start" data-plan="over" data-cell=""',
            "-1,00",
        ),
        ('class="main__figure" data-plan="behind" data-cell=""', "-1,00"),
    ]


@pytest.mark.parametrize(
    "seed",
    [
        pytest.param(ExpenseTypeFactory, id="empty_month"),
        pytest.param(lambda: ExpenseFactory(price=0), id="nothing_spent"),
    ],
)
def test_the_day_tables_total_row_draws_a_zero_blank(client_logged, seed):
    seed()

    foot = re.search(r"<tfoot>(.*?)</tfoot>", _january_days(client_logged), re.S)[1]

    assert [
        (" ".join(attrs.split()), cell.strip())
        for attrs, cell in re.findall(r"<t[dh](.*?)>(.*?)</t[dh]>", foot, re.S)
    ] == [
        ("", "&#8721;"),
        ('class="main__figure" data-cell="empty"', ""),
        (
            'class="main__figure main__group-start day-table__total" data-cell="empty"',
            "",
        ),
        BLANK_SAVINGS,
        ('class="main__group-start"', ""),
        ("", ""),
    ]


def test_view_month_plan_table_rows_carry_their_sign(main_user, client_logged):
    main_user.month = 1
    main_user.save()
    ExpenseFactory(date=date(1999, 1, 1), price=100)

    text = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    signs = re.findall(r'<tr data-sign="(\w*)">', text)

    assert signs[:3] == ["gain", "loss", "gain"]


@pytest.mark.parametrize(
    "path, expect",
    [
        pytest.param("/month/days/1/", 1, id="a_month"),
        pytest.param("/month/days/13/", 5, id="past_december"),
        pytest.param("/month/days/0/", 5, id="before_january"),
        pytest.param(MONTH_TABS["plan"].url, 5, id="planas_saves_none"),
    ],
)
def test_dienos_alone_saves_the_month_it_opens(path, expect, main_user, client_logged):
    main_user.month = 5
    main_user.save()

    content = client_logged.get(path).content.decode()

    main_user.refresh_from_db()
    assert (main_user.month, _shown_month(content)) == (expect, MONTHS[expect - 1])


@pytest.mark.parametrize("tab", MONTH_TABS, ids=lambda tab: tab.name)
def test_a_month_opened_on_dienos_is_the_one_each_tab_opens_after(client_logged, tab):
    client_logged.get(reverse("bookkeeping:month_days", args=[1]))

    content = client_logged.get(tab.url).content.decode()

    assert _shown_month(content) == "Sausis"


def _queries(client, url, count, day_of):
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


@pytest.mark.parametrize(
    "url, day_of",
    [
        *(pytest.param(tab.url, lambda n: n, id=tab.name) for tab in MONTH_TABS),
        pytest.param(OPENED_DAY_URL, lambda n: 1, id="an_opened_day"),
    ],
)
def test_view_month_query_count_does_not_grow_with_the_expenses(
    main_user, client_logged, url, day_of
):
    # the tabs draw the user's month: January, where _queries puts the expenses
    main_user.month = 1
    main_user.save()
    two = _queries(client_logged, url, 2, day_of=day_of)

    assert _queries(client_logged, url, 6, day_of=day_of) == two


@pytest.mark.parametrize(
    "path",
    ["/month/xx/", "/month/1970-13-01/", "/month/1970-12-32/", "/month/targets"],
    ids=["not_a_date", "date_in_month_13", "date_on_day_32", "a_chart_by_its_name"],
)
def test_a_month_path_nothing_serves_is_a_404(path, client_logged):
    response = client_logged.get(path)

    assert response.status_code == 404


def test_an_empty_opened_day_draws_its_notice_and_no_listener(client_logged):
    actual = clean_content(client_logged.get(OPENED_DAY_URL).content.decode("utf-8"))

    assert re.findall(r'<div class="day-table__list">\s*(.*?)\s*</div>', actual) == [
        '<div class="alert">1999-01-01 dieną įrašų nėra'
    ]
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

    actual = client_logged.get(OPENED_DAY_URL).content.decode("utf-8")
    expected = EXPANDED_DAY_SNAPSHOT.read_text(encoding="utf-8")

    assert _without_whitespace(actual) == _without_whitespace(expected)


def _without_whitespace(html):
    return re.sub(r"\s+", " ", re.sub(r"\s*([<>])\s*", r"\1", html))
