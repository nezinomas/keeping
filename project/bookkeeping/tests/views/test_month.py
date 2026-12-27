import re
from datetime import date
from types import SimpleNamespace

import pytest
import time_machine
from django.urls import reverse

from ....accounts.tests.factories import AccountFactory
from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import (
    OPEN_TAB,
    acts_both_ways,
    both_ways,
    count_queries,
    delta_stat_cards,
    element,
    hook,
    hooks_of,
    lead_cell_forms,
    lead_link,
    nav_tabs,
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
from ....users.tests.factories import UserFactory
from ...tabs import MONTH_TABS
from ...views import TabDays
from ..helper import (
    inside_div,
    quiet_build,
    quiet_syncs,
    script_json,
    tab_content_requests,
    tab_reload,
)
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
NO_SAVINGS = (GROUP_FIGURE_HOOKS, 'data-cell="empty"', NOTHING)

# the steps and Tabs wait in the subnav's queue, the row drawn out of band too
MONTH_ROW = [
    ("month-step-before", "get", True),
    ("tab-days", "get", True),
    ("tab-plan", "get", True),
    ("month-step-after", "get", True),
]
PAGE_NAME = re.compile(
    rf"<h1 {hook('visually-hidden')}"
    r'( hx-swap-oob="outerHTML:h1\.visually-hidden")?>([^<]*)</h1>'
)
# a Month step: its id, url, left chevron, month and right chevron
MONTH_STEP = re.compile(
    r'<button type="button" id="(month-step-\w+)" '
    + hook("month-step")
    + r' hx-get="([^"]*)" hx-push-url="true" hx-target="#tab_content"'
    + r' hx-indicator="#indicator">\s*'
    + rf'(?:<i {hook("bi-chevron-(left)")} aria-hidden="true"></i>\s*)?'
    + r"([^<]*?)\s*"
    + rf'(?:<i {hook("bi-chevron-(right)")} aria-hidden="true"></i>\s*)?</button>'
)
# a Month step's place, and whether it is empty
STEP_PLACE = re.compile(rf"<div {hook('month-subnav__(before|after)')}>(</div>)?")
# the row's own wrapper, a fragment's swapped in out of band
MONTH_SUBNAV = re.compile(r'<div id="month-subnav"[^>]*?( hx-swap-oob="true")?>')
# the navbar's Month item: a fragment's swapped in out of band, lit, its link and name
NAV_MONTH = re.compile(
    r'<div id="nav-month"( hx-swap-oob="true")?'
    + rf"(?: {hook('(active)')})?>\s*"
    + r'<a href="([^"]*)">\s*([^<]*?)\s*</a>'
)
# a months line's element, or a Month step's id
NO_MONTHS_LINE = re.compile(
    rf'{element("[a-z]+", "filter-line")}|id="(month-step-\w+)"'
)
CHART_TITLE = re.compile(
    rf"<h2 {hook('panel__title')}>([^<]*)"
    rf"<span {hook('panel__aside')}>([^<]*)</span></h2>"
)
CHART_LEGEND = re.compile(
    rf'<i {hook("chart-legend__swatch")} data-state="(\w+)"></i>([^<]*)<'
)
CHART_CONTAINER = re.compile(r'<div id="(chart-[\w-]+-container)"')
LAST_YEAR_PANEL = re.compile(
    r'<section\b(?:(?!<section\b).)*?id="chart-last-year-data".*?</section>', re.S
)
PANEL_TITLE = re.compile(
    rf"<h2 {hook('panel__title')}>([^<]*)"
    rf"(?:<span {hook('panel__aside')}>([^<]*)</span>)?</h2>"
)
# an element that opens the modal, by its hx-target or by a script's htmx.ajax
MODAL_ACT = re.compile(r"<\w+\b[^>]*#mainModal[^>]*>")
# Planas' Card grid, then the Plan chart's data
CARDS_THEN_CHART = re.compile(
    rf'<div\b[^>]*{hook("(stat-cards)")}|id="(chart-plan-data)"'
)


def _last_year_labels(content):
    """The Last year chart's panel title, aside and legend."""
    return [
        PANEL_TITLE.findall(panel) + CHART_LEGEND.findall(panel)
        for panel in LAST_YEAR_PANEL.findall(content)
    ]


def _modal_acts_in_the_tab(content):
    """The elements in a whole page's #tab_content that open the modal."""
    _, tab = content.split('<main id="tab_content"')
    return MODAL_ACT.findall(tab.split("</main>")[0])


# a fragment names the month again outside #tab_content
SWAPPED = ' hx-swap-oob="outerHTML:h1.visually-hidden"'
# and the row of Month steps, by its wrapper's id
SWAPPED_ROW = ' hx-swap-oob="true"'


def _whole_page(client, url):
    return client.get(url).content.decode()


# Dienos and Planas at month 3, whole and as a fragment: (id, tab, url, fetch)
MONTH_PAGES = [
    (f"{page}{kind}", tab, f"/month/{tab}/3/", fetch)
    for page, tab in (("dienos", "days"), ("planas", "plan"))
    for kind, fetch in (("", _whole_page), ("_fragment", tab_fragment))
]
# a fragment draws the Tabs again out of band, linking the month it swaps in, not
# the one remembered
NAV_TAB_ROWS = [
    pytest.param(
        url,
        fetch,
        5,
        nav_tabs,
        [("days", "/month/days/3/", "Dienos"), ("plan", "/month/plan/3/", "Planas")],
        id=f"{page}_tabs_open_the_shown_month",
    )
    for page, tab, url, fetch in MONTH_PAGES
]
# the server marks the shown Tab open, in the row drawn out of band too
OPEN_TAB_ROWS = [
    pytest.param(url, fetch, 3, OPEN_TAB.findall, [tab], id=f"{page}_open_tab")
    for page, tab, url, fetch in MONTH_PAGES
]
# a clicked GET into the Tab content replaces the one in flight, so the last click wins;
# a fragment draws its reload before the row it draws out of band
TAB_CONTENT_ROWS = [
    pytest.param(
        url,
        fetch,
        3,
        tab_content_requests,
        [tab_reload(url), *MONTH_ROW]
        if fetch is tab_fragment
        else [*MONTH_ROW, tab_reload(url)],
        id=f"{page}_gets_replace_the_one_in_flight",
    )
    for page, tab, url, fetch in MONTH_PAGES
]


def _fragment_on(today):
    """A Tab's fragment fetched on `today`."""

    def fetch(client, url):
        with time_machine.travel(today, tick=False):
            return tab_fragment(client, url)

    return fetch


# heading, Month steps, navbar Month item follow the month; no months line; Dienos no
# add buttons; Planas' chart titles, months, legends, Cards above the Plan chart
@pytest.mark.parametrize(
    "url, fetch, month, read, drawn",
    [
        pytest.param(
            "/month/",
            tab_fragment,
            5,
            PAGE_NAME.findall,
            [(SWAPPED, "Gegužė")],
            id="heading_days",
        ),
        pytest.param(
            "/month/plan/",
            tab_fragment,
            5,
            PAGE_NAME.findall,
            [(SWAPPED, "Gegužė")],
            id="heading_plan",
        ),
        pytest.param(
            "/month/days/3/",
            tab_fragment,
            5,
            PAGE_NAME.findall,
            [(SWAPPED, "Kovas")],
            id="heading_a_month_picked",
        ),
        pytest.param(
            "/month/days/13/",
            tab_fragment,
            5,
            PAGE_NAME.findall,
            [(SWAPPED, "Gegužė")],
            id="heading_past_december",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            5,
            PAGE_NAME.findall,
            [(SWAPPED, "Kovas")],
            id="heading_plan_a_month_picked",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            5,
            PANEL_TITLE.findall,
            [
                ("Planas ir faktas", "Kovas"),
                ("Kovas ir pernai", ""),
                ("Laisvi pinigai", "Kovas"),
            ],
            id="planas_a_month_picked_chart_titles",
        ),
        pytest.param(
            "/month/days/0/",
            tab_fragment,
            5,
            PAGE_NAME.findall,
            [(SWAPPED, "Gegužė")],
            id="heading_before_january",
        ),
        pytest.param(
            "/month/",
            _whole_page,
            5,
            PAGE_NAME.findall,
            [("", "Gegužė")],
            id="heading_days_whole_page",
        ),
        pytest.param(
            "/month/plan/",
            _whole_page,
            5,
            PAGE_NAME.findall,
            [("", "Gegužė")],
            id="heading_plan_whole_page",
        ),
        pytest.param(
            "/month/",
            _whole_page,
            3,
            MONTH_STEP.findall,
            [
                ("month-step-before", "/month/days/2/", "left", "Vasaris", ""),
                ("month-step-after", "/month/days/4/", "", "Balandis", "right"),
            ],
            id="dienos_month_steps",
        ),
        pytest.param(
            "/month/plan/",
            _whole_page,
            3,
            MONTH_STEP.findall,
            [
                ("month-step-before", "/month/plan/2/", "left", "Vasaris", ""),
                ("month-step-after", "/month/plan/4/", "", "Balandis", "right"),
            ],
            id="planas_month_steps",
        ),
        # the year's edge: no step past Sausis or Gruodis, the other one drawn
        pytest.param(
            "/month/",
            _whole_page,
            1,
            MONTH_STEP.findall,
            [("month-step-after", "/month/days/2/", "", "Vasaris", "right")],
            id="dienos_no_step_before_sausis",
        ),
        pytest.param(
            "/month/plan/",
            _whole_page,
            12,
            MONTH_STEP.findall,
            [("month-step-before", "/month/plan/11/", "left", "Lapkritis", "")],
            id="planas_no_step_after_gruodis",
        ),
        pytest.param(
            "/month/",
            _whole_page,
            2,
            MONTH_STEP.findall,
            [
                ("month-step-before", "/month/days/1/", "left", "Sausis", ""),
                ("month-step-after", "/month/days/3/", "", "Kovas", "right"),
            ],
            id="dienos_a_step_to_sausis",
        ),
        # a missing step keeps its place, so the Tabs do not move
        pytest.param(
            "/month/",
            _whole_page,
            1,
            STEP_PLACE.findall,
            [("before", "</div>"), ("after", "")],
            id="dienos_an_empty_place_before_sausis",
        ),
        pytest.param(
            "/month/plan/",
            _whole_page,
            12,
            STEP_PLACE.findall,
            [("before", ""), ("after", "</div>")],
            id="planas_an_empty_place_after_gruodis",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            5,
            MONTH_STEP.findall,
            [
                ("month-step-before", "/month/plan/2/", "left", "Vasaris", ""),
                ("month-step-after", "/month/plan/4/", "", "Balandis", "right"),
            ],
            id="month_steps_a_month_picked",
        ),
        pytest.param(
            "/month/days/3/",
            tab_fragment,
            5,
            MONTH_SUBNAV.findall,
            [SWAPPED_ROW],
            id="month_subnav_a_month_picked",
        ),
        pytest.param(
            "/month/days/3/",
            _whole_page,
            5,
            MONTH_SUBNAV.findall,
            [""],
            id="month_subnav_whole_page",
        ),
        pytest.param(
            "/month/plan/3/",
            tab_fragment,
            5,
            NAV_MONTH.findall,
            [(SWAPPED_ROW, "active", "/month/", "Kovas")],
            id="nav_month_a_month_picked",
        ),
        pytest.param(
            "/month/plan/3/",
            _whole_page,
            5,
            NAV_MONTH.findall,
            [("", "active", "/month/", "Kovas")],
            id="nav_month_whole_page",
        ),
        pytest.param(
            "/month/",
            tab_fragment,
            3,
            NO_MONTHS_LINE.findall,
            ["month-step-before", "month-step-after"],
            id="dienos_no_months_line",
        ),
        pytest.param(
            "/month/plan/",
            tab_fragment,
            3,
            NO_MONTHS_LINE.findall,
            ["month-step-before", "month-step-after"],
            id="planas_no_months_line",
        ),
        pytest.param(
            "/month/plan/",
            tab_fragment,
            3,
            CHART_TITLE.findall,
            [("Planas ir faktas", "Kovas"), ("Laisvi pinigai", "Kovas")],
            id="planas_chart_titles_and_month",
        ),
        # the Plan chart's three states, then the Free money chart's four parts
        pytest.param(
            "/month/plan/",
            tab_fragment,
            3,
            CHART_LEGEND.findall,
            [
                ("within", "plano ribose"),
                ("near", "iki 110 %"),
                ("over", "virš 110 %"),
                ("this_year", "1999"),
                ("last_year", "1998"),
                ("fact", "faktas"),
                ("plan", "planas"),
                ("projection", "jei taip toliau"),
                ("below", "mažiau nei 0"),
            ],
            id="planas_chart_legends",
        ),
        # the Last year chart's title names its month, today's month the day both years
        # count to; its legend each year's bars, today's month the whole month's too
        pytest.param(
            "/month/plan/",
            _fragment_on(date(1999, 1, 19)),
            1,
            _last_year_labels,
            [
                [
                    ("Sausis ir pernai", "iki 19 d."),
                    ("this_year", "1999 iki 19 d."),
                    ("last_year", "1998 iki 19 d."),
                    ("whole_month", "1998, visas mėnuo"),
                ]
            ],
            id="last_year_chart_todays_month",
        ),
        pytest.param(
            "/month/plan/",
            _fragment_on(date(1999, 4, 19)),
            3,
            _last_year_labels,
            [[("Kovas ir pernai", ""), ("this_year", "1999"), ("last_year", "1998")]],
            id="last_year_chart_past_month",
        ),
        # last year's whole month alone, no aside
        pytest.param(
            "/month/plan/",
            _fragment_on(date(1999, 2, 19)),
            3,
            _last_year_labels,
            [[("Kovas ir pernai", ""), ("last_year", "1998")]],
            id="last_year_chart_coming_month",
        ),
        # the Plan Cards sit above the Plan chart
        pytest.param(
            "/month/plan/",
            tab_fragment,
            1,
            CARDS_THEN_CHART.findall,
            [("stat-cards", ""), ("", "chart-plan-data")],
            id="planas_cards_above_the_plan_chart",
        ),
        pytest.param(
            "/month/",
            _whole_page,
            5,
            _modal_acts_in_the_tab,
            [],
            id="dienos_no_add_buttons",
        ),
        *NAV_TAB_ROWS,
        *OPEN_TAB_ROWS,
        *TAB_CONTENT_ROWS,
    ],
)
def test_dienos_and_planas_draw_their_month_and_parts(
    main_user, client_logged, url, fetch, month, read, drawn
):
    main_user.year, main_user.month = 1999, month
    main_user.save()

    content = fetch(client_logged, url)

    assert read(content) == drawn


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
    return tab_fragment(client, reverse("bookkeeping:tab_days"))


HEAD_HOOKS = ("main__group-start", "day-table__total")


def _head_rows(head):
    """Each head row's cells: their colspan, their HEAD_HOOKS and their text, a word
    drawn for a screen reader only in brackets."""
    return [
        [
            (
                "".join(re.findall(r'colspan="\d+"', attrs)),
                [hook for hook in HEAD_HOOKS if _has_class(attrs, hook)],
                _text(_bracketed(cell, "visually-hidden")),
            )
            for attrs, cell in re.findall(r"<th([^>]*)>(.*?)</th>", row, re.S)
        ]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", head, re.S)
    ]


@pytest.mark.parametrize(
    "part, read, attributes",
    [
        pytest.param(
            r'<table class="([^"]*)"',
            lambda classes: hooks_of(
                classes, "main", "hover", "day-table", "sticky-table"
            ),
            [("day-table", "hover", "main", "sticky-table")],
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
        pytest.param(
            r"(?s)<thead>(.*?)</thead>",
            _head_rows,
            [
                [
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
            ],
            id="its_head_under_a_band",
        ),
        # a day opens with no script of its own
        pytest.param(
            r"(?s)\A.*",
            lambda fragment: re.findall(r"<script\b", fragment),
            [[]],
            id="no_script_in_it",
        ),
        pytest.param(
            r'<div (id="imgModalContainer")[^>]*>\s*<div (id="imgModal")',
            tuple,
            [('id="imgModalContainer"', 'id="imgModal"')],
            id="one_image_modal",
        ),
    ],
)
def test_the_day_tables_parts_draw_their_markup(client_logged, part, read, attributes):
    content = _two_types_days(client_logged)

    assert [read(found) for found in re.findall(part, content)] == attributes


# the element each mark sits on: a day's calendar state on its row, its plan state on
# a figure's cell
MARKED_ON = {
    'data-day="week-start"': "tr",
    'data-day="weekend"': "tr",
    "data-today": "tr",
    'data-plan="over"': "td",
    'data-plan="behind"': "td",
}


def _days_marked(content, attribute):
    """The days whose row carries `attribute` on the element `MARKED_ON` names."""
    mark = rf"<{MARKED_ON[attribute]}\s[^>]*(?<=\s){re.escape(attribute)}(?=[\s>])"
    return [
        day
        for row, day in re.findall(r'(<tr\s+id="row-(\d+)".*?</tr>)', content, re.S)
        if re.search(mark, row)
    ]


DECEMBER_1999_WEEKS = {
    'data-day="week-start"': ["6", "13", "20", "27"],
    'data-day="weekend"': ["4", "5", "11", "12", "18", "19", "25", "26"],
}


# 1999's months: which day is which is the service's; the row maps it. A day over its
# plan is the day's own left below zero, one behind it the month's left up to it
@pytest.mark.parametrize(
    "month, today, day_plan, expenses, marks",
    [
        pytest.param(
            12,
            date(1999, 12, 7),
            0,
            {},
            DECEMBER_1999_WEEKS | {"data-today": ["7"]},
            id="calendar",
        ),
        # November starts on a Monday, and its 1st starts no week
        pytest.param(
            11,
            date(1999, 11, 7),
            0,
            {},
            {'data-day="week-start"': ["8", "15", "22", "29"]},
            id="a_month_from_a_monday",
        ),
        pytest.param(
            12,
            date(2000, 1, 1),
            0,
            {},
            DECEMBER_1999_WEEKS | {"data-today": []},
            id="the_month_is_over",
        ),
        pytest.param(
            12,
            date(1999, 12, 31),
            0,
            {},
            {'data-plan="over"': [], 'data-plan="behind"': []},
            id="no_expenses",
        ),
        pytest.param(
            12,
            date(1999, 12, 31),
            100,
            {3: 150},
            {'data-plan="over"': ["3"], 'data-plan="behind"': []},
            id="one_day_over_its_plan",
        ),
        pytest.param(
            12,
            date(1999, 12, 31),
            100,
            {1: 300, 5: 100, 10: 200},
            {'data-plan="over"': ["1", "10"], 'data-plan="behind"': ["1", "2"]},
            id="over_and_behind_apart",
        ),
    ],
)
def test_dienos_marks_a_day_row_by_its_state(
    main_user, client_logged, month, today, day_plan, expenses, marks
):
    main_user.year, main_user.month = 1999, month
    main_user.save()
    DayPlanFactory(year=1999, month=month, price=day_plan)
    for day, price in expenses.items():
        ExpenseFactory(date=date(1999, month, day), price=price)

    with time_machine.travel(today, tick=False):
        content = tab_fragment(client_logged, reverse("bookkeeping:tab_days"))

    assert {attribute: _days_marked(content, attribute) for attribute in marks} == marks


def _january_days(client):
    return tab_fragment(client, reverse("bookkeeping:month_days", args=[1]))


def _row(content, day):
    return re.search(rf'id="row-{day}"(.*?)</tr>', content, re.S)[1]


def _first_days_figures(content):
    """The 1st's cells after its day cell, a highlighted figure in brackets."""
    return _cells(_bracketed(_row(content, 1), "day-table__highlight"), "td")[1:]


def _second_days_lefts(content):
    """The 2nd's *Diena* and *Likutis* figures."""
    return [_text(text) for _, _, text in _cells(_row(content, 2), "td")[-2:]]


def _total_row(content):
    return _cells(re.search(r"<tfoot>(.*?)</tfoot>", content, re.S)[1], "t[dh]")


DAY_CELL = re.compile(
    rf"\A(\d+)<span {hook('day-table__weekday')}>(\w+)</span>"
    + element("i", "bi-chevron-right", "day-table__open")
    + r"[^>]*></i>\Z"
)


def _day_cell(day):
    """A day's first cell: its hooks, its other attributes, and its day and weekday
    before the opening chevron."""

    def read(content):
        hooks, attrs, text = _cells(_row(content, day), "td")[0]
        return hooks, attrs, DAY_CELL.findall(text)

    return read


def _first_day_spent(day_plan, price):
    """January 1999's Day plan, and the 1st's spending."""

    def seed():
        DayPlanFactory(year=1999, month=1, price=day_plan)
        ExpenseFactory(date=date(1999, 1, 1), price=price)

    return seed


def _spent(day, price, type_title, year=1999):
    expense_type = ExpenseTypeFactory(title=type_title)
    ExpenseFactory(
        date=date(year, 1, day),
        price=price,
        expense_type=expense_type,
        expense_name=ExpenseNameFactory(parent=expense_type),
    )


def _two_types_spent():
    _spent(1, 100, "Maistas")
    _spent(20, 250, "Transportas")


def _a_total_row(*figures):
    """The total row: Viso, each figure, no savings, and Diena and Likutis blank, as
    they have no total."""
    return [
        ((), "", "Viso"),
        *figures,
        NO_SAVINGS,
        (("main__group-start",), 'data-cell="empty"', ""),
        ((), 'data-cell="empty"', ""),
    ]


EMPTY_FIGURES = [
    (FIGURE_HOOKS, 'data-cell="empty"', NOTHING),
    (TOTAL_FIGURE_HOOKS, 'data-cell="empty"', NOTHING),
]


def _opened_from(day):
    return reverse(
        "bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, day)}
    )


# January 1999's Day table, row by row
@pytest.mark.parametrize(
    "seed, read, cells",
    [
        pytest.param(
            _first_day_spent(day_plan=1000000, price=1),
            _first_days_figures,
            [
                (FIGURE_HOOKS, 'data-cell=""', "0,01"),
                (TOTAL_FIGURE_HOOKS, 'data-cell=""', "0,01"),
                NO_SAVINGS,
                (GROUP_FIGURE_HOOKS, 'data-cell=""', "9.999,99"),
                (FIGURE_HOOKS, 'data-cell=""', "9.999,99"),
            ],
            id="first_day_within_plan",
        ),
        # spent as planned: nothing left draws the empty mark, and is no state
        pytest.param(
            _first_day_spent(day_plan=100, price=100),
            _first_days_figures,
            [
                (FIGURE_HOOKS, 'data-cell=""', "1,00"),
                (TOTAL_FIGURE_HOOKS, 'data-cell=""', "1,00"),
                NO_SAVINGS,
                (GROUP_FIGURE_HOOKS, 'data-cell="empty"', NOTHING),
                (FIGURE_HOOKS, 'data-cell="empty"', NOTHING),
            ],
            id="first_day_on_plan",
        ),
        # nothing spent: each expense cell draws the empty mark
        pytest.param(
            _first_day_spent(day_plan=100, price=0),
            _first_days_figures,
            [
                (FIGURE_HOOKS, 'data-cell="empty"', NOTHING),
                (TOTAL_FIGURE_HOOKS, 'data-cell="empty"', NOTHING),
                NO_SAVINGS,
                (GROUP_FIGURE_HOOKS, 'data-cell=""', "1,00"),
                (FIGURE_HOOKS, 'data-cell=""', "1,00"),
            ],
            id="first_day_nothing_spent",
        ),
        # a bracketed figure sits in the highlighter
        pytest.param(
            _first_day_spent(day_plan=0, price=100),
            _first_days_figures,
            [
                (FIGURE_HOOKS, 'data-cell=""', "1,00"),
                (TOTAL_FIGURE_HOOKS, 'data-cell=""', "1,00"),
                NO_SAVINGS,
                (GROUP_FIGURE_HOOKS, 'data-plan="over" data-cell=""', "[-1,00]"),
                (FIGURE_HOOKS, 'data-plan="behind" data-cell=""', "-1,00"),
            ],
            id="first_day_over_plan",
        ),
        # the 2nd's left for the day starts again from its plan, whatever the 1st
        # spent; its left for the month carries the 1st's spending on
        pytest.param(
            _first_day_spent(day_plan=1000000, price=1),
            _second_days_lefts,
            ["10.000,00", "19.999,99"],
            id="second_day_within_plan",
        ),
        pytest.param(
            _first_day_spent(day_plan=100, price=100),
            _second_days_lefts,
            ["1,00", "1,00"],
            id="second_day_on_plan",
        ),
        pytest.param(
            _first_day_spent(day_plan=0, price=100),
            _second_days_lefts,
            [NOTHING, "-1,00"],
            id="second_day_over_plan",
        ),
        # a day's first cell names the day and opens it below its row, once; its
        # weekday in core's two letters: Thursday is Kt, where date:"D" draws K
        pytest.param(
            lambda: ExpenseFactory(date=date(1999, 1, 1)),
            _day_cell(1),
            (
                ("day-table__day",),
                f'@click="open[1] = !open[1]" hx-get="{_opened_from(1)}"'
                ' hx-target="#row-1" hx-swap="afterend" hx-trigger="click once"',
                [("01", "Pn")],
            ),
            id="day_cell_friday",
        ),
        pytest.param(
            lambda: ExpenseFactory(date=date(1999, 1, 7)),
            _day_cell(7),
            (
                ("day-table__day",),
                f'@click="open[7] = !open[7]" hx-get="{_opened_from(7)}"'
                ' hx-target="#row-7" hx-swap="afterend" hx-trigger="click once"',
                [("07", "Kt")],
            ),
            id="day_cell_thursday",
        ),
        # the total row sums each column
        pytest.param(
            ExpenseTypeFactory,
            _total_row,
            _a_total_row(*EMPTY_FIGURES),
            id="total_row_empty_month",
        ),
        pytest.param(
            lambda: ExpenseFactory(date=date(1999, 1, 1), price=0),
            _total_row,
            _a_total_row(*EMPTY_FIGURES),
            id="total_row_nothing_spent",
        ),
        pytest.param(
            _two_types_spent,
            _total_row,
            _a_total_row(
                (FIGURE_HOOKS, 'data-cell=""', "1,00"),
                (FIGURE_HOOKS, 'data-cell=""', "2,50"),
                (TOTAL_FIGURE_HOOKS, 'data-cell=""', "3,50"),
            ),
            id="total_row_two_types_spent",
        ),
    ],
)
def test_the_day_table_draws_each_rows_cells(
    main_user, client_logged, seed, read, cells
):
    main_user.year, main_user.month = 1999, 1
    main_user.save()
    # the Month tabs read no balance row
    with quiet_syncs():
        seed()

    assert read(_january_days(client_logged)) == cells


@time_machine.travel(date(1999, 1, 11), tick=False)
def test_planas_draws_a_card_per_row_with_its_fact_plan_and_signed_delta(
    main_user, client_logged
):
    main_user.year = 1999
    main_user.month = 1
    main_user.save()
    # the Month tabs read no balance row
    with quiet_syncs():
        IncomeFactory(date=date(1999, 1, 3), price=123456)
        ExpenseFactory(
            date=date(1999, 1, 2),
            price=34567,
            expense_type=ExpenseTypeFactory(necessary=False),
            exception=False,
        )
        buy(SavingTypeFactory(), 5000, when=date(1999, 1, 4))
    # the expenses' plan starts from the year's median Income plan, not January's
    for month, price in zip(range(1, 13), [100000] + [90000] * 11, strict=True):
        IncomePlanFactory(year=1999, month=month, price=price)
    # 48,46 draws 48,5: the delta is 48,5 less 31,4, where the cents' difference,
    # 17,035…, reads 17,0
    DayPlanFactory(year=1999, month=1, price=4846)

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    grid = inside_div(content, "stat-cards")

    assert delta_stat_cards(grid) == [
        ("Pajamos", "1.235", "planas 1.000", "gain", "+235"),
        ("Išlaidos", "346", "planas 900", "gain", "+554"),
        # no plan: planas 0, and saved over it reads as a loss
        ("Taupymas", "50", "planas 0", "loss", "-50"),
        ("Per dieną", "31,4", "planas 48,5", "gain", "+17,1"),
        ("Balansas", "839", "planas -602", "gain", "+1.441"),
    ]


def _two_types_planned_and_spent():
    for title, plan, spent in (("Maistas", 2000, 1234), ("Kuras", 1000, 1100)):
        ExpensePlanFactory(
            expense_type=ExpenseTypeFactory(title=title), year=1999, month=1, price=plan
        )
        _spent(2, spent, title)


def _two_types_and_last_years_one():
    _two_types_planned_and_spent()
    _spent(3, 700, "Kuras", year=1998)


def _a_day_plan_and_an_expense():
    DayPlanFactory(year=1999, month=1, price=10)
    _spent(2, 25, "Maistas")


# each Planas chart's data under its own id, its titles in a sentence's case
@time_machine.travel(date(1999, 2, 1), tick=False)
@pytest.mark.parametrize(
    "seed, script, expected",
    [
        # each type, biggest first, its fact beside its plan and the state they make
        pytest.param(
            _two_types_planned_and_spent,
            "chart-plan-data",
            {
                "categories": ["Maistas", "Kuras"],
                "target": [2000, 1000],
                "targetTitle": "Planas",
                "fact": [
                    {"y": 1234, "target": 2000, "state": "within"},
                    {"y": 1100, "target": 1000, "state": "near"},
                ],
                "factTitle": "Faktas",
            },
            id="plan",
        ),
        # the same rows against last year's January, which spent on one type alone
        pytest.param(
            _two_types_and_last_years_one,
            "chart-last-year-data",
            {
                "categories": ["Maistas", "Kuras"],
                "thisYear": [1234, 1100],
                "lastYear": [0, 700],
                "lastYearWhole": [],
                "state": "past",
                "year": 1999,
                "lastYearNumber": 1998,
                "thisYearTitle": "1999",
                "lastYearTitle": "1998",
            },
            id="last_year",
        ),
        # January 1999, past: no free money, 10 a day planned, 25 spent on the 2nd, no
        # projection
        pytest.param(
            _a_day_plan_and_an_expense,
            "chart-free-money-data",
            {
                "plan": [-10 * day for day in range(1, 32)],
                "fact": [0] + [-25] * 30,
                "state": "past",
                "projection": [],
                "factTitle": "Faktas",
                "planTitle": "Planas",
                "todayTitle": "Šiandien",
            },
            id="free_money",
        ),
    ],
)
def test_planas_hands_each_chart_its_data(
    main_user, client_logged, seed, script, expected
):
    main_user.year, main_user.month = 1999, 1
    main_user.save()
    # the Month tabs read no balance row
    with quiet_syncs():
        seed()

    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)

    assert script_json(content, script) == expected


# the Plan chart and the Last year chart pair up; the Free money chart stays outside
def test_planas_pairs_the_plan_chart_with_the_last_year_chart(client_logged):
    content = tab_fragment(client_logged, MONTH_TABS["plan"].url)
    pair = inside_div(content, "chart-pair")

    assert [
        CHART_CONTAINER.findall(pair),
        CHART_CONTAINER.findall(content.replace(pair, "")),
    ] == [
        ["chart-plan-container", "chart-last-year-container"],
        ["chart-free-money-container"],
    ]


# each path is served, and saves the month it names or keeps the one remembered
@pytest.mark.parametrize(
    "path, served",
    [
        pytest.param("/month/days/1/", (200, 1), id="a_month"),
        pytest.param("/month/days/12/", (200, 12), id="december"),
        pytest.param("/month/days/13/", (200, 5), id="past_december"),
        pytest.param("/month/days/0/", (200, 5), id="before_january"),
        pytest.param("/month/plan/", (200, 5), id="planas_bare_path_saves_none"),
        pytest.param("/month/plan/3/", (200, 3), id="planas_a_month"),
        pytest.param("/month/plan/13/", (200, 5), id="planas_past_december"),
    ],
)
def test_dienos_and_planas_save_the_month_their_path_names(
    path, served, main_user, client_logged
):
    main_user.month = 5
    main_user.save()

    response = client_logged.get(path)

    main_user.refresh_from_db()
    assert (response.status_code, main_user.month) == served


# a month out of range, read: the page itself cannot draw one, so only the read shows it
@pytest.mark.parametrize("month", [0, 13, 20, -1])
def test_get_month_falls_back_to_the_users_month(month):
    view = TabDays()
    view.request = SimpleNamespace(user=UserFactory.build(month=7))
    view.kwargs = {"month": month}

    assert view.get_month() == 7


# a month path saves its month alone; the remembered month, a bare path or a month
# out of range saves nothing, which only the UPDATE count tells
@pytest.mark.parametrize(
    "path, column, updates",
    [
        pytest.param("/month/plan/3/", '"month"', 1, id="month"),
        pytest.param("/month/plan/3/", '"year"', 0, id="not_year"),
        pytest.param("/month/", "", 0, id="nothing_on_the_bare_path"),
        pytest.param("/month/plan/", "", 0, id="nothing_on_planas_bare_path"),
        pytest.param("/month/plan/5/", "", 0, id="nothing_on_the_remembered_month"),
        pytest.param("/month/plan/13/", "", 0, id="nothing_past_december"),
        pytest.param("/month/days/0/", "", 0, id="nothing_before_january"),
    ],
)
def test_a_month_path_saves_only_a_new_month(
    path, column, updates, main_user, client_logged
):
    main_user.month = 5
    main_user.save()

    saved = count_queries(
        lambda: client_logged.get(path), starting_with="UPDATE", containing=column
    )

    assert saved == updates


def _queries(client, url, count, day_of, year):
    # the Month tabs read no balance row
    with quiet_syncs():
        while Expense.objects.count() < count:
            n = Expense.objects.count() + 1
            food = ExpenseTypeFactory(title=f"Type {n}")
            ExpenseFactory(
                date=date(year, 1, day_of(n)),
                expense_type=food,
                expense_name=ExpenseNameFactory(title=f"Name {n}", parent=food),
                attachment=f"1/1/{year}.01_{n}.jpg",
            )
    return count_queries(lambda: client.get(url))


@pytest.mark.parametrize(
    "url, day_of, year",
    [
        pytest.param(reverse("bookkeeping:tab_days"), lambda n: n, 1999, id="days"),
        pytest.param(reverse("bookkeeping:tab_plan"), lambda n: n, 1999, id="plan"),
        pytest.param(OPENED_DAY_URL, lambda n: 1, 1999, id="an_opened_day"),
        # Planas reads last year's month for the Last year chart
        pytest.param(
            reverse("bookkeeping:tab_plan"), lambda n: n, 1998, id="plan_last_year"
        ),
        pytest.param(
            reverse("bookkeeping:month_plan", args=[1]),
            lambda n: n,
            1999,
            id="plan_a_month_picked",
        ),
    ],
)
def test_view_month_query_count_does_not_grow_with_the_expenses(
    main_user, client_logged, url, day_of, year
):
    # the tabs draw the user's January 1999, where _queries puts this year's expenses
    main_user.year, main_user.month = 1999, 1
    main_user.save()
    two = _queries(client_logged, url, 2, day_of=day_of, year=year)

    assert _queries(client_logged, url, 6, day_of=day_of, year=year) == two


@pytest.mark.parametrize(
    "path",
    ["/month/xx/", "/month/1970-13-01/", "/month/1970-12-32/", "/month/targets"],
    ids=["not_a_date", "date_in_month_13", "date_on_day_32", "a_chart_by_its_name"],
)
def test_a_month_path_nothing_serves_is_a_404(path, client_logged):
    response = client_logged.get(path)

    assert response.status_code == 404


# an opened day reads no balance row
@pytest.mark.usefixtures("quiet_syncs")
@pytest.mark.parametrize(
    "markup, drawn",
    [
        pytest.param(
            _opening("div", "day-table__list")
            + r"\s*"
            + _opening("div", "alert")
            + r"\s*(.*?)\s*</div>",
            ["1999-01-01 dieną įrašų nėra"],
            id="its_notice",
        ),
        pytest.param(r"<[^>]*\shx-trigger=", [], id="no_listener"),
    ],
)
def test_an_empty_opened_day_draws_only_its_notice(
    client_logged, second_user, markup, drawn
):
    # the Expenses of the days either side, and another journal's of the day itself
    ExpenseFactory(date=date(1998, 12, 31))
    ExpenseFactory(date=date(1999, 1, 2))
    theirs = ExpenseTypeFactory(title="Theirs", journal=second_user.journal)
    ExpenseFactory(
        date=date(1999, 1, 1),
        account=AccountFactory(title="Their Account", journal=second_user.journal),
        expense_type=theirs,
        expense_name=ExpenseNameFactory(parent=theirs),
    )

    actual = client_logged.get(OPENED_DAY_URL).content.decode("utf-8")

    assert [_text(found) for found in re.findall(markup, actual, re.S)] == drawn


@pytest.mark.parametrize(
    "part", ["opened", "head", "rows", "acts", "foot", "image_modal"]
)
def test_an_opened_day_draws_each_of_its_parts(main_user, client_logged, part):
    with quiet_build(main_user):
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

    expected = {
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
        ],
        "rows": [
            [
                (reverse("expenses:update", args=[expense.pk]), "#mainModal"),
                ["1999-01-01", exception, type_, name, quantity, price, remark],
                file,
                "Cash",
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
                    ["image", image, "#imgModal", "/media/1/1/1999.01_milk.jpg"],
                ),
            )
        ],
        # each row's date opens its form, its bin its delete, as Expenses' list does
        "acts": both_ways(
            [act for expense in (beer, bread, milk) for act in EXPENSE_ACTS(expense.pk)]
        ),
        # a day's list sums no rows: the Day table's row above holds its totals
        "foot": [],
        # the Dienos tab holds the one image modal, so two opened days draw no second
        "image_modal": [],
    }

    assert actual[part] == expected[part]


OPENED_ROW = re.compile(r"<tr([^>]*)><td([^>]*)><div([^>]*)>")
EXPENSE_ROW = re.compile(r'<tr\b([^>]*\bhx-trigger="dblclick"[^>]*)>(.*?)</tr>')
CELL = re.compile(r"<td([^>]*)>(.*?)</td>")
EXPENSE_ACTS = lead_cell_forms("expenses:update", "expenses:delete")
PDF = re.compile(r'<a role="button"[^>]* href="([^"]*)" target="([^"]*)"')
IMAGE = re.compile(r'<button type="button"([^>]*\bdata-url="([^"]*)"[^>]*)>')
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
        "rows": [_expense_row(tr, row) for tr, row in EXPENSE_ROW.findall(html)],
        "acts": acts_both_ways(html),
        "foot": re.findall(r"<tfoot\b", html),
        "image_modal": IMAGE_MODAL.findall(html),
    }


def _expense_row(tr, row):
    (day_attrs, day), *texts, (_, file), (_, account) = CELL.findall(row)
    return [
        _act(tr),
        [
            re.match(lead_link(("main__date",)), f"<td{day_attrs}>{day}")[1],
            _has_class(day_attrs, "exception"),
        ]
        + [text for _, text in texts],
        _file(file),
        account,
    ]


def _act(html):
    """(the url its hx-get loads, the hx-target it lands in)."""
    return tuple(
        "".join(re.findall(rf'\b{name}="([^"]*)"', html))
        for name in ("hx-get", "hx-target")
    )


def _attribute(attrs, name):
    return "".join(re.findall(rf'\b{name}="[^"]*"', attrs))


def _file(cell):
    if pdf := PDF.search(cell):
        return ["pdf", *pdf.groups()]
    if image := IMAGE.search(cell):
        button, data_url = image.groups()
        return ["image", *_act(button), data_url]
    return []


def _without_whitespace(html):
    return re.sub(r"\s+", " ", re.sub(r"\s*([<>])\s*", r"\1", html))
