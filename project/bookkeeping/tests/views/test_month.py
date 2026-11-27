import re
from datetime import date

import pytest
import time_machine
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import (
    clean_content,
    delta_stat_cards,
    element,
    hook,
    hooks_of,
    split_class,
    tab_fragment,
)
from ....expenses.models import Expense
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.tests.factories import IncomeFactory
from ....plans.tests.factories import (
    DayPlanFactory,
    ExpensePlanFactory,
    IncomePlanFactory,
)
from ....savings.tests.factories import SavingTypeFactory
from ...tabs import MONTH_TABS
from ..helper import inside_div, script_json
from ..signals.helpers import buy

pytestmark = pytest.mark.django_db

OPENED_DAY_URL = reverse(
    "bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, 1)}
)
# the classes of a day table's cell the skin reads
DAY_CELL_HOOKS = (
    "day-table__day",
    "day-table__total",
    "main__figure",
    "main__group-start",
)
FIGURE_HOOKS = ("main__figure",)
GROUP_FIGURE_HOOKS = ("main__figure", "main__group-start")
TOTAL_FIGURE_HOOKS = ("day-table__total", "main__figure")
# a day row's and the total row's Taupymas cell with nothing saved
BLANK_SAVINGS = (GROUP_FIGURE_HOOKS, 'data-cell="empty"', "")

PAGE_NAME = re.compile(
    rf"<h1 {hook('visually-hidden')}"
    r'( hx-swap-oob="outerHTML:h1\.visually-hidden")?>([^<]*)</h1>'
)
MONTHS_LINE_ITEM = re.compile(
    rf'<button type="button" {hook("filter-line__item")}( aria-current="true")?'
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
        pytest.param("/month/days/13/", "Gegužė", id="past_december"),
        pytest.param("/month/days/0/", "Gegužė", id="before_january"),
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

    assert re.findall(r'class="[^"]*\bfilter-line\b', content) == []


def test_the_month_page_draws_no_legacy_add_buttons(client_logged):
    content = client_logged.get(reverse("bookkeeping:month")).content.decode()

    assert re.findall(r'<[^>]*\bid="month-add-buttons"', content) == []


def _text(html):
    return re.sub(r"<[^>]+>", "", html).strip()


def _opening(tag, hook_name):
    return element(tag, hook_name) + r"[^>]*>"


def _has_class(attrs, hook_name):
    return bool(re.search(hook(hook_name), attrs))


def _bracketed(html, hook_name):
    """`html` with each `<span>` carrying `hook_name` read as its text in brackets."""
    return re.sub(element("span", hook_name) + r"[^>]*>([^<]*)</span>", r"[\1]", html)


def _cells(html, tag_pattern):
    """(the DAY_CELL_HOOKS its class holds, its other attributes, its text) of
    each cell."""
    cells = re.findall(rf"<{tag_pattern}(.*?)>(.*?)</{tag_pattern}>", html, re.S)
    return [
        (hooks, " ".join(rest.split()), cell.strip())
        for attrs, cell in cells
        for hooks, rest in [split_class(attrs, *DAY_CELL_HOOKS)]
    ]


def _two_types_days(client):
    ExpenseTypeFactory(title="Laisvalaikis")
    ExpenseTypeFactory(title="Transportas")
    return tab_fragment(client, reverse("bookkeeping:month"))


HEAD_HOOKS = ("main__group-start", "day-table__total")


def test_the_day_table_heads_its_columns_under_a_band(client_logged):
    content = _two_types_days(client_logged)
    head = re.search(r"<thead>(.*?)</thead>", content, re.S)[1]

    # a bracketed word is drawn for a screen reader only
    assert [
        [
            (
                "".join(re.findall(r'colspan="\d+"', attrs)),
                [hook for hook in HEAD_HOOKS if _has_class(attrs, hook)],
                _text(_bracketed(cell, "visually-hidden")),
            )
            for attrs, cell in re.findall(r"<th([^>]*)>(.*?)</th>", row, re.S)
        ]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", head, re.S)
    ] == [
        [
            ("", [], ""),
            ('colspan="3"', [], "Išlaidos"),
            ("", ["main__group-start"], "Taupymas"),
            ('colspan="2"', ["main__group-start"], "Dienos planas"),
        ],
        [
            ("", [], "Diena"),
            ("", [], "Laisvalaikis"),
            ("", [], "Transportas"),
            ("", ["day-table__total"], "Viso"),
            ("", ["main__group-start"], "[Taupymas]"),
            ("", ["main__group-start"], "Diena"),
            ("", [], "Likutis"),
        ],
    ]


@pytest.mark.parametrize(
    "part, read, attributes",
    [
        pytest.param(
            r'<table class="([^"]*)"',
            lambda classes: hooks_of(classes, "main", "hover", "day-table"),
            [("day-table", "hover", "main")],
            id="a_paper_table",
        ),
        pytest.param(
            r"<tbody([^>]*)>",
            str,
            [' x-data="{ open: {} }"'],
            id="its_body_keeps_open_days",
        ),
        pytest.param(
            r'<tfoot>\s*<tr class="([^"]*)">',
            lambda classes: hooks_of(classes, "main__total"),
            [("main__total",)],
            id="its_foot_a_total_row",
        ),
    ],
)
def test_the_day_tables_parts_carry_their_attributes(
    client_logged, part, read, attributes
):
    content = _two_types_days(client_logged)

    assert [read(found) for found in re.findall(part, content)] == attributes


def test_the_day_table_opens_days_with_no_script(client_logged):
    content = _two_types_days(client_logged)

    assert re.findall(r"<script\b", re.search(r"</table>(.*)", content, re.S)[1]) == []


def _days_marked(content, attribute):
    return [
        day
        for day, attrs in re.findall(r'<tr\s+id="row-(\d+)"([^>]*)>', content)
        if re.search(rf"(?<=\s){re.escape(attribute)}(?=\s|$)", attrs)
    ]


@time_machine.travel(date(1999, 12, 7), tick=False)
def test_dienos_draws_the_day_table_with_its_weeks_weekends_and_today(
    main_user, client_logged
):
    main_user.month = 12
    main_user.save()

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
def test_planas_averages_the_days_spent_up_to_today(main_user, client_logged):
    main_user.month = 12
    main_user.save()
    ExpenseFactory(date=date(1999, 12, 1), price=10000)

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    per_day = [
        figure
        for label, figure, *_ in delta_stat_cards(content)
        if label == "Per dieną"
    ]

    assert per_day == ["25,00"]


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


@pytest.mark.parametrize(
    "day_plan, price, figures",
    [
        pytest.param(
            1000000,
            1,
            [
                (FIGURE_HOOKS, 'data-cell=""', "0,01"),
                (TOTAL_FIGURE_HOOKS, 'data-cell=""', "0,01"),
                BLANK_SAVINGS,
                (GROUP_FIGURE_HOOKS, 'data-cell=""', "9.999,99"),
                (FIGURE_HOOKS, 'data-cell=""', "9.999,99"),
            ],
            id="within_plan",
        ),
        # a bracketed figure sits in the highlighter
        pytest.param(
            0,
            100,
            [
                (FIGURE_HOOKS, 'data-cell=""', "1,00"),
                (TOTAL_FIGURE_HOOKS, 'data-cell=""', "1,00"),
                BLANK_SAVINGS,
                (GROUP_FIGURE_HOOKS, 'data-plan="over" data-cell=""', "[-1,00]"),
                (FIGURE_HOOKS, 'data-plan="behind" data-cell=""', "-1,00"),
            ],
            id="over_plan",
        ),
    ],
)
def test_view_month_day_row_draws_each_cells_attributes_and_text(
    client_logged, day_plan, price, figures
):
    DayPlanFactory(year=1999, month=1, price=day_plan)
    ExpenseFactory(date=date(1999, 1, 1), price=price)

    row = re.search(r'id="row-1"(.*?)</tr>', _january_days(client_logged), re.S)[1]

    (day_hooks, day_attrs, day_text), *drawn = _cells(
        _bracketed(row, "day-table__highlight"), "td"
    )
    day = (
        rf"01<span {hook('day-table__weekday')}>Pn</span>"
        + element("i", "bi-chevron-right", "day-table__open")
        + r"[^>]*></i>"
    )
    assert (day_hooks, day_attrs, bool(re.fullmatch(day, day_text)), drawn) == (
        ("day-table__day",),
        '@click="open[1] = !open[1]"'
        f' hx-get="{OPENED_DAY_URL}" hx-target="#row-1" hx-swap="afterend"'
        ' hx-trigger="click once"',
        True,
        figures,
    )


@pytest.mark.parametrize(
    "seed",
    [
        pytest.param(ExpenseTypeFactory, id="empty_month"),
        pytest.param(
            lambda: ExpenseFactory(date=date(1999, 1, 1), price=0), id="nothing_spent"
        ),
    ],
)
def test_the_day_tables_total_row_draws_a_zero_blank(client_logged, seed):
    seed()

    foot = re.search(r"<tfoot>(.*?)</tfoot>", _january_days(client_logged), re.S)[1]

    assert _cells(foot, "t[dh]") == [
        ((), "", "Viso"),
        (FIGURE_HOOKS, 'data-cell="empty"', ""),
        (TOTAL_FIGURE_HOOKS, 'data-cell="empty"', ""),
        BLANK_SAVINGS,
        (("main__group-start",), "", ""),
        ((), "", ""),
    ]


@time_machine.travel(date(1999, 1, 11), tick=False)
def test_planas_draws_a_card_per_row_with_its_fact_plan_and_signed_delta(
    main_user, client_logged
):
    main_user.year = 1999
    main_user.month = 1
    main_user.save()
    IncomeFactory(date=date(1999, 1, 3), price=123456)
    # the expenses' plan starts from the year's median Income plan, not January's
    for month, price in zip(range(1, 13), [100000] + [90000] * 11, strict=True):
        IncomePlanFactory(year=1999, month=month, price=price)
    ExpenseFactory(
        date=date(1999, 1, 2),
        price=34567,
        expense_type=ExpenseTypeFactory(necessary=False),
        exception=False,
    )
    buy(SavingTypeFactory(), 5000, when=date(1999, 1, 4))
    DayPlanFactory(year=1999, month=1, price=4800)

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    # the Cards sit in their grid, above the chart
    above_chart = content.partition('id="chart-plan-data"')[0]
    grid = inside_div(above_chart, "stat-cards")

    assert delta_stat_cards(grid) == [
        ("Pajamos", "1.235", "planas 1.000", "gain", "+235"),
        ("Išlaidos", "346", "planas 900", "gain", "+554"),
        # no plan: planas 0, and saved over it reads as a loss
        ("Taupymas", "50", "planas 0", "loss", "-50"),
        ("Per dieną", "31,42", "planas 48,00", "gain", "+16,58"),
        ("Balansas", "839", "planas -588", "gain", "+1.427"),
    ]


# the chart's data under its own id: each type, biggest first, its fact beside its
# plan and the state they make
def test_planas_hands_its_chart_each_types_fact_plan_and_state(
    main_user, client_logged
):
    main_user.month = 1
    main_user.save()
    for title, plan, spent in (("Maistas", 2000, 1234), ("Kuras", 1000, 1100)):
        expense_type = ExpenseTypeFactory(title=title)
        ExpensePlanFactory(expense_type=expense_type, price=plan)
        ExpenseFactory(
            date=date(1999, 1, 2),
            price=spent,
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(parent=expense_type),
        )

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    assert script_json(content, "chart-plan-data") == {
        "categories": ["Maistas", "Kuras"],
        "target": [2000, 1000],
        "targetTitle": "Planas",
        "fact": [
            {"y": 1234, "target": 2000, "state": "within"},
            {"y": 1100, "target": 1000, "state": "near"},
        ],
        "factTitle": "Faktas",
    }


PLAN_CHART_TITLE = re.compile(
    rf"<h2 {hook('panel__title')}>([^<]*)"
    rf"<span {hook('panel__aside')}>([^<]*)</span></h2>"
)
PLAN_CHART_LEGEND = re.compile(
    rf'<i {hook("chart-legend__swatch")} data-state="(\w+)"></i>([^<]*)<'
)


@pytest.mark.parametrize(
    "markup, drawn",
    [
        pytest.param(
            PLAN_CHART_TITLE, [("Planas ir faktas", "Kovas")], id="title_and_month"
        ),
        pytest.param(
            PLAN_CHART_LEGEND,
            [("within", "plano ribose"), ("near", "iki 110 %"), ("over", "virš 110 %")],
            id="legend_of_the_three_states",
        ),
    ],
)
def test_planas_draws_its_plan_chart_title_month_and_legend(
    main_user, client_logged, markup, drawn
):
    main_user.month = 3
    main_user.save()

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)

    assert markup.findall(content) == drawn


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

    client_logged.get(path)

    main_user.refresh_from_db()
    assert main_user.month == expect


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


def test_an_empty_opened_day_draws_its_notice(client_logged):
    actual = clean_content(client_logged.get(OPENED_DAY_URL).content.decode("utf-8"))

    assert re.findall(
        _opening("div", "day-table__list")
        + r"\s*"
        + _opening("div", "alert")
        + r"\s*(.*?)\s*</div>",
        actual,
    ) == ["1999-01-01 dieną įrašų nėra"]


def test_an_empty_opened_day_draws_no_listener(client_logged):
    actual = client_logged.get(OPENED_DAY_URL).content.decode("utf-8")

    assert re.findall(r"<[^>]*\shx-trigger=", actual) == []


def test_an_opened_day_lists_each_expense_as_a_row(client_logged):
    food = ExpenseTypeFactory(title="Food")
    drinks = ExpenseTypeFactory(title="Drinks")
    account = AccountFactory(title="Cash")
    bread, milk, beer = (
        ExpenseFactory(
            date=date(1999, 1, 1),
            expense_type=parent,
            expense_name=ExpenseNameFactory(title=title, parent=parent),
            account=account,
            price=price,
            quantity=quantity,
            remark=remark,
            exception=exception,
            attachment=attachment,
        )
        for parent, title, price, quantity, remark, exception, attachment in (
            (food, "Bread", 250, 2, "Rye", True, ""),
            (food, "Milk", 120, 3, "Skim", False, "1/1/1999.01_milk.jpg"),
            (drinks, "Beer", 410, 4, "Dark", False, "1/2/1999.01_beer.pdf"),
        )
    )
    image = reverse("core:modal_image")

    actual = _opened_day(client_logged.get(OPENED_DAY_URL).content.decode("utf-8"))

    assert actual == {
        "opened": [('x-show="open[1]"', 'colspan="120"')],
        "head": [
            "Data",
            "Išlaidų rūšis",
            "Išlaidų pavadinimas",
            "Kiek",
            "Kaina",
            "Pastaba",
            "Failas",
            "Sąskaita",
            "",
            "",
        ],
        "rows": [
            [
                reverse("expenses:update", args=[expense.pk]),
                ["1999-01-01", exception, type_, name, quantity, price, remark],
                file,
                "Cash",
                reverse("expenses:update", args=[expense.pk]),
                reverse("expenses:delete", args=[expense.pk]),
            ]
            for expense, exception, type_, name, quantity, price, remark, file in (
                (
                    beer,
                    False,
                    "Drinks",
                    "Beer",
                    "4",
                    "4,10",
                    "Dark",
                    ["pdf", "/media/1/2/1999.01_beer.pdf", "_blank"],
                ),
                (bread, True, "Food", "Bread", "2", "2,50", "Rye", []),
                (
                    milk,
                    False,
                    "Food",
                    "Milk",
                    "3",
                    "1,20",
                    "Skim",
                    ["image", image, "/media/1/1/1999.01_milk.jpg"],
                ),
            )
        ],
        "image_modal": [('id="imgModalContainer"', 'id="imgModal"')],
    }


OPENED_ROW = re.compile(r"<tr([^>]*)><td([^>]*)><div([^>]*)>")
EXPENSE_ROW = re.compile(
    r'<tr\b(?=[^>]*\bhx-trigger="dblclick")[^>]*\bhx-get="([^"]*)"[^>]*>(.*?)</tr>'
)
CELL = re.compile(r"<td([^>]*)>(.*?)</td>")
PDF = re.compile(r'<a role="button"[^>]* href="([^"]*)" target="([^"]*)"')
IMAGE = re.compile(
    r'<button type="button"[^>]* hx-get="([^"]*)"[^>]* data-url="([^"]*)"'
)
IMAGE_MODAL = re.compile(
    r'<div (id="imgModalContainer")[^>]*><div (id="imgModal")[^>]*></div></div>'
)


def _opened_day(content):
    html = _without_whitespace(content)
    return {
        "opened": [
            (_attribute(row, "x-show"), _attribute(cell, "colspan"))
            for row, cell, box in OPENED_ROW.findall(html)
            if _has_class(row, "day-table__opened")
            and _has_class(box, "day-table__list")
        ],
        "head": re.findall(r"<th[^>]*>([^<]*)</th>", html),
        "rows": [_expense_row(url, row) for url, row in EXPENSE_ROW.findall(html)],
        "image_modal": IMAGE_MODAL.findall(html),
    }


def _expense_row(url, row):
    (day_attrs, day), *texts, (_, file), (_, account), (_, edit), (_, delete) = (
        CELL.findall(row)
    )
    return [
        url,
        [day, _has_class(day_attrs, "exception"), *(text for _, text in texts)],
        _file(file),
        account,
        "".join(re.findall(r'hx-get="([^"]*)"', edit)),
        "".join(re.findall(r'hx-get="([^"]*)"', delete)),
    ]


def _attribute(attrs, name):
    return "".join(re.findall(rf'\b{name}="[^"]*"', attrs))


def _file(cell):
    if pdf := PDF.search(cell):
        return ["pdf", *pdf.groups()]
    if image := IMAGE.search(cell):
        return ["image", *image.groups()]
    return []


def _without_whitespace(html):
    return re.sub(r"\s+", " ", re.sub(r"\s*([<>])\s*", r"\1", html))
