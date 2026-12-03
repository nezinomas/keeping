import io
import json
import re
from datetime import date

import pytest
import time_machine
from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from parameterized import parameterized
from PIL import Image

from ...accounts.models import AccountBalance
from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import FIND_TIP, NO_ANCHORING, TIP_BOX, Browser
from ...core.tests.utils import MONTH_NAMES
from ...debts.tests.factories import LendFactory
from ...expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ...incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ...journals.tests.factories import JournalFactory
from ...pensions.tests.factories import PensionFactory, PensionTypeFactory
from ...plans.tests.factories import (
    DayPlanFactory,
    ExpensePlanFactory,
    IncomePlanFactory,
    SavingPlanFactory,
)
from ...savings.tests.factories import SavingFactory, SavingTypeFactory
from ..tabs import INDEX_TABS, MONTH_TABS
from .factories import AccountWorthFactory
from .signals.helpers import buy, worth

pytestmark = pytest.mark.django_db

CHART_ROOTS = (
    "#chart-balance-container .highcharts-root,"
    " #chart-expenses-container .highcharts-root,"
    " #chart-incomes-expenses-container .highcharts-root"
)
PLAN_CHART = "chart-plan-container"
FREE_MONEY_CHART = "chart-free-money-container"
# `read_chart` expressions: the plot's top edge on the page, and the Free money
# chart's points that print a figure
PLOT_TOP = "c.container.getBoundingClientRect().top + c.plotTop"
FREE_MONEY_FIGURES = (
    "c.series.flatMap(s => s.points.filter(p => p.dataLabel"
    " && p.dataLabel.visibility !== 'hidden'))"
)
FREE_MONEY_FIGURE_TEXTS = (
    f"return {FREE_MONEY_FIGURES}.map(p => [p.x, p.dataLabel.textStr]);"
)
# the tooltip's lines on the 3rd, the fact's and the plan's
FREE_MONEY_TOOLTIP_ON_THE_3RD = (
    "c.tooltip.refresh([c.series[0].points[2], c.series[1].points[2]]);"
    " return c.tooltip.label.text.element.innerText.split('\\n').filter(Boolean);"
)
THE_26TH = date(1999, 1, 26)
MONTH_CHART_ROOTS = (
    f"#{PLAN_CHART} .highcharts-root, #{FREE_MONEY_CHART} .highcharts-root"
)
# a type at its plan, one at exactly 110 % of it and one a cent past that
PLAN_STATES = (("Within", 1000, 1000), ("Near", 1000, 1100), ("Over", 1000, 1101))
# (type, plan, spent): a fact over 110 %, up to it, at its plan, short of it, with no plan,
# too short for its bar to hold, held by less than the plot's left margin, and none
PLAN_PLACES = (
    ("Over", 30000, 40000),
    ("Near", 30000, 31000),
    ("Even", 30000, 30000),
    ("Short", 30000, 10000),
    ("Unplanned", 0, 3500),
    ("Tiny", 30000, 100),
    ("Snug", 30000, 2500),
    ("Unspent", 30000, 0),
)
ALL_PLAN_ROWS = dict.fromkeys((title for title, _, _ in PLAN_PLACES), True)
# the dev DB's longest fund name
LONGEST_FUND = "VALL - Vanguard FTSE GLB AL-CAP ETF"
# the dev DB's expense types, Laisvalaikis the longest
DEV_DB_EXPENSE_TYPES = (
    "Apranga Buitinės Būstas Darbas Gėrimai Kelionės Kita Laisvalaikis Maistas"
    " Mokesčiai Paskolos Sveikata Transportas Vaikas"
).split()
YEAR_STRIP = ".overview-grid__column:first-child .panel:first-child"
EXPENSE_PARTS = "#chart-expenses-container .highcharts-data-label text"
TWO_BIG_TYPES = [("Big", 12345000), ("Small", 4115000)]
# the expenses chart's one bar in a year with no expenses
NO_EXPENSES_TYPES = ["Išlaidų nėra"]
MONTH_CHARTS = ("chart-balance-container", "chart-incomes-expenses-container")
TOOLTIP_CHARTS = ("chart-expenses-container", *MONTH_CHARTS)
ACCOUNT_DELTA = "#accounts tbody tr:nth-child(%d) td:last-child"
TOTAL_DELTA = "#accounts tfoot td:last-child"
CLEAR = "rgba(0, 0, 0, 0)"
NO_INCOMES_TIP = "th > .tip[data-tip^='Nebūtinos išlaidos']"
# the letter headers' "?"s: both tips open on the € line, only € + F + P's names P
MONEY_FUND_TIP = "th > .tip[data-tip^='€ –']:not([data-tip*='P –'])"
MONEY_FUND_PENSION_TIP = "th > .tip[data-tip^='€ –'][data-tip*='P –']"
NO_INCOMES_BOX = f".table-responsive:has({NO_INCOMES_TIP})"
LONG_TYPE = "Type 6, the long one of eight"
LONG_TYPE_TIP = f".tip[data-tip='{LONG_TYPE}']"
EXPENSE_AXIS = "#chart-expenses-container .highcharts-yaxis-labels text"
BALANCE_MONTHS = "#chart-balance-container .highcharts-xaxis-labels text"
# a header's icon, a body cell's name, a header's "?" after its label and sum
TIPS = ("#accounts th .tip", "#accounts td .tip", NO_INCOMES_TIP)
# a cell's px from the right of the cell before it to its own content box
GUTTER_GAP = (
    " const gutter = c => c.getBoundingClientRect().left + c.clientLeft"
    "  - c.previousElementSibling.getBoundingClientRect().right;"
)
# the opened January's day table: `css(q)` the style of q's first match, its parts by
# name, PLAIN the 5th's first figure, and `gutter(c)`
DAY_TABLE_PARTS = (
    """
    const css = q => getComputedStyle(document.querySelector(q));
    const weight = q => parseFloat(css(q).fontWeight);
    const BOX = '#tab_content > .table-responsive';
    const BAND = '.day-table__band > th:nth-child(2)';
    const LONE_BAND = '.day-table__band > th:nth-child(3)';
    const HEAD = 'thead tr:last-child > th';
    const DAY = '#row-4 > td:first-child';
    const CELL = '#row-4 > td:nth-child(2)';
    const WEEKEND_CELL = '#row-2 > td:nth-child(2)';
    const TAUPYMAS = '#row-4 > td.main__group-start';
    const WEEKDAY = '#row-4 .day-table__weekday';
    const CHEVRON = '#row-4 .day-table__open';
    const OPENED_DAY = '#row-1 > td:nth-child(2)';
    const TODAY = '#row-7 > td:nth-child(2)';
    const PLAIN = '#row-5 > td:nth-child(2)';
    const OPENED = '.day-table__opened > td';
    const MARK = '#row-1 .day-table__highlight';
    const LIST = '.day-table__list';
    const [box, list] = [BOX, LIST].map(q => document.querySelector(q));
"""
    + GUTTER_GAP
)
# the Balansas tab's two tables, Balansas then Išlaidų statistika; a cell of their
# last body row, their Vidurkis and their Viso, read in each table
BALANCE_FOOT = """
    const tables = [...document.querySelectorAll('table.main')];
    const css = (q, t) => getComputedStyle(t.querySelector(q));
    const each = (q, read) => tables.map(t => read(css(q, t)));
    const weight = s => parseFloat(s.fontWeight);
    const BODY = 'tbody > tr:last-child > td:nth-child(2)';
    const AVERAGE = 'tfoot > tr:first-child > td:nth-child(2)';
    const TOTAL = 'tfoot > tr:last-child > td:nth-child(2)';
"""
# each row's left-ruled cells by position from 1, a colour as the token `tokens`
# names for it; no width: a scaled display snaps 1px to a device pixel
LEFT_RULES = (
    "const leftRules = rows => [...rows].map(tr =>"
    " [...tr.children].flatMap((c, i) => {"
    " const s = getComputedStyle(c);"
    " return s.borderLeftStyle === 'solid'"
    "  ? [[i + 1, tokens[s.borderLeftColor] ?? s.borderLeftColor]] : [];"
    " }));"
)
# the Plan chart's shapes' boxes, and `byPoint(f)` each fact's category to f(its point)
PLAN_POINTS = (
    "const box = shape => shape.element.getBoundingClientRect();"
    " const byPoint = f => Object.fromEntries(chart.series[0].points"
    ".map(point => [point.category, f(point)]));"
)
# the page's uncaught errors, gathered into window.errors from here on
CATCH_ERRORS = (
    " window.errors = []; addEventListener('error', e => errors.push(e.message));"
)
DEBTS_SWITCH = "#table-balance .switch"
# visible cells span every column; Space scrolls nothing, and the switch stays in the
# window, at the right end of Balansas' line (Q168, Q175)
DEBTS_OFF = {
    "checked": "false",
    "spans": [7],
    "in_view": True,
    "on_the_title_line": True,
    "scroll_y": 0,
    "page_scrolls": True,
}
DEBTS_ON = DEBTS_OFF | {"checked": "true", "spans": [11]}
# the debts switch's parts, their boxes and styles, and a table header's style
SWITCH_PARTS = """
    const own = document.querySelector(selector);
    const [track, knob, label] = ['track', 'knob', 'label']
        .map(part => own.querySelector('.switch__' + part));
    const [b, t, k, l] = [own, track, knob, label]
        .map(e => e.getBoundingClientRect());
    const [s, ts, ks, ls] = [own, track, knob, label].map(e => getComputedStyle(e));
    const header = getComputedStyle(document.querySelector('#table-balance thead th'));
    const alike = (...gaps) => gaps.every(gap => Math.abs(gap - gaps[0]) < 0.1);
"""
# focus the page's tab stop just before the one at `selector`
FOCUS_THE_STOP_BEFORE = (
    "(selector) => { const stops = [...document.querySelectorAll("
    "  'a[href], button, input, select, textarea, [tabindex]')]"
    "  .filter(e => e.tabIndex >= 0 && e.checkVisibility());"
    " stops[stops.indexOf(document.querySelector(selector)) - 1].focus(); }"
)
# CSS's named colours, `transparent` and `currentcolor` among them
NAMED_COLOURS = """
    aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue
    blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue
    cornsilk crimson currentcolor cyan darkblue darkcyan darkgoldenrod darkgray
    darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid
    darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey
    darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue firebrick
    floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green
    greenyellow grey honeydew hotpink indianred indigo ivory khaki lavender
    lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan
    lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon
    lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow
    lime limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid
    mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise
    mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace
    olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise
    palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple
    red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna
    silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal
    thistle tomato transparent turquoise violet wheat white whitesmoke yellow
    yellowgreen
""".split()


def test_chart_scripts_hold_no_colour_literal():
    # a chart reads the skin's tokens: a literal or a legacy token is the bug; the one
    # named colour allowed is an alpha step's `color-mix(..., N%, transparent)` (Q78)
    scripts = (
        "chart_index_months.js",
        "chart_index_expenses.js",
        "chart_month_plan.js",
        "chart_month_free_money.js",
        "chart_paper.js",
    )
    literal = re.compile(
        r"#\w+|\b(?:rgb|hsl|hwb|lab|lch|oklab|oklch|color)a?\(|--chart-[\w-]+"
        rf"|\b(?:{'|'.join(NAMED_COLOURS)})\b"
    )
    literals = {
        script: literal.findall(
            (settings.SITE_ROOT / "static" / "js" / script)
            .read_text(encoding="utf-8")
            .replace("%, transparent)", "%)")
        )
        for script in scripts
    }

    assert literals == dict.fromkeys(scripts, [])


def drawn_charts(page, roots):
    return page.evaluate(
        f"() => {{ return document.querySelectorAll('{roots}').length; }}"
    )


def reload_charts(test, roots):
    """Roots marked on load, then each read after one reload."""
    drawn_on_load = test.page.evaluate(
        f"() => {{ const drawn = document.querySelectorAll('{roots}');"
        " drawn.forEach(root => root.dataset.drawnOnLoad = '');"
        " window.draws = 0;"
        + CATCH_ERRORS
        # one counter, however many reloads a test reads
        + " window.countsDraws ||="
        " !!Highcharts.addEvent(Highcharts.Chart, 'load', () => window.draws++);"
        " htmx.trigger(document.body, 'reload');"
        " return drawn.length; }"
    )
    test.wait_until_idle()

    return {"drawn_on_load": drawn_on_load} | test.page.evaluate(
        f"() => {{ return {{roots: [...document.querySelectorAll('{roots}')]"
        ".map(root => 'drawnOnLoad' in root.dataset ? 'stale' : 'redrawn'),"
        " draws: window.draws, errors: window.errors}; }"
    )


# each mark under `q` read as the computed `keys` of its style
LOOK = (
    "const look = (q, ...keys) => [...document.querySelectorAll(q)]"
    "  .map(mark => keys.map(key => getComputedStyle(mark)[key]));"
)


# a day table's figures not in ink: its behind-plan figures
BEHIND = "figures.filter(([, , s]) => s.color !== ink)"


def _zero_part(key: str) -> str:
    """A `read_chart` expression: the y axis' part at 0, its band (`to`) or its rule
    (`value`)."""
    return f"c.yAxis[0].plotLinesAndBands.find(part => part.options.{key} === 0)"


def _one_key(read: str, key: str) -> str:
    """A chart script: the object `read` returns, its `key` alone."""
    return f"return (() => {{ {read} }})()[{json.dumps(key)}];"


def bars_painted(prop: str) -> str:
    """A `_read_plan` script: each Plan chart bar's computed `prop`, by its type."""
    return (
        "return Object.fromEntries(chart.series[0].points.map(point =>"
        f" [point.category, getComputedStyle(point.graphic.element).{prop}]));"
    )


def swatches_painted(prop: str, chart: str) -> str:
    """A chart script: each swatch's computed `prop` in the legend of `chart`'s
    Panel, by its state."""
    return (
        "return Object.fromEntries([...document.getElementById("
        f"'{chart}').closest('.panel').querySelectorAll("
        "'.chart-legend__swatch')].map(swatch =>"
        f" [swatch.dataset.state, getComputedStyle(swatch).{prop}]));"
    )


def tooltip_at(x: int) -> str:
    """A `read_chart` script's start: the tooltip opened on month `x`, its lines `tip`."""
    return (
        f"const at = c.series.map(s => s.points[{x}]);"
        " c.tooltip.refresh(c.options.tooltip.shared ? at : at[0]);"
        " const tip = c.tooltip.label.text.element.innerText.split('\\n')"
        "  .filter(Boolean);"
    )


def page_overflow(page):
    """How far the page runs past the window's width."""
    return page.evaluate(
        "() => { const page = document.documentElement;"
        " return page.scrollWidth - page.clientWidth; }"
    )


def _spend(title, price):
    """An expense of a type called `title`, its name under that type."""
    expense_type = ExpenseTypeFactory(title=title)
    ExpenseFactory(
        expense_type=expense_type,
        expense_name=ExpenseNameFactory(parent=expense_type),
        price=price,
    )


def _three_accounts():
    # Even, Gain and Loss: a Worth on, over and under each one's balance
    for title, have in (("Even", 10000), ("Gain", 15000), ("Loss", 5000)):
        account = AccountFactory(title=title)
        IncomeFactory(account=account, price=10000)
        AccountWorthFactory(account=account, price=have)


def _three_accounts_and_a_gain():
    _three_accounts()
    account = AccountFactory(title="Gain 2")
    IncomeFactory(account=account, price=10000)
    AccountWorthFactory(account=account, price=12000)


def _a_fund_up():
    fund = SavingTypeFactory(title="Up")
    buy(fund, 100000)
    worth(fund, 150000)


def _six_unnecessary_types():
    # six types and Taupymas: a list taller than its table
    journal = JournalFactory()
    types = [ExpenseTypeFactory(title=f"Type {n}") for n in range(6)]
    journal.unnecessary_savings = True
    journal.unnecessary_expenses = json.dumps([t.pk for t in types])
    journal.save()


def _eight_types_one_long():
    for n in range(1, 9):
        ExpenseTypeFactory(title=LONG_TYPE if n == 6 else f"Type {n}")


def _unnecessary_savings():
    journal = JournalFactory()
    journal.unnecessary_savings = True
    journal.save()


def _three_tips():
    _unnecessary_savings()
    AccountWorthFactory()


# a header tip's bubble against its cell, its scroll box, the window and the page;
# whole within 2px, since the points are whole pixels and its edges are not
TIP_BUBBLE = (
    "(selector) => {"
    + TIP_BOX
    + """
    const box = tip.closest('.table-responsive');
    const edge = box.getBoundingClientRect();
    const page = document.documentElement;
    return {
        lines: Math.round(lines),
        whole: !!at && Math.abs(at.right - at.left - width) < 2
            && Math.abs(at.bottom - at.top - height) < 2,
        below_its_header: !!at
            && at.top >= tip.closest('th').getBoundingClientRect().bottom,
        gap_is_8px: !!at && Math.abs(at.top - own.bottom - 8) < 2,
        in_the_window: !!at && at.left >= 0 && at.top >= 0
            && at.right <= innerWidth && at.bottom <= innerHeight,
        leaves_its_box: !!at && (at.left < edge.left || at.top < edge.top
            || at.right > edge.right || at.bottom > edge.bottom),
        box_scrolls: box.scrollWidth > box.clientWidth
            || box.scrollHeight > box.clientHeight,
        scrolled_short_of_its_end: box.scrollLeft > 0
            && box.scrollLeft + box.clientWidth < box.scrollWidth,
        page_overflow: page.scrollWidth - page.clientWidth,
    };
}"""
)
# where the bubble lies against its trigger: under it or beside it, 8px away, its
# middle on the trigger's
TIP_AGAINST_ITS_TRIGGER = (
    "(selector) => {"
    + TIP_BOX
    + """
    const under = !!at && at.top >= own.bottom - 1;
    const gap = under ? at.top - own.bottom : at.left - own.right;
    const off = under
        ? at.left + at.right - own.left - own.right
        : at.top + at.bottom - own.top - own.bottom;
    return {
        position: bubble.position,
        lines: Math.round(lines),
        side: !at ? 'none' : under ? 'under' : 'beside',
        gap_is_8px: !!at && Math.abs(gap - 8) < 2,
        middle_on_its_trigger: !!at && Math.abs(off) < 4,
    };
}"""
)


# the open bubble's fade read off its animation, not its moving opacity: its property,
# whether it takes time, its two opacities; `b` is `_open_tips_read`'s bubble style
TIP_FADE = """(() => {
    const [fade] = document.getAnimations().filter(a => a.effect.target === tip
        && a.effect.pseudoElement === '::before');
    return fade ? [fade.transitionProperty, parseFloat(b.transitionDuration) > 0,
        ...fade.effect.getKeyframes().map(k => k.opacity)] : [];
})()"""


def _no_rows():
    """Builds nothing: the letter headers' tips draw on a journal with no records."""


def _a_four_digit_cut():
    """12.000,00 of an unnecessary type in May 1999: from June, a cut of 2.000 a month,
    wide enough to wrap the Nebūtinos išlaidos header on a phone."""
    journal = JournalFactory()
    cut = ExpenseTypeFactory(title="Cut")
    journal.unnecessary_expenses = json.dumps([cut.pk])
    journal.save()
    ExpenseFactory(expense_type=cut, price=1_200_000, date=date(1999, 5, 1))


def _draws(reload):
    """A reload's charts: those drawn on load, each root's state, the draws."""
    return [reload["drawn_on_load"], reload["roots"], reload["draws"]]


def _errors(reload):
    return reload["errors"]


def _the_longest_names():
    # a funds table and the accounts table run wider than a phone's column; the
    # dev DB's longest fund and pension names
    IncomeFactory()
    SavingFactory(saving_type=SavingTypeFactory(title=LONGEST_FUND))
    PensionFactory(pension_type=PensionTypeFactory(title="Artea Ambicingas Index 16+"))


def _the_dev_db_expense_types():
    for title in DEV_DB_EXPENSE_TYPES:
        ExpenseTypeFactory(title=title)


def _a_day_of_the_dev_db_expense_types():
    _the_dev_db_expense_types()
    # the user's month, which a bare Dienos opens
    expense_type = ExpenseTypeFactory(title=DEV_DB_EXPENSE_TYPES[0])
    ExpenseFactory(
        date=date(1999, 12, 1),
        expense_type=expense_type,
        expense_name=ExpenseNameFactory(parent=expense_type),
    )


def _as_loaded(test):
    pass


def _hovering(selector: str):
    """A row's act: DevTools holds `:hover` on `selector`."""
    return lambda test: test.force_hover(selector)


def _join_a_long_type(test):
    """A long type's name joins the expenses, and the charts reload."""
    ExpenseFactory(
        expense_type=ExpenseTypeFactory(title="Laisvalaikis ir pramogos"),
        price=9000000,
    )
    reload_charts(test, CHART_ROOTS)


def _as_the_axis_label(test, prop: str):
    """A row's expected `prop`, as the expenses chart's value axis labels have it."""
    return test.style_of(EXPENSE_AXIS, prop)


def _is(value):
    """A row's expected `value`, as a function of the test."""
    return lambda _: value


def _token(name: str, prop: str = "color"):
    """A row's expected token `name`, in Chrome's computed form for `prop`."""
    return lambda test: test.skin(name, prop)


def _colours(names: list[str]):
    """A row's expected `[colour]` per element, one token of `names` each."""
    return lambda test: [[test.skin(name)] for name in names]


def _solid_edge(name: str):
    """A row's expected solid edge in token `name`."""
    return lambda test: ["solid", test.skin(name)]


def _pixels(shot, xs, ys) -> set[tuple[int, ...]]:
    """The colours of `shot` at every x of `xs` on every y of `ys`."""
    return {shot.getpixel((x, y)) for x in xs for y in ys}


def _press_the_first_day(test):
    test.page.locator("#row-1 > td").first.click()
    test.wait_until_idle()
    test.wait_two_frames()


def _a_debt_wider_than_a_phone():
    # its figures run wider than a phone's column
    LendFactory(price=2_000_000_000)


def _a_fund_and_a_pension():
    SavingFactory()
    PensionFactory()


TWO_TYPES = [("Transportas remontas", 60000), ("Transportas kuras", 180000)]


@pytest.mark.webtest
class BookkeepingIndex(TestCase, Browser):
    @parameterized.expand(
        [
            ("opens_its_form", "forms", 1),
            ("closes_its_menu", "menu_focused", False),
        ]
    )
    def test_a_pressed_nav_act_opens_its_form_and_closes_its_menu(
        self, _, role, expected
    ):
        url = reverse("incomes:new")
        self.open("/")
        act = self.page.locator(f"#main-nav button[hx-get='{url}']").first
        menu = act.locator("xpath=ancestor::div[@class='dropdown']").first
        menu.locator(".dropdown__btn").first.click()
        act.wait_for(state="visible", timeout=2000)
        act.click()
        self.wait_until_idle()
        forms = self.page.locator("#mainModal .modal-form").count()
        menu_focused = menu.evaluate("(e) => e.matches(':focus-within')")

        assert {"forms": forms, "menu_focused": menu_focused}[role] == expected

    # bars in one hue, each edged, laid across, named biggest first
    @parameterized.expand(
        [
            ("one_hue", TWO_TYPES, "fills", _colours(["data-tint"] * 2)),
            ("one_hue_with_no_expenses", [], "fills", _colours(["data-tint"])),
            ("edged_in_one_hue", TWO_TYPES, "strokes", _colours(["year-0"] * 2)),
            ("edged_in_one_hue_with_no_expenses", [], "strokes", _colours(["year-0"])),
            ("edged", TWO_TYPES, "edged", _is([True, True])),
            ("across", TWO_TYPES, "horizontal", _is(True)),
            (
                "named_biggest_first",
                TWO_TYPES,
                "types",
                _is(["Transportas kuras", "Transportas remontas"]),
            ),
            ("named_with_no_expenses", [], "types", _is(NO_EXPENSES_TYPES)),
        ]
    )
    def test_the_expenses_chart_draws_its_bars(self, _, spent, role, expected):
        assert self._expenses_chart(spent)[role] == expected(self)

    @parameterized.expand(
        [
            ("strokes", _colours(["data", "harm"])),
            ("unfilled", _is([["none"], ["none"]])),
            ("legend", _is(["Pajamos", "Išlaidos"])),
            ("markers", _is(["circle", "diamond"])),
        ]
    )
    def test_the_lines_chart_draws_two_marked_lines(self, role, expected):
        self._open_the_lines_chart([240000])

        drawn = self.page.evaluate(
            f"() => {{ {LOOK}"
            " const lines = '#chart-incomes-expenses-container ';"
            " const graphs = lines + '.highcharts-series .highcharts-graph';"
            " return {strokes: look(graphs, 'stroke'), unfilled: look(graphs, 'fill'),"
            " legend: [...document.querySelectorAll("
            "  lines + '.highcharts-legend-item text')].map(item => item.textContent)};"
            " }"
        )
        drawn["markers"] = self.read_chart(
            "chart-incomes-expenses-container", "return c.series.map(s => s.symbol);"
        )

        assert drawn[role] == expected(self)

    # a past year: 1.200€ and 2.400€ over twelve, nought ruled by nothing (Q122); a
    # rule and chip in their line's hue, the rule its width, dotted (Q196), named
    @parameterized.expand(
        [
            (f"{case}_{role}", spent, role, expected)
            for case, spent, hues, labels in (
                (
                    "both",
                    [240000],
                    ["data", "harm"],
                    ["Vidurkis: 100€", "Vidurkis: 200€"],
                ),
                ("no_expenses", [], ["data"], ["Vidurkis: 100€"]),
            )
            for role, expected in (
                ("rules", _colours(hues)),
                ("chips", _colours(hues)),
                ("as_wide_as_its_line", _is([True] * len(hues))),
                ("dotted", _is([True] * len(hues))),
                ("labels", _is(labels)),
            )
        ]
    )
    def test_the_lines_chart_rules_each_lines_average(self, _, spent, role, expected):
        assert self._lines_chart_rules(spent)[role] == expected(self)

    def _lines_chart_rules(self, spent):
        self._open_the_lines_chart(spent)

        return self.page.evaluate(
            f"() => {{ {LOOK}"
            " const chart = '#chart-incomes-expenses-container ';"
            " const rules = chart + '.highcharts-plot-line';"
            " const lines = look(chart + '.highcharts-series .highcharts-graph',"
            "  'strokeWidth');"
            " const widths = look(rules, 'strokeWidth');"
            " return {rules: look(rules, 'stroke'),"
            " chips: look(chart + '.chart-rule-label', 'color'),"
            " as_wide_as_its_line: widths.map(([width], i) => width === lines[i][0]),"
            " dotted: look(rules, 'strokeDasharray').map(([dash], i) => {"
            "  const w = parseFloat(widths[i][0]);"
            "  return dash === w + 'px, ' + 3 * w + 'px'; }),"
            " labels: [...document.querySelectorAll(chart + '.chart-rule-label')]"
            "  .map(l => l.textContent)}; }"
        )

    # a column a month in its sign's hue, nought's in the tint; figures muted, none
    # at nought nor below 768px; nought ruled in ink; one series, so no legend
    @parameterized.expand(
        [
            (f"{role}_{width}", width, role, expected)
            for width, figures in ((1500, ["0,3k", "-1,5k"]), (767, []))
            for role, expected in (
                (
                    "columns",
                    _colours(["data-tint", "harm-soft"] + ["data-tint"] * 10),
                ),
                ("column_edges", _colours(["year-0", "harm"] + ["year-0"] * 10)),
                ("figures", _is(figures)),
                ("figures_ink", _colours(["ink-muted"] * len(figures))),
                ("zero", lambda test: [[test.skin("ink")]]),
                ("zero_at", _is([0])),
                ("series", _is(1)),
                ("legend", _is(0)),
            )
        ]
    )
    def test_the_balance_chart_draws_a_column_a_month(self, _, width, role, expected):
        assert self._balance_chart(width)[role] == expected(self)

    @parameterized.expand([(1200, True), (1199, False)])
    def test_the_charts_stand_side_by_side_from_1200_and_stack_below(
        self, width, beside
    ):
        self.open_at(INDEX_TABS["charts"].url, width)
        a, b, c = self._boxes("#tab_content .panel")
        x, y, _lines = self._boxes("#tab_content .highcharts-plot-background")

        assert {
            "beside": a["top"] == b["top"] and a["right"] < b["left"],
            "stacked": b["top"] > a["bottom"],
            "same_width": a["width"] == b["width"],
            "plots_end_on_one_line": x["bottom"] == y["bottom"],
            "lines_below_full_width": c["top"] > max(a["bottom"], b["bottom"])
            and c["left"] == a["left"]
            and c["right"] == b["right"],
        } == {
            "beside": beside,
            "stacked": not beside,
            "same_width": True,
            "plots_end_on_one_line": beside,
            "lines_below_full_width": True,
        }

    # a year with no expenses draws no figure
    @parameterized.expand(
        [
            (f"{case}_{role}", width, spent, role, expected)
            for case, width, spent, figures in (
                ("1500", 1500, TWO_BIG_TYPES, ["123.450€ · 75,0%", "41.150€ · 25,0%"]),
                ("360", 360, TWO_BIG_TYPES, ["123.450€ · 75,0%", "41.150€ · 25,0%"]),
                ("no_expenses", 1500, [], []),
            )
            for role, expected in (("figures", figures), ("inside", True))
            # with no figure, every figure is inside: a row that cannot fail
            if figures or role == "figures"
        ]
    )
    def test_each_expense_bar_ends_in_its_whole_sum_and_share_inside_its_chart(
        self, _, width, spent, role, expected
    ):
        for title, price in spent:
            _spend(title, price)
        self.open_at(INDEX_TABS["charts"].url, width)

        inside = self.page.evaluate(
            "(parts) => { const chart = document.querySelector("
            "  '#chart-expenses-container svg').getBoundingClientRect();"
            " return [...document.querySelectorAll(parts)]"
            "  .every(f => f.getBoundingClientRect().right <= chart.right); }",
            EXPENSE_PARTS,
        )

        figures = self._texts(EXPENSE_PARTS)

        assert {"figures": figures, "inside": inside}[role] == expected

    # muted, and set as the value axis' labels are
    @parameterized.expand(
        [
            ("ink", "fill", lambda test, prop: test.skin("ink-muted", prop)),
            ("size", "fontSize", _as_the_axis_label),
            ("weight", "fontWeight", _as_the_axis_label),
        ]
    )
    def test_an_expense_figure_is_set_as_a_muted_axis_label(self, _, prop, expected):
        _spend("Big", 30000)
        self.open_at(INDEX_TABS["charts"].url, 1500)

        assert self.style_of(EXPENSE_PARTS, prop) == expected(self, prop)

    # on a phone: the room is laid out on load; once a long type's name joins, the bar
    # leaves its figure no room of its own, and the reload redraws it
    @parameterized.expand(
        [("on_load", _as_loaded), ("after_a_reload", _join_a_long_type)]
    )
    def test_the_widest_expense_figure_ends_inside_its_chart(self, _, act):
        ExpenseFactory(expense_type=ExpenseTypeFactory(title="Big"), price=10000000)
        self.open_at(INDEX_TABS["charts"].url, 360)
        act(self)

        assert self.widest_expense_figure_inside()

    # a money axis reads from 100 in thousands; the month axis names each month (a
    # phone every other one), and the tick past December prints empty
    @parameterized.expand(
        [
            (
                "expenses_money",
                1500,
                lambda test: test.y_axis_labels("chart-expenses-container"),
                ["0", "0,1k", "0,2k", "0,3k", "0,4k"],
            ),
            # a step already of 100s keeps Highcharts' own tick count: the phone's
            # axis prints its two ends, not five ticks, four of them blank (Q358)
            (
                "expenses_money_on_a_phone",
                360,
                lambda test: test._expense_axis_with(600000),
                ["0", "8,0k"],
            ),
            (
                "balance_money",
                1500,
                lambda test: test.y_axis_labels("chart-balance-container"),
                ["-0,6k", "-0,4k", "-0,2k", "0"],
            ),
            (
                "incomes_expenses_money",
                1500,
                lambda test: test.y_axis_labels("chart-incomes-expenses-container"),
                ["0", "0,2k", "0,4k", "0,6k"],
            ),
            (
                "months",
                1500,
                lambda test: test._texts(BALANCE_MONTHS),
                MONTH_NAMES,
            ),
            (
                "months_on_a_phone",
                360,
                lambda test: test._texts(BALANCE_MONTHS),
                [*MONTH_NAMES[::2], ""],
            ),
        ]
    )
    def test_each_chart_axis_prints_its_labels(self, _, width, labels, expected):
        self._open_charts_with_two_types(width)

        assert labels(self) == expected

    # March 1999: the current month drawn paler, the months after it gaps (December
    # already holds an expense, so it draws), its tooltip naming it so far
    @parameterized.expand(
        [
            (
                "draws_paler",
                "return c.series.map(s => [0, 2].map(x =>"
                "  getComputedStyle(s.points[x].graphic.element).fill));",
                lambda test: {
                    "chart-balance-container": [
                        [test.skin("data-tint"), test.faded("data-tint")]
                    ],
                    "chart-incomes-expenses-container": [
                        [test.skin("data"), test.faded("data")],
                        [test.skin("harm"), test.faded("harm")],
                    ],
                },
            ),
            (
                "gaps_the_months_after",
                "return c.series[0].points.map(p => p.y);",
                _is(
                    {
                        "chart-balance-container": [0, 0, 500, *[None] * 8, -100],
                        "chart-incomes-expenses-container": [0, 0, 500, *[None] * 8, 0],
                    }
                ),
            ),
            (
                "tooltip_names_it_so_far",
                tooltip_at(2) + " return tip[0];",
                _is(dict.fromkeys(MONTH_CHARTS, "Kovas (iki šiol)")),
            ),
        ]
    )
    @time_machine.travel("1999-03-15")
    def test_the_current_month_reads_as_unfinished(self, _, read, expected):
        self._open_charts_in_march()

        assert {
            chart: self.read_chart(chart, read) for chart in MONTH_CHARTS
        } == expected(self)

    # in ink; the lines chart's tooltip gives the month's balance too
    @parameterized.expand(
        [
            (
                "ink",
                "return getComputedStyle(c.tooltip.label.text.element).color;",
                lambda test: dict.fromkeys(TOOLTIP_CHARTS, test.skin("ink")),
            ),
            (
                "lines",
                "return tip;",
                _is(
                    {
                        "chart-expenses-container": ["Big", "300€ · 75,0%"],
                        "chart-balance-container": ["Sausis", "Balansas: -400€"],
                        "chart-incomes-expenses-container": [
                            "Sausis",
                            "Pajamos: 0€",
                            "Išlaidos: 400€",
                            "Balansas: -400€",
                        ],
                    }
                ),
            ),
        ]
    )
    def test_each_chart_tooltip_prints_whole_euros_in_ink(self, _, read, expected):
        self._open_charts_with_two_types(1500)

        assert {
            chart: self.read_chart(chart, tooltip_at(0) + f" {read}")
            for chart in TOOLTIP_CHARTS
        } == expected(self)

    # from 992 two columns, 1 : 1,3, or with a debt three, the middle widest; below 992
    # one; Panels apart as the tab's, the grid under the accounts as its columns
    @parameterized.expand(
        [
            (f"{shape}_{role}_{width}", shape == "three", width, role, expected)
            for shape, tracks, ratio in (
                ("two", 2, "one_to_one_three"),
                ("three", 3, "middle_widest"),
            )
            for width, beside in ((992, True), (991, False))
            for role, expected in (
                ("tracks", tracks if beside else 1),
                ("beside", beside),
                ("stacked", not beside),
                (ratio, beside),
                ("panels_apart_as_the_tabs", True),
                ("under_the_accounts_as_its_columns_apart", True),
            )
        ]
    )
    def test_the_overview_grid_sets_two_columns_or_three_with_a_debt_from_992(
        self, _, debt, width, role, expected
    ):
        if debt:
            LendFactory(closed=False)

        assert self._overview_grid(width)[role] == expected

    # each cell's ink, and its ground its row's: a sign colours the text alone
    @parameterized.expand(
        [
            (f"{name}_{role}", build, tab, cell, at, expected)
            for name, build, tab, cell, token in (
                # Delta's zero is drawn "ok": a gain, unlike every other zero (Q26)
                ("delta_ok", _three_accounts, "overview", ACCOUNT_DELTA % 1, "gain"),
                ("delta_gain", _three_accounts, "overview", ACCOUNT_DELTA % 2, "gain"),
                ("delta_loss", _three_accounts, "overview", ACCOUNT_DELTA % 3, "harm"),
                # Even + Gain + Loss: a zero, faint as every foot row's empty cell (Q223)
                ("delta_total", _three_accounts, "overview", TOTAL_DELTA, "ink-faint"),
                # the year strip's end, not highlighted: a figure, not a sign
                (
                    "year_end",
                    _three_accounts,
                    "overview",
                    f"{YEAR_STRIP} td:nth-child(2)",
                    "ink",
                ),
                # a signed total keeps its colour on the skin's ink total row (Q35)
                (
                    "delta_total_gain",
                    _three_accounts_and_a_gain,
                    "overview",
                    TOTAL_DELTA,
                    "gain",
                ),
                (
                    "profit_total",
                    _a_fund_up,
                    "funds",
                    "#savings tfoot td:last-child",
                    "gain",
                ),
                (
                    "zero_month",
                    _three_accounts,
                    "balance",
                    "#table-balance tbody tr:nth-child(2) td:nth-child(4)",
                    "ink-faint",
                ),
            )
            for role, at, expected in (
                ("ink", 0, _token(token)),
                ("on_its_rows_ground", 1, _is(True)),
            )
        ]
    )
    def test_a_figure_wears_its_signs_colour_as_text(
        self, _, build, tab, cell, at, expected
    ):
        build()
        self.open_at(INDEX_TABS[tab].url, 1500)

        assert self._looks(cell=cell)["cell"][at] == expected(self)

    # the year's 1 000,00 flow against an accounts' balance short of it, on each tab,
    # in the attention wash after a mark; one that agrees, bare
    @parameterized.expand(
        [
            (f"{name}_{role}", tab, table, balance, at, expected)
            for name, tab, table, balance, ground, mark in (
                (
                    "short_on_the_overview",
                    "overview",
                    "#accounts",
                    99900,
                    _token("attention-wash"),
                    '"! "',
                ),
                (
                    "short_on_the_balance",
                    "balance",
                    "#table-balance",
                    99900,
                    _token("attention-wash"),
                    '"! "',
                ),
                (
                    "agreeing_on_the_overview",
                    "overview",
                    "#accounts",
                    100000,
                    _is(CLEAR),
                    "none",
                ),
                (
                    "agreeing_on_the_balance",
                    "balance",
                    "#table-balance",
                    100000,
                    _is(CLEAR),
                    "none",
                ),
            )
            for role, at, expected in (("ground", 0, ground), ("mark", 1, _is(mark)))
        ]
    )
    def test_a_cash_flow_draws_attention_only_off_the_accounts_balance(
        self, _, tab, table, balance, at, expected
    ):
        assert self._cash_flow_check(tab, table, balance)[at] == expected(self)

    @parameterized.expand([(1500,), (360,)])
    def test_the_debts_switch_is_a_tab_stop(self, width):
        self._open_the_debts(width)
        self._tab_to_the_debts_switch()

        assert self.page.evaluate(
            "(selector) => { return document.activeElement.matches(selector); }",
            DEBTS_SWITCH,
        )

    # off as the tab opens; a press turns it on
    @parameterized.expand(
        [
            (f"{name}_{width}", width, press, shown)
            for width in (1500, 360)
            for name, press, shown in (
                ("unpressed", _as_loaded, DEBTS_OFF),
                ("click", lambda test: test._click_the_debts_switch(), DEBTS_ON),
                (
                    "enter",
                    lambda test: test._key_on_the_debts_switch("Enter"),
                    DEBTS_ON,
                ),
                (
                    "space",
                    lambda test: test._key_on_the_debts_switch("Space"),
                    DEBTS_ON,
                ),
            )
        ]
    )
    def test_the_debts_switch_shows_the_debts_once_pressed(
        self, _, width, press, shown
    ):
        self._open_the_debts(width)

        press(self)

        assert self._debts_switch() == shown

    # a Worth save's reload draws it afresh, off (Q173)
    @parameterized.expand(
        [
            (f"{name}_{width}", width, act)
            for width in (1500, 360)
            for name, act in (
                ("click", lambda test: test._click_the_debts_switch()),
                ("enter", lambda test: test._key_on_the_debts_switch("Enter")),
                ("space", lambda test: test._key_on_the_debts_switch("Space")),
                ("reload", lambda test: test.reload_the_tab()),
            )
        ]
    )
    def test_a_second_press_or_a_reload_turns_the_debts_switch_off(self, _, width, act):
        self._open_the_debts(width)
        self._click_the_debts_switch()

        act(self)

        assert self._debts_switch() == DEBTS_OFF

    # a hair track off, an ink one on, the knob paper: no hue (Q175); a pill track, a
    # round knob inset alike left then right; its label beside it, set as a header
    @parameterized.expand(
        [
            ("track_off", 0, "ts.backgroundColor", _token("hair", "backgroundColor")),
            ("track_on", 1, "ts.backgroundColor", _token("ink", "backgroundColor")),
            ("knob", 0, "ks.backgroundColor", _token("paper", "backgroundColor")),
            ("label", 0, "ls.color", _token("ink")),
            ("face", 0, "ls.fontFamily", _token("display", "fontFamily")),
            ("ground", 0, "s.backgroundColor", _is(CLEAR)),
            ("border", 0, "s.borderTopStyle", _is("none")),
            ("header_size", 0, "ls.fontSize === header.fontSize", _is(True)),
            ("header_weight", 0, "ls.fontWeight === header.fontWeight", _is(True)),
            (
                "pill",
                0,
                "alike(parseFloat(ts.borderRadius), t.height / 2)",
                _is(True),
            ),
            ("track_long", 0, "t.width > t.height", _is(True)),
            (
                "knob_round",
                0,
                "ks.borderRadius === '50%' && alike(k.width, k.height)",
                _is(True),
            ),
            (
                "knob_left",
                0,
                "alike(k.left - t.left, k.top - t.top, t.bottom - k.bottom)",
                _is(True),
            ),
            (
                "knob_right",
                1,
                "alike(t.right - k.right, k.top - t.top, t.bottom - k.bottom)",
                _is(True),
            ),
            ("label_apart", 0, "l.left - t.right > 0", _is(True)),
            (
                "hugs",
                0,
                "alike(b.left, t.left) && alike(b.right, l.right)"
                " && alike(b.height, Math.max(t.height, l.height))",
                _is(True),
            ),
            (
                "middle",
                0,
                "Math.abs(t.top + t.bottom - l.top - l.bottom) < 1",
                _is(True),
            ),
        ]
    )
    def test_each_part_of_the_debts_switch_wears_its_look(
        self, _, presses, read, expected
    ):
        self._press_the_debts_switch(presses)

        assert self.page.evaluate(
            f"(selector) => {{ {SWITCH_PARTS} return {read}; }}", DEBTS_SWITCH
        ) == expected(self)

    # an ink ring clear of its edge
    @parameterized.expand(
        [
            ("style", "s.outlineStyle", "solid"),
            ("ink", "s.outlineColor === ink", True),
            ("clear_of_its_edge", "parseFloat(s.outlineOffset) > 0", True),
        ]
    )
    def test_the_debts_switch_rings_its_keyboard_focus(self, _, read, expected):
        self.open_at(INDEX_TABS["balance"].url, 1500)
        self._tab_to_the_debts_switch()

        assert (
            self.page.evaluate(
                f"([selector, ink]) => {{ {SWITCH_PARTS} return {read}; }}",
                [DEBTS_SWITCH, self.skin("ink")],
            )
            == expected
        )

    def test_insert_clears_each_worth_row(self):
        AccountFactory(title="Account 0")
        AccountFactory(title="Account 1")
        self.open(INDEX_TABS["overview"].url)

        self.press_the_pill("bookkeeping:accounts_worth_new")
        price_ids = ["id_form-0-price", "id_form-1-price"]
        for price_id in price_ids:
            self.page.locator(f"#{price_id}").press_sequentially("5")
        self.page.locator("#_new").click()
        self.wait_until_idle()

        values = [
            self.page.locator(f"#{price_id}").input_value() for price_id in price_ids
        ]
        assert values == ["", ""]

    @parameterized.expand(
        [
            ("overview", "bookkeeping:accounts_worth_new", AccountFactory),
            ("funds", "bookkeeping:savings_worth_new", SavingTypeFactory),
            ("funds", "bookkeeping:pensions_worth_new", PensionTypeFactory),
        ]
    )
    def test_a_worth_saved_from_its_pill_reloads_the_tab_once_and_closes_the_modal(
        self, tab, url_name, owner_factory
    ):
        owner_factory()
        self.open(INDEX_TABS[tab].url)
        self.press_the_pill(url_name)
        self.page.evaluate(
            "() => { window.tabSwaps = 0;"
            " htmx.on('htmx:after:swap', e => {"
            " if (e.detail.ctx.target.id === 'tab_content') tabSwaps++; }); }"
        )
        self.page.locator("#id_form-0-price").press_sequentially("5")
        self.page.locator("#_close").click()
        self.wait_until_idle()

        assert self.page.evaluate(
            "() => { return {tab_swaps: tabSwaps,"
            " modal_hidden: document.getElementById('mainModalContainer').hidden,"
            " form: !!document.querySelector('#mainModal .modal-form')}; }"
        ) == {"tab_swaps": 1, "modal_hidden": True, "form": False}

    @parameterized.expand(
        [
            *(
                (tab.name, _the_longest_names, tab.url, _as_loaded)
                for tab in INDEX_TABS
            ),
            (
                "days_a_day_opened",
                _a_day_of_the_dev_db_expense_types,
                MONTH_TABS["days"].url,
                _press_the_first_day,
            ),
            ("plan", _the_dev_db_expense_types, MONTH_TABS["plan"].url, _as_loaded),
        ]
    )
    def test_every_tab_fits_a_phone(self, _, build, url, then):
        build()
        self.open_at(url, 360)
        then(self)

        assert page_overflow(self.page) == 0

    @parameterized.expand(
        [
            # a shut header tip, scrolled into view, grows no box: its bubble has none
            (
                "a_shut_header_tip",
                _six_unnecessary_types,
                INDEX_TABS["overview"].url,
                1500,
                NO_INCOMES_BOX,
                [False],
                NO_INCOMES_TIP,
            ),
            (
                "a_shut_header_tip_on_a_phone",
                _six_unnecessary_types,
                INDEX_TABS["overview"].url,
                360,
                NO_INCOMES_BOX,
                [False],
                NO_INCOMES_TIP,
            ),
            (
                "funds",
                _the_longest_names,
                INDEX_TABS["funds"].url,
                360,
                ".panel .table-responsive",
                [True, True],
                ".panel .table-responsive",
            ),
            # the no-incomes and debts tables: the year strip and forecast fit
            (
                "overview",
                _a_debt_wider_than_a_phone,
                INDEX_TABS["overview"].url,
                360,
                ".overview-grid .table-responsive",
                [False, False, True, True],
                ".overview-grid .table-responsive",
            ),
            # Month's day table with the dev DB's fourteen types, only on a phone
            (
                "month_days",
                _the_dev_db_expense_types,
                MONTH_TABS["days"].url,
                360,
                "#tab_content > .table-responsive",
                [True],
                "#tab_content > .table-responsive",
            ),
            (
                "month_days_on_a_desktop",
                _the_dev_db_expense_types,
                MONTH_TABS["days"].url,
                1500,
                "#tab_content > .table-responsive",
                [False],
                "#tab_content > .table-responsive",
            ),
        ]
    )
    def test_a_tables_box_scrolls_only_while_the_table_overflows_it(
        self, _, build, url, width, boxes, scrolls, in_view
    ):
        build()
        self.open_at(url, width)
        self.page.evaluate(
            "(selector) => { document.querySelector(selector)"
            "  .scrollIntoView({block: 'center'}); }",
            in_view,
        )

        fit = self.page.evaluate(
            "(boxes) => { return {width: innerWidth, scrolls: [...document"
            "  .querySelectorAll(boxes)].map(box => box.scrollWidth > box.clientWidth"
            "  || box.scrollHeight > box.clientHeight)}; }",
            boxes,
        ) | {"page_overflow": page_overflow(self.page)}

        assert fit == {"width": width, "page_overflow": 0, "scrolls": scrolls}

    # the cut and each header's "?", all muted, each "?" under a help cursor (Q166,
    # Q177): the Nebūtinos išlaidos header's, then the letter headers'
    @parameterized.expand(
        [
            (
                "cut",
                "th > .main__figure--muted",
                "color",
                _token("ink-muted"),
            ),
            ("hint", NO_INCOMES_TIP, "color", _token("ink-muted")),
            ("hint_cursor", NO_INCOMES_TIP, "cursor", _is("help")),
            ("money_fund_hint", MONEY_FUND_TIP, "color", _token("ink-muted")),
            ("money_fund_hint_cursor", MONEY_FUND_TIP, "cursor", _is("help")),
            (
                "money_fund_pension_hint",
                MONEY_FUND_PENSION_TIP,
                "color",
                _token("ink-muted"),
            ),
            (
                "money_fund_pension_hint_cursor",
                MONEY_FUND_PENSION_TIP,
                "cursor",
                _is("help"),
            ),
            # each letter header keeps its "?" on its own line (Q237)
            (
                "money_fund_unbroken",
                f"th:has(> {MONEY_FUND_TIP.removeprefix('th > ')})",
                "whiteSpace",
                _is("nowrap"),
            ),
            (
                "money_fund_pension_unbroken",
                f"th:has(> {MONEY_FUND_PENSION_TIP.removeprefix('th > ')})",
                "whiteSpace",
                _is("nowrap"),
            ),
        ]
    )
    def test_each_part_of_the_no_incomes_head_wears_its_look(
        self, _, part, prop, expected
    ):
        journal = JournalFactory()
        journal.unnecessary_expenses = json.dumps([ExpenseTypeFactory().pk])
        journal.save()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        assert self.page.evaluate(
            "([part, prop]) => {" + LOOK + " return look(part, prop); }", [part, prop]
        ) == [[expected(self)]]

    # whole under its header, past its box when taller than its room (€ + F's two
    # lines fit in it); a scrolled table's short of its end, where the mask would cut it
    @parameterized.expand(
        [
            (
                "the_list",
                _six_unnecessary_types,
                "overview",
                1500,
                NO_INCOMES_TIP,
                "nearest",
                8,
                False,
                True,
            ),
            (
                "the_list_on_a_phone",
                _six_unnecessary_types,
                "overview",
                360,
                NO_INCOMES_TIP,
                "nearest",
                8,
                False,
                True,
            ),
            (
                "a_scrolled_table",
                _eight_types_one_long,
                "balance",
                360,
                LONG_TYPE_TIP,
                "end",
                1,
                True,
                True,
            ),
            (
                "the_money_fund_letters",
                _no_rows,
                "overview",
                1500,
                MONEY_FUND_TIP,
                "nearest",
                2,
                False,
                False,
            ),
            (
                "the_money_fund_letters_on_a_phone",
                _no_rows,
                "overview",
                360,
                MONEY_FUND_TIP,
                "nearest",
                2,
                False,
                False,
            ),
            (
                "the_money_fund_pension_letters",
                _no_rows,
                "overview",
                1500,
                MONEY_FUND_PENSION_TIP,
                "nearest",
                3,
                False,
                True,
            ),
            (
                "the_money_fund_pension_letters_on_a_phone",
                _no_rows,
                "overview",
                360,
                MONEY_FUND_PENSION_TIP,
                "nearest",
                3,
                False,
                True,
            ),
            # a four-digit cut wraps the Nebūtinos išlaidos header and the head row
            # grows: each letter tip still opens under its header (Q259)
            (
                "the_money_fund_letters_under_a_wrapped_head",
                _a_four_digit_cut,
                "overview",
                360,
                MONEY_FUND_TIP,
                "nearest",
                2,
                False,
                False,
            ),
            (
                "the_money_fund_pension_letters_under_a_wrapped_head",
                _a_four_digit_cut,
                "overview",
                360,
                MONEY_FUND_PENSION_TIP,
                "nearest",
                3,
                False,
                True,
            ),
        ]
    )
    # the four-digit cut's month falls in the six before this today
    @time_machine.travel("1999-06-15")
    def test_a_header_tip_opens_whole_under_its_header(
        self, _, build, tab, width, tip, inline, lines, scrolled, leaves
    ):
        build()
        self.open_at(INDEX_TABS[tab].url, width)
        self.focus_tip(tip, inline)

        assert self.page.evaluate(TIP_BUBBLE, tip) == {
            "lines": lines,
            "whole": True,
            "below_its_header": True,
            "gap_is_8px": True,
            "in_the_window": True,
            "leaves_its_box": leaves,
            "box_scrolls": scrolled,
            "scrolled_short_of_its_end": scrolled,
            "page_overflow": 0,
        }

    # a scrolled table's header tip sets its text left, as TIPS' do (the plain box)
    def test_a_scrolled_tables_tip_sets_its_text_left(self):
        _eight_types_one_long()
        self.open_at(INDEX_TABS["balance"].url, 360)
        tip = LONG_TYPE_TIP
        self._tab_into(tip)

        assert (
            self.page.evaluate(
                "(selector) => {"
                + FIND_TIP
                + " return getComputedStyle(tip, '::before').textAlign; }",
                tip,
            )
            == "left"
        )

    def test_a_tip_with_no_room_under_its_header_opens_over_it_and_the_dock(self):
        _unnecessary_savings()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        find_header = (
            FIND_TIP + " const header = tip.closest('th').getBoundingClientRect();"
        )
        header_bottom = self.page.evaluate(
            "(selector) => {" + find_header + " return header.bottom; }",
            NO_INCOMES_TIP,
        )
        # the window ends 2px under the header, so the dock lies over it
        self.page.set_viewport_size({"width": 1500, "height": round(header_bottom) + 2})
        placed = self.page.evaluate(
            "(selector) => {" + find_header + " tip.focus({preventScroll: true});"
            " const own = tip.getBoundingClientRect();"
            " const middle = (own.left + own.right) / 2;"
            " const dock = document.querySelector('.quick-add').getBoundingClientRect();"
            " const at = y => document.elementsFromPoint(middle, y);"
            " return [innerHeight - header.bottom < 3,"
            "  at(dock.top + 3).some(e => e.matches('.quick-add')),"
            "  at(dock.top + 3)[0] === tip, at(header.top - 20)[0] === tip]; }",
            NO_INCOMES_TIP,
        )

        # no room under the header; 3px into the dock the bubble lies over it, and
        # 20px over the header it is drawn too
        assert placed == [True, True, True, True]

    def test_a_browser_without_anchoring_opens_a_tip_against_its_trigger(self):
        _three_tips()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        queries = self.page.evaluate(NO_ANCHORING)
        read = {}
        for name, tip in (("check", "#accounts td .tip"), ("list", NO_INCOMES_TIP)):
            self.focus_tip(tip)
            read[name] = self.page.evaluate(TIP_AGAINST_ITS_TRIGGER, tip)

        # one anchored query and two without; a Check on one line beside its
        # account, the list's two lines under its "?"
        against = {"position": "absolute", "gap_is_8px": True}
        against |= {"middle_on_its_trigger": True}
        assert (queries, read) == (
            3,
            {
                "check": against | {"side": "beside", "lines": 1},
                "list": against | {"side": "under", "lines": 2},
            },
        )

    # a header's icon (its button takes the focus), a body cell's name, a header's
    # "?" after its label and sum: nothing before the trigger is a stop
    @parameterized.expand(
        [
            ("refresh", TIPS[0], "#accounts th .tip button", "beside"),
            ("check", TIPS[1], TIPS[1], "beside"),
            ("unnecessary", TIPS[2], TIPS[2], "under"),
        ]
    )
    def test_tab_from_a_tip_cell_s_start_opens_its_trigger_s_tip(
        self, _, tip, trigger, side
    ):
        _three_tips()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        self._tab_into(tip)

        assert {
            "focused": self.page.evaluate(
                "(selector) => {"
                " return document.activeElement === document.querySelector(selector); }",
                trigger,
            ),
            "open": self._tip_opens(tip),
            "side": self.page.evaluate(TIP_AGAINST_ITS_TRIGGER, tip)["side"],
        } == {"focused": True, "open": True, "side": side}

    # paper on an ink ground, in the body face
    @parameterized.expand(
        [
            ("ground", "backgroundColor", "ink"),
            ("text", "color", "paper"),
            ("face", "fontFamily", "body"),
        ]
    )
    def test_an_open_tip_wears_the_skin(self, _, prop, token):
        assert self._open_tips_read(f"b.{prop}") == [self.skin(token, prop)] * 3

    # unshadowed, no arrow, in a rounded box that fades in, its text set left
    @parameterized.expand(
        [
            ("text_unshadowed", "b.textShadow", "none"),
            ("box_unshadowed", "b.boxShadow", "none"),
            ("no_arrow", "getComputedStyle(tip, '::after').content", "none"),
            ("padded_inside", "parseFloat(b.paddingLeft) > 0", True),
            ("border_box", "b.boxSizing", "border-box"),
            ("rounded", "parseFloat(b.borderRadius) > 0", True),
            ("fades_in", TIP_FADE, ["opacity", True, "0", "1"]),
            ("text_left", "b.textAlign", "left"),
        ]
    )
    def test_an_open_tip_draws_a_plain_box(self, _, read, expected):
        assert self._open_tips_read(read) == [expected] * 3

    def test_a_shut_tip_is_unseen(self):
        _three_tips()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        assert (
            self.page.evaluate(
                "(tips) => { return tips.map(q => getComputedStyle("
                "  document.querySelector(q), '::before').opacity); }",
                list(TIPS),
            )
            == ["0"] * 3
        )

    # one POST, then the tab's GET, which drops the stale mark; no error, and the
    # focus back on the icon
    @parameterized.expand(
        [
            (
                "posts_once_then_reloads",
                "sent",
                lambda test: [
                    ["POST", reverse("bookkeeping:regenerate_balances"), True],
                    ["GET", INDEX_TABS["overview"].url, False],
                ],
            ),
            (
                "redraws_the_tab",
                "!!document.querySelector('#accounts[data-stale]')",
                _is(False),
            ),
            ("throws_nothing", "errors", _is([])),
            (
                "gives_the_focus_back",
                "document.activeElement.id",
                _is("refresh-accounts"),
            ),
        ]
    )
    def test_space_on_the_refresh_icon_refreshes_the_tab_in_place(
        self, _, read, expected
    ):
        self._press_space_on_the_refresh_icon()

        assert self.page.evaluate(f"() => {{ return {read}; }}") == expected(self)

    # ink under the pointer DevTools holds on it
    def test_the_refresh_icon_inks_under_the_pointer(self):
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        self.force_hover("#refresh-accounts")

        assert self.style_of("#refresh-accounts", "color") == self.skin("ink")

    # a button drawn as the icon alone, muted at rest as the edit column's
    @parameterized.expand(
        [
            ("borderless", "borderTopStyle", _is("none")),
            ("no_ground", "backgroundColor", _is(CLEAR)),
            ("no_padding", "padding", _is("0px")),
            ("muted", "color", _token("ink-muted")),
        ]
    )
    def test_the_refresh_icon_is_a_bare_button(self, _, prop, expected):
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        assert self.style_of("#refresh-accounts", prop) == expected(self)

    # a mouse press leaves the focus on the icon after the reload; only a keyboard's
    # focus keeps its tip open off the hover
    @parameterized.expand(
        [
            ("mouse_focus", False, _as_loaded, "none"),
            ("keyboard_focus", True, _as_loaded, "block"),
            (
                "mouse_focus_hovered",
                False,
                _hovering(".tip:has(> #refresh-accounts)"),
                "block",
            ),
        ]
    )
    def test_the_refresh_icon_s_tip_stays_open_off_the_hover_for_keyboard_focus_only(
        self, _, by_keyboard, act, shown
    ):
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        act(self)

        # the tip's display transitions: read once it has settled
        assert (
            self.page.evaluate(
                "(byKeyboard) => new Promise(done => {"
                " const icon = document.getElementById('refresh-accounts');"
                " icon.focus({focusVisible: byKeyboard});"
                " const tip = icon.closest('.tip');"
                " Promise.all(tip.getAnimations({subtree: true}).map(a => a.finished))"
                "  .then(() => done(getComputedStyle(tip, '::before').display)); })",
                by_keyboard,
            )
            == shown
        )

    def _open_funds_with_a_long_and_a_short_name(self, width):
        # the longest fund name, beside a short pension name
        SavingFactory(saving_type=SavingTypeFactory(title=LONGEST_FUND))
        PensionFactory(pension_type=PensionTypeFactory(title="P"))
        self.open_at(INDEX_TABS["funds"].url, width)

    @parameterized.expand([(1500,), (1280,)])
    def test_the_funds_tables_start_their_figures_at_one_x(self, width):
        self._open_funds_with_a_long_and_a_short_name(width)

        # per table: the name column's width, the second column's left x
        funds, pensions = self.page.evaluate(
            "() => { return [...document.querySelectorAll('.panel table.main')]"
            ".map(t => { const name = t.querySelector('tbody td');"
            " return [name.getBoundingClientRect().width,"
            " name.nextElementSibling.getBoundingClientRect().left]; }); }"
        )
        assert funds == pensions

    def test_the_longest_fund_name_keeps_one_line_at_1500(self):
        self._open_funds_with_a_long_and_a_short_name(1500)

        assert (
            self.page.evaluate(
                "() => { const range = document.createRange();"
                " range.selectNodeContents("
                "document.querySelector('#savings tbody td'));"
                " return range.getClientRects().length; }"
            )
            == 1
        )

    @parameterized.expand(
        [
            # the band: five group heads, both Pervesta (not Parduota), row three's
            # columns 2, 4, 6, 10, 12; the foot's market value spans two cells
            (
                "funds",
                _a_fund_and_a_pension,
                INDEX_TABS["funds"].url,
                1500,
                ".panel table.main",
                [
                    [
                        [[i, "hair"] for i in (2, 3, 4, 5, 6)],
                        [[1, "hair"], [2, "hair"]],
                        [[i, "hair"] for i in (2, 4, 6, 10, 12)],
                        [[i, "hair-soft"] for i in (2, 4, 6, 10, 12)],
                        [[i, "hair-soft"] for i in (2, 4, 6, 10, 11)],
                    ]
                ]
                * 2,
            ),
            # Taupymas, Skolos and Pinigų srautas, the hidden debts included, band to
            # foot (not Parduota)
            (
                "balance",
                _a_fund_and_a_pension,
                INDEX_TABS["balance"].url,
                1500,
                "#table-balance table",
                [
                    [
                        [[i, "hair"] for i in (2, 3, 4)],
                        [[i, "hair"] for i in (5, 7, 11)],
                        *[[[i, "hair-soft"] for i in (5, 7, 11)]] * 14,
                    ]
                ],
            ),
            # Detailed's month table: each quarter's first month, then the rule
            # closing December, from the band to the foot
            (
                "detailed",
                IncomeFactory,
                "/detailed/",
                1280,
                ".month-table table",
                [
                    [
                        [[i, "hair"] for i in (3, 4, 5, 6)],
                        [[i, "hair"] for i in (5, 8, 11, 14)],
                        *[[[i, "hair-soft"] for i in (5, 8, 11)] + [[14, "hair"]]] * 2,
                    ]
                ],
            ),
        ]
    )
    def test_tables_rule_where_each_column_group_starts(
        self, _, build, url, width, tables, rules
    ):
        build()
        self.open_at(url, width)

        assert (
            self.page.evaluate(
                "([tables, tokens]) => {"
                + LEFT_RULES
                + " return [...document.querySelectorAll(tables)]"
                "  .map(t => leftRules(t.querySelectorAll('tr'))); }",
                [tables, {self.skin(token): token for token in ("hair", "hair-soft")}],
            )
            == rules
        )

    # a year that ends above zero; the cells are each table's first figure column
    # (Pajamos, the one expense type), unsigned, and the Balansas cell, signed
    @parameterized.expand(
        [
            (
                "average_muted",
                "each(AVERAGE, s => s.color)",
                lambda test: [test.skin("ink-muted")] * 2,
            ),
            (
                "total_in_ink",
                "each(TOTAL, s => s.color)",
                lambda test: [test.skin("ink")] * 2,
            ),
            (
                "average_weighs_a_body_row",
                "tables.map(t => weight(css(AVERAGE, t)) === weight(css(BODY, t)))",
                _is([True, True]),
            ),
            (
                "total_heavier_than_average",
                "tables.map(t => weight(css(TOTAL, t)) > weight(css(AVERAGE, t)))",
                _is([True, True]),
            ),
            (
                "average_ruled_under",
                "each(AVERAGE, s => [s.borderBottomStyle, s.borderBottomColor])",
                lambda test: [["solid", test.skin("hair-soft")]] * 2,
            ),
            (
                "foot_ruled_in_ink_above",
                "each(BODY, s => [s.borderBottomStyle, s.borderBottomColor])",
                lambda test: [["solid", test.skin("ink")]] * 2,
            ),
            (
                "total_balance_keeps_its_sign",
                "css('tfoot > tr:last-child > td:nth-child(4)', tables[0]).color",
                _token("gain"),
            ),
            # no savings, no debts: each foot row's empty cells, Vidurkis' blank
            # Balansas among them
            (
                "empty_cells_faint",
                "[...tables[0].querySelectorAll('tfoot > tr')].map(row =>"
                " [...row.querySelectorAll('[data-cell=\"empty\"]')]"
                ".map(c => getComputedStyle(c).color))",
                lambda test: [
                    [test.skin("ink-faint")] * 7,
                    [test.skin("ink-faint")] * 6,
                ],
            ),
        ]
    )
    def test_a_balance_foot_wears_each_rows_role(self, _, read, expected):
        IncomeFactory(date=date(1999, 1, 1), price=100000)
        ExpenseFactory(date=date(1999, 1, 1), price=10000)
        self.open_at(INDEX_TABS["balance"].url, 1500)

        assert self.page.evaluate(
            "() => {" + BALANCE_FOOT + f" return {read}; }}"
        ) == expected(self)

    def _tip_opens(self, selector: str) -> bool:
        # its box, not its opacity, which is still fading in as the tip opens
        return self.page.evaluate(
            "(selector) => { return getComputedStyle("
            "  document.querySelector(selector), '::before').display === 'block'; }",
            selector,
        )

    def _open_charts_in_march(self):
        IncomeFactory(date=date(1999, 3, 1), price=50000)
        ExpenseFactory(date=date(1999, 12, 1), price=10000)
        self.open_at(INDEX_TABS["charts"].url, 1500)

    def _cash_flow_check(self, tab: str, table: str, accounts_balance: int) -> list:
        """The year's Cash-flow cell: its fill and the mark before its figure."""
        IncomeFactory(price=100000)
        AccountBalance.objects.filter(year=1999).update(balance=accounts_balance)
        self.open_at(INDEX_TABS[tab].url, 1500)
        return self.page.evaluate(
            "(selector) => { const cell = document.querySelector(selector);"
            " return [getComputedStyle(cell).backgroundColor,"
            " getComputedStyle(cell, '::before').content]; }",
            f"{table} tfoot [data-check]",
        )

    def _expenses_chart(self, spent: list[tuple[str, int]]) -> dict:
        for title, price in spent:
            _spend(title, price)
        self.open_at(INDEX_TABS["charts"].url, 1500)
        drawn = self.page.evaluate(
            f"() => {{ {LOOK}"
            " const box = '#chart-expenses-container ';"
            " return {fills: look(box + '.highcharts-point', 'fill'),"
            " strokes: look(box + '.highcharts-point', 'stroke'),"
            " edged: look(box + '.highcharts-point', 'strokeWidth')"
            "  .map(([width]) => parseFloat(width) > 0),"
            " types: [...document.querySelectorAll("
            "  box + '.highcharts-xaxis-labels text')].map(label => label.textContent)};"
            " }"
        )
        drawn["horizontal"] = self.read_chart(
            "chart-expenses-container", "return c.inverted;"
        )
        return drawn

    def _balance_chart(self, width: int) -> dict:
        """A year's 500,00 income against 200,00 then 1.500,00 spent."""
        IncomeFactory(price=50000)
        ExpenseFactory(price=20000)
        ExpenseFactory(date=date(1999, 2, 1), price=150000)
        self.open_at(INDEX_TABS["charts"].url, width)
        drawn = self.page.evaluate(
            f"() => {{ {LOOK}"
            " const box = '#chart-balance-container ';"
            " const figures = box + '.highcharts-data-label text';"
            " return {columns: look(box + '.highcharts-point', 'fill'),"
            " column_edges: look(box + '.highcharts-point', 'stroke'),"
            " figures: [...document.querySelectorAll(figures)].map(f => f.textContent),"
            " figures_ink: look(figures, 'fill'),"
            " zero: look(box + '.highcharts-plot-line', 'stroke'),"
            " series: document.querySelectorAll("
            "  box + '.highcharts-series:not(.highcharts-markers)').length,"
            " legend: document.querySelectorAll(box + '.highcharts-legend-item')"
            "  .length}; }"
        )
        drawn["zero_at"] = self.read_chart(
            "chart-balance-container",
            "return c.yAxis[0].plotLinesAndBands.map(rule => rule.options.value);",
        )
        return drawn

    def _overview_grid(self, width: int) -> dict:
        self.open_at(INDEX_TABS["overview"].url, width)
        columns = self._boxes(".overview-grid__column")
        a, b = columns[:2]
        pairs = list(zip(columns, columns[1:]))
        year_strip, forecast = self._boxes(".overview-grid__column:first-child > *")
        layout = self.page.evaluate(
            "() => { const grid = document.querySelector('.overview-grid');"
            " const accounts = grid.previousElementSibling;"
            " const tab = getComputedStyle(grid.parentElement);"
            " return {under: grid.getBoundingClientRect().top"
            "  - accounts.getBoundingClientRect().bottom - parseFloat(tab.rowGap),"
            " tab: parseFloat(tab.rowGap),"
            " width: grid.getBoundingClientRect().width,"
            " gap: parseFloat(getComputedStyle(grid).columnGap),"
            " tracks: getComputedStyle(grid).gridTemplateColumns.split(' ').length};"
            " }"
        )
        # one fr of the two columns' 1 + 1,3, from the grid's width less its gap
        fr = (layout["width"] - layout["gap"]) / 2.3
        return {
            "tracks": layout["tracks"],
            "beside": all(
                left["top"] == right["top"] and left["right"] < right["left"]
                for left, right in pairs
            ),
            "stacked": all(top["bottom"] <= below["top"] for top, below in pairs),
            "one_to_one_three": a["width"] == pytest.approx(fr, abs=2)
            and b["width"] == pytest.approx(1.3 * fr, abs=2),
            "middle_widest": b["width"] > a["width"]
            and round(a["width"]) == round(columns[-1]["width"]),
            "panels_apart_as_the_tabs": round(forecast["top"] - year_strip["bottom"])
            == round(layout["tab"]),
            # the first two columns' gap, across or down
            "under_the_accounts_as_its_columns_apart": round(layout["under"])
            == round(max(b["left"] - a["right"], b["top"] - a["bottom"])),
        }

    def _open_the_lines_chart(self, spent: list[int]):
        """A year's 1.200,00 income and `spent`, on the charts tab."""
        IncomeFactory(price=120000)
        for price in spent:
            ExpenseFactory(price=price)
        self.open_at(INDEX_TABS["charts"].url, 1500)

    def _press_the_debts_switch(self, presses: int):
        self.open_at(INDEX_TABS["balance"].url, 1500)
        for _press in range(presses):
            self._click_the_debts_switch()
        self.wait_two_frames()

    def _tab_into(self, tip: str):
        """Tab from the start of the tip's cell."""
        self.page.evaluate(
            "(selector) => {" + FIND_TIP + " const cell = tip.closest('th, td');"
            " cell.tabIndex = -1; cell.focus(); }",
            tip,
        )
        self.page.keyboard.press("Tab")

    def _open_tips_read(self, read: str) -> list:
        """`read` of each tip in TIPS, opened by a Tab: `tip`, its bubble's style `b`."""
        _three_tips()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        reads = []
        for tip in TIPS:
            self._tab_into(tip)
            reads.append(
                self.page.evaluate(
                    "(selector) => {"
                    + FIND_TIP
                    + " const b = getComputedStyle(tip, '::before');"
                    f" return {read}; }}",
                    tip,
                )
            )
        return reads

    def _press_space_on_the_refresh_icon(self):
        """Space on the icon, each request htmx sends kept in `sent`, the tab's
        content marked stale: a reload drops the mark."""
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        self.page.evaluate(
            "() => { const cell = document.querySelector('#accounts th .tip')"
            ".closest('th');"
            " cell.tabIndex = -1; cell.focus();"
            " window.sent = [];"
            + CATCH_ERRORS
            + " document.addEventListener('htmx:before:request', e => {"
            "  const r = e.detail.ctx.request;"
            "  sent.push([r.method, new URL(r.action, location).pathname,"
            "   !!new Headers(r.headers).get('X-CSRFToken')]); });"
            " document.querySelector('#accounts').dataset.stale = ''; }"
        )
        self.page.keyboard.press("Tab")
        self.page.keyboard.press("Space")
        self.wait_until_idle()

    def _looks(self, **cells):
        """Each cell's colour, and whether its background is its row's first cell's."""
        return self.page.evaluate(
            "(cells) => { return Object.fromEntries(Object.entries(cells)"
            ".map(([k, q]) => {"
            " const cell = document.querySelector(q);"
            " const own = getComputedStyle(cell);"
            " const row = getComputedStyle(cell.parentElement.firstElementChild);"
            " return [k, [own.color, own.backgroundColor === row.backgroundColor]];"
            " })); }",
            cells,
        )

    def _expense_axis_with(self, price: int) -> list[str]:
        """The expense chart's axis labels once a third type, after the test's two,
        spends `price`."""
        ExpenseFactory(expense_type=ExpenseTypeFactory(title="Huge"), price=price)
        self.open(INDEX_TABS["charts"].url)
        return self.y_axis_labels("chart-expenses-container")

    def _open_charts_with_two_types(self, width: int):
        for title, price in (("Big", 30000), ("Small", 10000)):
            ExpenseFactory(expense_type=ExpenseTypeFactory(title=title), price=price)
        self.open_at(INDEX_TABS["charts"].url, width)
        self.wait_for_charts_to_fit()

    def _each(self, selector: str, read: str) -> list:
        """`read`, an expression of `e`, for each element `selector` matches."""
        return self.page.evaluate(
            f"(selector) => [...document.querySelectorAll(selector)].map(e => {read})",
            selector,
        )

    def _boxes(self, selector: str) -> list[dict]:
        return self._each(
            selector,
            "(({top, bottom, left, right, width}) => ({top, bottom, left, right,"
            " width}))(e.getBoundingClientRect())",
        )

    def widest_expense_figure_inside(self) -> bool:
        return self.page.evaluate(
            "() => { const box = document.querySelector('#chart-expenses-container svg')"
            "  .getBoundingClientRect();"
            f" const ends = [...document.querySelectorAll('{EXPENSE_PARTS}')]"
            "  .filter(f => f.textContent)"
            "  .map(f => f.getBoundingClientRect().right);"
            " return ends.length > 0 && Math.max(...ends) <= box.right; }"
        )

    def _texts(self, selector: str) -> list[str]:
        return self._each(selector, "e.textContent")

    def _open_the_debts(self, width: int):
        IncomeFactory()
        self.open_at(INDEX_TABS["balance"].url, width)

    def _click_the_debts_switch(self):
        self.page.locator(DEBTS_SWITCH).click()
        self.wait_two_frames()

    def _tab_to_the_debts_switch(self):
        """The switch reached by Tab, as a keyboard user does."""
        self.page.evaluate(FOCUS_THE_STOP_BEFORE, DEBTS_SWITCH)
        self.page.keyboard.press("Tab")

    def _key_on_the_debts_switch(self, key):
        """`key` pressed on the switch, reached by Tab."""
        self._tab_to_the_debts_switch()
        self.page.keyboard.press(key)
        self.wait_two_frames()

    def _debts_switch(self) -> dict:
        """Its state, the debt columns it shows, whether it is in the window and at
        its title line's right end, and how far the page has scrolled and can."""
        return self.page.evaluate(
            "(selector) => { const own = document.querySelector(selector);"
            " const at = own.getBoundingClientRect();"
            " const title = own.closest('.panel__title');"
            " const line_box = title.getBoundingClientRect();"
            " const line = document.createRange();"
            " line.selectNodeContents(title.firstChild);"
            " const text = line.getBoundingClientRect();"
            " const page = document.documentElement;"
            " const rows = document.querySelector('#table-balance table').rows;"
            " return {checked: own.getAttribute('aria-checked'),"
            " spans: [...new Set([...rows].map(row => [...row.cells]"
            "  .filter(c => c.checkVisibility())"
            "  .reduce((sum, c) => sum + c.colSpan, 0)))],"
            " in_view: at.left >= 0 && at.top >= 0"
            "  && at.right <= page.clientWidth && at.bottom <= innerHeight,"
            " on_the_title_line: at.top < text.bottom && at.bottom > text.top"
            "  && Math.abs(at.right - line_box.right) < 2,"
            " scroll_y: scrollY,"
            " page_scrolls: page.scrollHeight > innerHeight}; }",
            DEBTS_SWITCH,
        )

    def press_the_pill(self, url_name):
        url = reverse(url_name)
        self.page.locator(f".quick-add__pill[hx-get='{url}']").first.click()
        self.wait_until_idle()


@pytest.mark.webtest
class BookkeepingChartTabs(TestCase, Browser):
    # the index's and Month's chart tabs, each page opened on its first tab; a tab
    # opened by its URL is the reload test's row
    @parameterized.expand(
        [
            ("index", INDEX_TABS["overview"].url, "charts", CHART_ROOTS, 3),
            ("month", MONTH_TABS["days"].url, "plan", MONTH_CHART_ROOTS, 2),
        ]
    )
    def test_a_charts_tab_draws_its_charts_by_click(self, _, url, tab, roots, drawn):
        self.open(url)
        self.click_tab(tab)

        assert drawn_charts(self.page, roots) == drawn

    # opened by its URL and reloaded twice: a chart drawn by a script inside the tab
    # would draw again on every swap; a tab with no chart must find none to redraw;
    # the draws a row, the errors a row of their own
    @parameterized.expand(
        [
            (
                "index_overview",
                INDEX_TABS["overview"].url,
                CHART_ROOTS,
                _draws,
                [0, [], 0],
            ),
            (
                "index_charts",
                INDEX_TABS["charts"].url,
                CHART_ROOTS,
                _draws,
                [3, ["redrawn"] * 3, 3],
            ),
            (
                "month_days",
                MONTH_TABS["days"].url,
                MONTH_CHART_ROOTS,
                _draws,
                [0, [], 0],
            ),
            (
                "month_plan",
                MONTH_TABS["plan"].url,
                MONTH_CHART_ROOTS,
                _draws,
                [2, ["redrawn"] * 2, 2],
            ),
            (
                "index_overview_errors",
                INDEX_TABS["overview"].url,
                CHART_ROOTS,
                _errors,
                [],
            ),
            ("index_charts_errors", INDEX_TABS["charts"].url, CHART_ROOTS, _errors, []),
            (
                "month_days_errors",
                MONTH_TABS["days"].url,
                MONTH_CHART_ROOTS,
                _errors,
                [],
            ),
            (
                "month_plan_errors",
                MONTH_TABS["plan"].url,
                MONTH_CHART_ROOTS,
                _errors,
                [],
            ),
        ]
    )
    def test_a_reloaded_tab_redraws_cleanly(self, _, url, roots, read, expected):
        self.open(url)

        reloads = [reload_charts(self, roots) for _ in range(2)]

        assert [read(reload) for reload in reloads] == [expected] * 2


# PLAN_STATES' bars, fill and edge, the legend's swatch of the same state, and the
# two figures' inks, the fact over its plan (Q81-Q84): (part, read, token by key)
PLAN_PAINTS = (
    (
        "bar_fill",
        bars_painted("fill"),
        {"Within": "data-tint", "Near": "harm-pale", "Over": "harm-soft"},
    ),
    (
        "bar_edge",
        bars_painted("stroke"),
        {"Within": "year-0", "Near": "harm-soft", "Over": "harm"},
    ),
    (
        "swatch_fill",
        swatches_painted("backgroundColor", PLAN_CHART),
        {"within": "data-tint", "near": "harm-pale", "over": "harm-soft"},
    ),
    (
        "figure_ink",
        "const ink = series => getComputedStyle(series.points[0]"
        ".dataLabel.element.querySelector('text')).fill;"
        " return {fact: ink(chart.series[0]), plan: ink(chart.series[1])};",
        {"fact": "ink", "plan": "ink-muted"},
    ),
)


# PLAN_PAINTS' tokens by key; the legend in the theme's legend type, each swatch a
# square edged by its state; the month by the title, quieter, half its own size off
PLAN_PANEL_LOOKS = [
    *(
        (
            f"{part}_{key.lower()}",
            _one_key(read, key),
            _token(token),
        )
        for part, read, tokens in PLAN_PAINTS
        for key, token in tokens.items()
    ),
    (
        "legend_face",
        "return s(legend).fontFamily;",
        _token("display", "fontFamily"),
    ),
    ("legend_ink", "return s(legend).color;", _token("ink-muted")),
    (
        "legend_size",
        "return s(legend).fontSize === chart.options.legend.itemStyle.fontSize;",
        _is(True),
    ),
    (
        "swatches_square",
        "return swatches.map(swatch => { const box ="
        " swatch.getBoundingClientRect();"
        " return box.width > 2 && box.width === box.height; });",
        _is([True] * 3),
    ),
    *(
        (
            f"swatch_edged_{state}",
            "const edge = s(legend.querySelector("
            f"'.chart-legend__swatch[data-state=\"{state}\"]'));"
            " return [edge.borderTopStyle, edge.borderTopColor];",
            _solid_edge(token),
        )
        for state, token in (
            ("within", "year-0"),
            ("near", "harm-soft"),
            ("over", "harm"),
        )
    ),
    # the legend is the HTML one, which names the states
    (
        "no_chart_legend",
        "return Boolean(chart.legend.display);",
        _is(False),
    ),
    ("month_ink", "return s(aside).color;", _token("ink-muted")),
    (
        "month_weight",
        "return parseInt(s(aside).fontWeight)"
        " < parseInt(s(aside.parentElement).fontWeight);",
        _is(True),
    ),
    (
        "month_gap",
        "return parseFloat(s(aside).marginLeft) === parseFloat(s(aside).fontSize) / 2;",
        _is(True),
    ),
]
# the Plan Panel's parts a look row reads, inside its own Panel
PLAN_PANEL_PARTS = (
    "const s = getComputedStyle;"
    f" const panel = document.getElementById('{PLAN_CHART}').closest('.panel');"
    " const legend = panel.querySelector('.chart-legend');"
    " const swatches = [...legend.querySelectorAll('.chart-legend__swatch')];"
    " const aside = panel.querySelector('.panel__aside');"
)
# up to 110 % is a step short of over: paler than its fill, darker than the paper
# (Q82); a colour's lightness its channels' sum
PLAN_NEAR_PALER = (
    "const light = colour => colour.match(/\\d+/g).slice(0, 3)"
    ".reduce((sum, channel) => sum + Number(channel), 0);"
    " const fill = Object.fromEntries(chart.series[0].points.map(point =>"
    " [point.category, getComputedStyle(point.graphic.element).fill]));"
    " const probe = document.body.appendChild(document.createElement('i'));"
    " probe.style.color = 'var(--skin-paper)';"
    " const paper = getComputedStyle(probe).color; probe.remove();"
    " return light(fill.Over) < light(fill.Near) && light(fill.Near) < light(paper);"
)


@pytest.mark.webtest
class BookkeepingMonth(TestCase, Browser):
    # the dev DB's fourteen types on a phone; the day column read after the box
    # scrolls its end
    def test_the_day_tables_day_stays_pinned_as_its_box_scrolls(self):
        _the_dev_db_expense_types()
        self.open_at(MONTH_TABS["days"].url, 360)

        fit = self.page.evaluate(
            "() => {"
            " const box = document.querySelector('#tab_content > .table-responsive');"
            " box.scrollLeft = box.scrollWidth;"
            " const day = document.querySelector('#row-1 > td:first-child');"
            " return {scrolled: box.scrollLeft > 0,"
            "  pinned: Math.abs(day.getBoundingClientRect().left"
            "   - box.getBoundingClientRect().left) < 1}; }"
        )

        assert fit == {"scrolled": True, "pinned": True}

    # a phone keeps the two pills a day's spending needs, a desktop all six in a row
    @parameterized.expand(
        [
            (tab.name, width, labels)
            for tab in MONTH_TABS
            for width, labels in (
                (360, ["Išlaidos", "Importuoti čekį"]),
                (
                    1500,
                    [
                        "Išlaidos",
                        "Importuoti čekį",
                        "Pajamos",
                        "Taupymas",
                        "Pervedimai",
                        "Gertynės",
                    ],
                ),
            )
        ]
    )
    def test_the_quick_add_bar_shows_the_pills_its_width_has_room_for(
        self, tab, width, labels
    ):
        self.open_at(MONTH_TABS[tab].url, width)

        bar = self.page.evaluate(
            "() => { const bar = document.querySelector('.quick-add__bar');"
            " const shown = [...bar.querySelectorAll('.quick-add__pill')]"
            "  .filter(pill => pill.checkVisibility());"
            " return {labels: shown.map(pill => pill.textContent.trim()),"
            "  rows: new Set(shown.map(pill =>"
            "   Math.round(pill.getBoundingClientRect().top))).size,"
            "  overflow: bar.scrollWidth - bar.clientWidth}; }"
        )

        assert bar == {"labels": labels, "rows": 1, "overflow": 0}

    @parameterized.expand(
        [
            ("opens_closes_opens", "shown", [True, False, True]),
            ("throws_nothing", "errors", []),
        ]
    )
    def test_a_day_opens_closes_and_opens_again_after_two_month_swaps_without_an_error(
        self, _, role, expected
    ):
        ExpenseFactory(date=date(1999, 1, 1))
        self.open(MONTH_TABS["days"].url)
        self.page.evaluate("() => {" + CATCH_ERRORS + " }")
        for month in ("Vasaris", "Sausis"):
            self.page.locator(
                "xpath=//button[contains(concat(' ', @class, ' '), ' filter-line__item ')]"
                f"[.='{month}']"
            ).first.click()
            self.wait_until_idle()

        shown = []
        for _ in range(3):
            _press_the_first_day(self)
            shown.append(
                self.page.evaluate(
                    "() => { return document.querySelector("
                    "  '#row-1 + .day-table__opened').checkVisibility(); }"
                )
            )

        errors = self.page.evaluate("() => { return errors; }")

        assert {"shown": shown, "errors": errors}[role] == expected

    # Planas' money axes read from 100 in thousands (L15)
    @parameterized.expand(
        [
            (
                "plan",
                lambda test: test._open_plan((("Maistas", 300000, 100000),)),
                PLAN_CHART,
                ["0", "0,5k", "1,0k", "1,5k", "2,0k", "2,5k", "3,0k", "3,5k"],
            ),
            (
                "free_money",
                lambda test: test._open_free_money(spent=30000, day_plan=10000),
                FREE_MONEY_CHART,
                ["-4,0k", "-2,0k", "0", "2,0k"],
            ),
            # nothing above 0, its step of 100s counted from the lowest point (Q358)
            (
                "free_money_below_0",
                lambda test: test._open_free_money(spent=15000, day_plan=0),
                FREE_MONEY_CHART,
                ["-0,2k", "-0,1k", "0"],
            ),
        ]
    )
    def test_each_planas_chart_axis_reads_thousands(
        self, _, open_planas, chart, labels
    ):
        open_planas(self)

        assert self.y_axis_labels(chart) == labels

    # the plan's figure is a label, not a point: under the pointer it opens no tooltip
    def test_the_plan_chart_opens_no_tooltip_on_a_plan_figure(self):
        self._open_plan(PLAN_STATES)
        figure = self._plan_element(
            "return chart.series[1].points[0].dataLabel.element;"
        )

        # no actionability wait: a label under its chart's tracker is no click target
        figure.hover(force=True)

        assert (
            self._read_plan(
                "return chart.tooltip.isHidden === false ? 'open' : 'shut';"
            )
            == "shut"
        )

    # each fact inside its bar's end, past its bar, or past a mark its bar is short of,
    # on its middle, a gap off; each plan above its mark, none for 0 (Q77-Q86)
    @parameterized.expand(
        [
            *(
                (name, PLAN_PANEL_PARTS + read, expected, (PLAN_STATES,))
                for name, read, expected in PLAN_PANEL_LOOKS
            ),
            ("near_paler_than_over", PLAN_NEAR_PALER, _is(True), (PLAN_STATES,)),
            (
                "figures",
                "return chart.series.map(series => Object.fromEntries(series.points"
                ".filter(point => point.dataLabel)"
                ".map(point => [point.category, point.dataLabel.textStr])));",
                _is(
                    [
                        {
                            "Over": "400",
                            "Near": "310",
                            "Even": "300",
                            "Short": "100",
                            "Unplanned": "35",
                            "Tiny": "1",
                            "Snug": "25",
                            "Unspent": "0",
                        },
                        {
                            "Over": "300",
                            "Near": "300",
                            "Even": "300",
                            "Short": "300",
                            "Tiny": "300",
                            "Snug": "300",
                            "Unspent": "300",
                        },
                    ]
                ),
            ),
            (
                "places",
                PLAN_POINTS + " return byPoint(point => {"
                " const fact = box(point.dataLabel), bar = box(point.graphic),"
                " mark = box(point.targetGraphic);"
                " if (fact.left >= bar.left && fact.right < Math.min(bar.right, mark.left))"
                "  return 'inside its bar';"
                " if (fact.left > Math.max(bar.right, mark.right))"
                "  return bar.right >= mark.right ? 'past its bar' : 'past its mark';"
                " return 'touching'; });",
                _is(
                    {
                        "Over": "past its bar",
                        "Near": "past its bar",
                        "Even": "inside its bar",
                        "Short": "inside its bar",
                        "Unplanned": "past its bar",
                        "Tiny": "past its mark",
                        "Snug": "inside its bar",
                        "Unspent": "past its mark",
                    }
                ),
            ),
            (
                "plans_above_their_marks",
                PLAN_POINTS + " return byPoint(point => {"
                " const plan = (chart.series[1]?.points ?? []).find(p => p.x === point.x);"
                " return plan"
                "  ? box(plan.dataLabel).bottom <= box(point.targetGraphic).top"
                "  : 'no plan'; });",
                _is({**ALL_PLAN_ROWS, "Unplanned": "no plan"}),
            ),
            (
                "middles",
                "const middle = element => {"
                " const box = element.getBoundingClientRect();"
                " return (box.top + box.bottom) / 2; };"
                " return Object.fromEntries(chart.series[0].points.map(point =>"
                " [point.category, Math.abs(middle(point.dataLabel.element"
                ".querySelector('text')) - middle(point.graphic.element)) <= 2]));",
                _is(ALL_PLAN_ROWS),
            ),
            # the label's box, its padding in, the shared figure gap
            # from its bar's end or its reach
            (
                "gaps",
                "const axis = chart.yAxis[0];"
                " return Object.fromEntries(chart.series[0].points.map(point => {"
                " const label = point.dataLabel, end = axis.toPixels(point.y, true);"
                " let gap = label.x"
                "  - axis.toPixels(Math.max(point.y, point.target), true);"
                " if (label.x < end) gap = end - label.x - label.getBBox().width;"
                " return [point.category, Math.abs(gap - PAPER_LABEL_GAP_PX) <= 1]; }));",
                _is(ALL_PLAN_ROWS),
            ),
            (
                "tooltip",
                tooltip_at(0) + " return tip;",
                _is(
                    ["Over", "Faktas: 400€", "Planas: 300€"],
                ),
            ),
            (
                "plan_marks",
                "return chart.series[1].points.some(point => point.graphic);",
                _is(False),
            ),
            # on a phone a plan near 0 keeps its figure whole inside the plot, where
            # its mark sits, never cut by the plot's left edge
            (
                "plan_near_0_inside_its_plot_on_a_phone",
                "const plot = chart.container.getBoundingClientRect().left"
                " + chart.plotLeft;"
                " return Object.fromEntries(chart.series[1].points.map(point =>"
                " [point.category,"
                "  point.dataLabel.element.getBoundingClientRect().left >= plot]));",
                _is({"Big": True, "Small": True}),
                ((("Big", 100000, 100000), ("Small", 2000, 2000)), 360),
            ),
        ]
    )
    def test_each_part_of_the_plan_panel_draws_its_place_and_look(
        self, _, read, expected, opened=(PLAN_PLACES,)
    ):
        self._open_plan(*opened)

        assert self._read_plan(read) == expected(self)

    def _open_plan(self, rows: tuple[tuple[str, int, int], ...], width: int = 1280):
        """Each (type, plan, spent) in January 1999, Planas opened on it at `width`."""
        for title, plan, spent in rows:
            expense_type = ExpenseTypeFactory(title=title)
            ExpensePlanFactory(expense_type=expense_type, price=plan)
            ExpenseFactory(
                date=date(1999, 1, 1),
                expense_type=expense_type,
                expense_name=ExpenseNameFactory(parent=expense_type),
                price=spent,
            )
        self._open_planas(PLAN_CHART, width)

    def _open_planas(self, chart: str, width: int):
        """January's Planas at `width`, once `chart`'s series have drawn: Dienos
        remembers January, the month Planas then reads."""
        self.open_at(reverse("bookkeeping:month_days", args=[1]), width)
        self.click_tab("plan")
        # a bar or a line grows into place: its box is read once it has drawn
        self.wait_for_chart(
            chart, "return c.series.every(series => series.finishedAnimating);"
        )

    def _read_plan(self, read: str):
        """`read` runs on `chart`, the Plan chart."""
        return self.read_chart(PLAN_CHART, "const chart = c;" + read)

    def _plan_element(self, read: str):
        """The element `read` returns, run on `chart`, the Plan chart."""
        return self.chart_element(PLAN_CHART, "const chart = c;" + read)

    # each part of the Free money chart, and its legend swatch, in the look the
    # ticket names for it (A10, Q332); the figures muted, as any on a mark (Q349)
    @parameterized.expand(
        [
            *(
                (
                    f"{part}_line",
                    f"return getComputedStyle(c.series[{index}].graph.element).stroke;",
                    _token(token),
                )
                for part, index, token in (
                    ("fact", 0, "data"),
                    ("plan", 1, "ink-faint"),
                    ("projection", 2, "data"),
                )
            ),
            # the plan thinner than the fact, its projection as thick as the fact
            (
                "lines_widths",
                "const width = c.series.map(s =>"
                " Number(s.graph.element.getAttribute('stroke-width')));"
                " return [width[1] < width[0], width[2] === width[0]];",
                _is([True, True]),
            ),
            (
                "projection_dashed",
                "return c.series.map(s => !['', 'none']"
                ".includes(getComputedStyle(s.graph.element).strokeDasharray));",
                _is([False, False, True]),
            ),
            # the fact and its projection painted over the plan where they cross
            (
                "fact_over_plan",
                "const plan = c.series[1].group.element;"
                " return [0, 2].map(i => Boolean(plan.compareDocumentPosition("
                "c.series[i].group.element) & Node.DOCUMENT_POSITION_FOLLOWING));",
                _is([True, True]),
            ),
            *(
                (
                    name,
                    f"return getComputedStyle({_zero_part(key)}"
                    f".svgElem.element).{prop};",
                    _token(token),
                )
                for name, key, prop, token in (
                    ("band_below_0", "to", "fill", "harm-tint"),
                    ("rule_at_0", "value", "stroke", "ink"),
                )
            ),
            # the band tints the whole plot below 0, down to its bottom edge
            (
                "band_reaches_the_plots_bottom",
                f"const band = {_zero_part('to')}.svgElem.element"
                ".getBoundingClientRect();"
                f" const bottom = {PLOT_TOP} + c.plotHeight;"
                " return Math.abs(band.bottom - bottom) <= 1;",
                _is(True),
            ),
            (
                "today_rule",
                "return getComputedStyle(c.xAxis[0].plotLinesAndBands[0]"
                ".svgElem.element).stroke;",
                _token("hair"),
            ),
            (
                "figures_muted",
                f"return {FREE_MONEY_FIGURES}.map(p => getComputedStyle("
                "p.dataLabel.element.querySelector('text')).fill);",
                lambda test: [test.skin("ink-muted")] * 2,
            ),
            *(
                (
                    f"swatch_{state}_{part}",
                    _one_key(swatches_painted(prop, FREE_MONEY_CHART), state),
                    expected,
                )
                for state, part, prop, expected in (
                    ("fact", "stroke", "borderTopColor", _token("data")),
                    ("plan", "stroke", "borderTopColor", _token("ink-faint")),
                    ("projection", "stroke", "borderTopColor", _token("data")),
                    ("projection", "dashed", "borderTopStyle", _is("dashed")),
                    ("below", "fill", "backgroundColor", _token("harm-tint")),
                    ("below", "edge", "borderTopColor", _token("ink")),
                )
            ),
            # the plan's swatch a thinner stroke than the fact's, as its line
            (
                "swatch_plan_thinner",
                "const width = (() => { "
                + swatches_painted("borderTopWidth", FREE_MONEY_CHART)
                + " })(); return parseFloat(width.plan) < parseFloat(width.fact);",
                _is(True),
            ),
            # a line's swatch a stroke: wider and lower than the band's square, on the
            # legend text's middle
            (
                "line_swatches_strokes",
                f"const panel = document.getElementById('{FREE_MONEY_CHART}')"
                ".closest('.panel');"
                " const box = state => panel.querySelector("
                '`.chart-legend__swatch[data-state="${state}"]`)'
                ".getBoundingClientRect();"
                " const square = box('below');"
                " return ['fact', 'plan', 'projection'].map(state =>"
                " [box(state).width > square.width,"
                " box(state).height < square.height]);",
                _is([[True, True]] * 3),
            ),
            (
                "line_swatches_middle",
                "const align = (() => { "
                + swatches_painted("verticalAlign", FREE_MONEY_CHART)
                + " })(); return [align.fact, align.plan, align.projection];",
                _is(["middle"] * 3),
            ),
            # the Panel's HTML legend muted as the Plan chart's, and no legend drawn
            # in the chart
            (
                "legend_ink",
                f"return getComputedStyle(document.getElementById('{FREE_MONEY_CHART}')"
                ".closest('.panel').querySelector('.chart-legend__swatch')"
                ".closest('p')).color;",
                _token("ink-muted"),
            ),
            (
                "no_chart_legend",
                "return Boolean(c.container.querySelector('.highcharts-legend'));",
                _is(False),
            ),
            # the lines bare: no point wears a marker, the two figures are labels
            (
                "no_markers",
                "return c.series.some(s => s.points.some(p => p.graphic));",
                _is(False),
            ),
            # the projection no point the tooltip names
            (
                "projection_untracked",
                "return c.series.map(s => Boolean(s.tracker));",
                _is([True, True, False]),
            ),
        ]
    )
    def test_each_part_of_the_free_money_chart_wears_its_look(self, _, read, expected):
        self._open_free_money()

        assert self.read_chart(FREE_MONEY_CHART, read) == expected(self)

    # 26 spent on the 2nd. The 26th, 10 planned a day: the month ends 5 lower, the
    # tooltip names the fact first. The 3rd at 10,33: -268,67, -30,99 in whole euros
    @parameterized.expand(
        [
            (
                "figures",
                THE_26TH,
                1000,
                FREE_MONEY_FIGURE_TEXTS,
                [[26, "-26€"], [31, "-31€"]],
            ),
            (
                "tooltip",
                THE_26TH,
                1000,
                FREE_MONEY_TOOLTIP_ON_THE_3RD,
                ["3", "Faktas: -26€", "Planas: -30€"],
            ),
            (
                "today_chip",
                THE_26TH,
                1000,
                "return c.xAxis[0].plotLinesAndBands[0].label.element.textContent;",
                "Šiandien",
            ),
            # the chip upright, across the plot's top edge: clear of the value axis'
            # top label
            *(
                (
                    f"today_chip_{place}",
                    THE_26TH,
                    1000,
                    "const rule = c.xAxis[0].plotLinesAndBands[0];"
                    " const chip = rule.label.element.getBoundingClientRect();"
                    f" return {read};",
                    True,
                )
                for place, read in (
                    ("upright", "chip.width > chip.height"),
                    (
                        "across_the_plots_top",
                        f"chip.top <= {PLOT_TOP} && chip.bottom >= {PLOT_TOP}",
                    ),
                )
            ),
            (
                "whole_euro_figures",
                date(1999, 1, 3),
                1033,
                FREE_MONEY_FIGURE_TEXTS,
                [[3, "-26€"], [31, "-269€"]],
            ),
            (
                "whole_euro_tooltip",
                date(1999, 1, 3),
                1033,
                FREE_MONEY_TOOLTIP_ON_THE_3RD,
                ["3", "Faktas: -26€", "Planas: -31€"],
            ),
        ]
    )
    def test_the_free_money_chart_draws_todays_month(
        self, _, today, day_plan, read, expected
    ):
        self._open_free_money(spent=2600, today=today, day_plan=day_plan)

        assert self.read_chart(FREE_MONEY_CHART, read) == expected

    # the today chip faces the month's middle: right of its rule up to it, left past
    # it (Q353), so it stays whole in the chart on the month's last days on a phone
    @parameterized.expand(
        [
            ("the_15th", date(1999, 1, 15), 1280, ["right", True]),
            ("the_16th", date(1999, 1, 16), 1280, ["left", True]),
            ("the_30th_on_a_phone", date(1999, 1, 30), 360, ["left", True]),
        ]
    )
    def test_the_free_money_charts_today_chip_faces_the_months_middle(
        self, _, today, width, expected
    ):
        self._open_free_money(today=today, width=width)

        assert (
            self.read_chart(
                FREE_MONEY_CHART,
                "const rule = c.xAxis[0].plotLinesAndBands[0];"
                " const line = rule.svgElem.element.getBoundingClientRect();"
                " const chip = rule.label.element.getBoundingClientRect();"
                " const chart = c.container.getBoundingClientRect();"
                " return [chip.left >= line.right ? 'right'"
                " : chip.right <= line.left ? 'left' : 'on',"
                " chip.left >= chart.left && chip.right <= chart.right];",
            )
            == expected
        )

    # room above today's fact keeps its figure a gap under the today chip: a month spent
    # short of its plan draws today's fact at the axis' top, or just under it (A12)
    @parameterized.expand(
        [
            ("the_2nd_nothing_spent", date(1999, 1, 2), 0, 1280),
            ("the_16th_nothing_spent", date(1999, 1, 16), 0, 1280),
            ("the_26th", date(1999, 1, 26), 2600, 1280),
            ("the_26th_on_a_phone", date(1999, 1, 26), 2600, 360),
            ("the_26th_just_below_the_top", date(1999, 1, 26), 3000, 1280),
            ("the_26th_spent_down_to_0", date(1999, 1, 26), 3500, 1280),
        ]
    )
    def test_the_free_money_charts_today_figure_clears_the_plots_top_and_chip(
        self, _, today, spent, width
    ):
        self._open_free_money(spent=spent, today=today, width=width)

        assert self.read_chart(
            FREE_MONEY_CHART,
            "const chip = c.xAxis[0].plotLinesAndBands[0].label.element"
            ".getBoundingClientRect();"
            f" const box = {FREE_MONEY_FIGURES}[0].dataLabel.element"
            ".getBoundingClientRect();"
            f" return [box.top >= {PLOT_TOP},"
            " box.top >= chip.bottom + PAPER_LABEL_GAP_PX - 0.5"
            " || box.right <= chip.left || box.left >= chip.right];",
        ) == [True, True]

    # today's fact above its point, left of it, right of it on the month's 1st and 2nd
    # (Q344); the projected end right of its point, past the plot, whole (Q354)
    @parameterized.expand(
        [
            (
                "today_the_26th",
                date(1999, 1, 26),
                1280,
                ["above left", "on past_the_plot"],
            ),
            (
                "today_the_2nd",
                date(1999, 1, 2),
                1280,
                ["above right", "on past_the_plot"],
            ),
            (
                "today_the_3rd",
                date(1999, 1, 3),
                1280,
                ["above left", "on past_the_plot"],
            ),
            ("today_the_31st", date(1999, 1, 31), 1280, ["above left"]),
            (
                "today_the_30th_on_a_phone",
                date(1999, 1, 30),
                360,
                ["above left", "on past_the_plot"],
            ),
        ]
    )
    def test_the_free_money_charts_figures_sit_beside_their_points(
        self, _, today, width, expected
    ):
        self._open_free_money(today=today, width=width)

        assert (
            self.read_chart(
                FREE_MONEY_CHART,
                "const chart = c.container.getBoundingClientRect();"
                " const edge = chart.left + c.plotLeft + c.plotWidth;"
                f" return {FREE_MONEY_FIGURES}.map(p => {{"
                " const box = p.dataLabel.element.getBoundingClientRect();"
                " const x = chart.left + c.plotLeft + p.plotX,"
                " y = chart.top + c.plotTop + p.plotY;"
                " const whole = box.left >= chart.left"
                " && box.right <= chart.right - c.spacing[1] + 1;"
                " return (box.bottom <= y ? 'above' : box.top >= y ? 'below' : 'on')"
                " + ' ' + (box.right <= x ? 'left' : box.left >= edge ? 'past_the_plot'"
                " : box.left >= x ? 'right' : 'on') + (whole ? '' : ' cut');"
                " });",
            )
            == expected
        )

    # each figure's label the shared figure gap off its point across, and up or down
    # or centred on it
    @parameterized.expand(
        [("today_the_26th", date(1999, 1, 26)), ("today_the_2nd", date(1999, 1, 2))]
    )
    def test_the_free_money_charts_figures_keep_the_figure_gap(self, _, today):
        self._open_free_money(today=today)

        assert self.read_chart(
            FREE_MONEY_CHART,
            f"return {FREE_MONEY_FIGURES}.map(p => {{ const l = p.dataLabel;"
            " const near = gap => Math.abs(gap - PAPER_LABEL_GAP_PX) <= 1;"
            " const across = l.options.align === 'left'"
            "  ? l.translateX - p.plotX : p.plotX - l.translateX - l.width;"
            " const up = {top: l.translateY - p.plotY,"
            "  bottom: p.plotY - l.translateY - l.height}[l.options.verticalAlign];"
            " return [near(across), up === undefined"
            "  ? Math.abs(l.translateY + l.height / 2 - p.plotY) <= 1 : near(up)]; });",
        ) == [[True, True], [True, True]]

    # every day labelled from 768 px up, every third day below it (Q333, Q355), no two
    # labels touching in today's month, its plot narrowed by the end figure's margin
    @parameterized.expand(
        [
            ("wide", 1280, [str(day) for day in range(1, 32)]),
            ("phone", 360, [str(day) for day in range(1, 32, 3)]),
        ]
    )
    def test_the_free_money_chart_labels_its_days_by_width(self, _, width, labels):
        self._open_free_money(width=width)

        assert self.read_chart(
            FREE_MONEY_CHART,
            "const shown = [...c.container.querySelectorAll("
            "'.highcharts-xaxis-labels text')]"
            ".filter(t => getComputedStyle(t).visibility !== 'hidden'"
            " && t.getBBox().width > 0);"
            " const box = shown.map(t => t.getBoundingClientRect());"
            " return [shown.map(t => t.textContent),"
            " box.slice(1).every((b, i) => b.left > box[i].right)];",
        ) == [labels, True]

    # today's month draws its fact to today, a projection and a today rule; a past month
    # its whole fact, a coming month none; with no plans it is still drawn (A4, A5)
    @parameterized.expand(
        [
            ("today", date(1999, 1, 26), 1000, [[26, 31, 2], 1]),
            ("past", date(1999, 2, 10), 1000, [[31, 31], 0]),
            ("coming", date(1998, 12, 10), 1000, [[0, 31], 0]),
            ("no_plans_at_all", date(1999, 2, 10), 0, [[31, 31], 0]),
        ]
    )
    def test_the_free_money_chart_draws_its_month(self, _, today, day_plan, expected):
        self._open_free_money(spent=0, today=today, day_plan=day_plan)

        assert (
            self.read_chart(
                FREE_MONEY_CHART,
                "return [c.series.map(s => s.points.length),"
                " c.xAxis[0].plotLinesAndBands.length];",
            )
            == expected
        )

    # 0 and its rule stay on the axis in a month wholly above it (A11) and far below it,
    # its savings 30.000 past no income, so no tick of its own reaches 0 (Q350)
    @parameterized.expand(
        [
            ("above", IncomePlanFactory, 1000, 0, "p.y > 0"),
            ("below", SavingPlanFactory, 0, 2600, "p.y < 0"),
        ]
    )
    def test_the_free_money_chart_draws_its_zero_rule_in_a_month_wholly_off_it(
        self, _, plan_factory, day_plan, spent, side
    ):
        # a plan's income is the year's median, so every month plans it
        for month in range(1, 13):
            plan_factory(month=month, price=3000000)

        self._open_free_money(spent=spent, day_plan=day_plan)

        assert self.read_chart(
            FREE_MONEY_CHART,
            f"const rule = {_zero_part('value')};"
            f" return [c.series.every(s => s.points.every(p => {side})),"
            " c.yAxis[0].min <= 0, c.yAxis[0].max >= 0,"
            " rule.svgElem.element.getBBox().width > 0];",
        ) == [True, True, True, True]

    def _open_free_money(
        self,
        spent: int = 2600,
        today: date = date(1999, 1, 26),
        width: int = 1280,
        day_plan: int = 1000,
    ):
        """January 1999 on `today`, a Day plan of `day_plan` and `spent` on the 2nd,
        Planas opened on it at `width`."""
        if day_plan:
            DayPlanFactory(year=1999, month=1, price=day_plan)
        if spent:
            ExpenseFactory(date=date(1999, 1, 2), price=spent)
        with time_machine.travel(today):
            self._open_planas(FREE_MONEY_CHART, width)

    # 1,00 planned a day, 2,50 spent on Saturday the 2nd: its Diena over plan, washed,
    # on a grey weekend row, no figure 0,00; behind plan bolder than an ink figure
    @parameterized.expand(
        [
            (
                "over",
                "rows.flatMap(tr => [...tr.querySelectorAll("
                "'[data-plan=\"over\"] > .day-table__highlight')]"
                ".map(mark => [day(tr), getComputedStyle(mark).backgroundColor]))",
                lambda t: [["2", t.skin("attention-wash")]],
            ),
            (
                "behind_ink",
                BEHIND + ".map(([d, , s]) => [d, s.color])",
                lambda t: [["2", t.skin("harm")]],
            ),
            (
                "behind_bolder",
                BEHIND + ".map(([d, , s]) => [d, parseFloat(s.fontWeight) > plain])",
                _is([["2", True]]),
            ),
            (
                "fills",
                "[...new Set(rows.flatMap(tr => [...tr.children].slice(1)"
                ".map(td => (tr.dataset.day || '') + ' '"
                " + getComputedStyle(td).backgroundColor)))].sort()",
                lambda t: [
                    f" {CLEAR}",
                    f"week-start {CLEAR}",
                    f"weekend {t.skin('band')}",
                ],
            ),
        ]
    )
    def test_the_day_table_colours_only_its_plan_states(self, _, read, expected):
        DayPlanFactory(year=1999, month=1, price=100)
        ExpenseFactory(date=date(1999, 1, 2), price=250)
        self.open_at(reverse("bookkeeping:month_days", args=[1]), 1500)

        looks = self.page.evaluate(
            "(ink) => {"
            " const rows = [...document.querySelectorAll('.day-table tbody tr[id]')];"
            " const day = tr => tr.id.slice(4);"
            " const figures = rows.flatMap(tr => [...tr.querySelectorAll("
            "  'td.main__figure')].filter(td => td.textContent.trim())"
            "  .map(td => [day(tr), td, getComputedStyle(td)]));"
            " const plain = parseFloat(figures.find(([, , s]) =>"
            "  s.color === ink)[2].fontWeight);"
            f" return {read}; }}",
            self.skin("ink"),
        )

        assert looks == expected(self)

    # January 1999: the 1st a Friday, opened; the 2nd a Saturday; the 4th a Monday;
    # the 5th an ordinary day; today the 7th
    @parameterized.expand(
        [
            (
                "band_rule",
                1500,
                "css(BAND).borderBottomColor",
                _token("hair", "borderBottomColor"),
            ),
            (
                "day_ground",
                1500,
                "css(DAY).backgroundColor",
                _token("paper", "backgroundColor"),
            ),
            ("day_face", 1500, "css(DAY).fontFamily", _token("body", "fontFamily")),
            ("weekday", 1500, "css(WEEKDAY).color", _token("ink-muted")),
            (
                "weekend_weekday",
                1500,
                "css('#row-2 .day-table__weekday').color",
                _token("ink"),
            ),
            ("chevron", 1500, "css(CHEVRON).color", _token("ink-muted")),
            (
                "opened_chevron",
                1500,
                "css('#row-1 .day-table__open').color",
                _token("ink"),
            ),
            (
                "week_start_rule",
                1500,
                "css(CELL).borderTopColor",
                _token("hair", "borderTopColor"),
            ),
            (
                "today_rule_over",
                1500,
                "css(TODAY).borderTopColor",
                _token("ink", "borderTopColor"),
            ),
            (
                "today_rule_under",
                1500,
                "css(TODAY).borderBottomColor",
                _token("ink", "borderBottomColor"),
            ),
            (
                "opened_rule",
                1500,
                "css(OPENED).borderBottomColor",
                _token("hair", "borderBottomColor"),
            ),
            (
                "opened_ground",
                1500,
                "css(OPENED).backgroundColor",
                _token("paper", "backgroundColor"),
            ),
            ("today_ruled_over", 1500, "css(TODAY).borderTopStyle", _is("solid")),
            ("today_ruled_under", 1500, "css(TODAY).borderBottomStyle", _is("solid")),
            ("box", 1500, "css(BOX).containerType", _is("inline-size")),
            ("table", 1500, "css('.day-table').borderCollapse", _is("separate")),
            ("band_centred", 1500, "css(BAND).textAlign", _is("center")),
            ("band_ruled", 1500, "css(BAND).borderBottomStyle", _is("solid")),
            (
                "band_blank_bare",
                1500,
                "css('.day-table__band > th:first-child').borderBottomStyle",
                _is("none"),
            ),
            (
                "head_one_line",
                1500,
                "css(HEAD + ':nth-child(2)').whiteSpace",
                _is("nowrap"),
            ),
            ("head_pinned", 1500, "css(HEAD + ':first-child').position", _is("sticky")),
            (
                "head_over_the_rows",
                1500,
                "[[HEAD + ':first-child', HEAD + '.main__group-start'],"
                " [DAY, '#row-4 > .main__group-start']]"
                ".map(([pin, under]) => (parseInt(css(pin).zIndex) || 0)"
                " > (parseInt(css(under).zIndex) || 0))",
                _is([True, True]),
            ),
            ("day_one_line", 1500, "css(DAY).whiteSpace", _is("nowrap")),
            ("day_pressed", 1500, "css(DAY).cursor", _is("pointer")),
            ("weekday_box", 1500, "css(WEEKDAY).display", _is("inline-block")),
            (
                "weekday_holds_its_name",
                1500,
                "[...document.querySelectorAll('.day-table__weekday')]"
                ".map(e => e.scrollWidth <= e.clientWidth)",
                _is([True] * 31),
            ),
            (
                "weekday_apart",
                1500,
                "parseFloat(css(WEEKDAY).marginLeft) > 0",
                _is(True),
            ),
            (
                "weekday_smaller",
                1500,
                "parseFloat(css(WEEKDAY).fontSize) < parseFloat(css(DAY).fontSize)",
                _is(True),
            ),
            (
                "weekend_weekday_bold",
                1500,
                "weight('#row-2 .day-table__weekday') > weight(WEEKDAY)",
                _is(True),
            ),
            ("chevron_box", 1500, "css(CHEVRON).display", _is("inline-block")),
            (
                "chevron_apart",
                1500,
                "parseFloat(css(CHEVRON).marginLeft) > 0",
                _is(True),
            ),
            (
                "chevron_smaller",
                1500,
                "parseFloat(css(CHEVRON).fontSize) < parseFloat(css(WEEKDAY).fontSize)",
                _is(True),
            ),
            (
                "chevron_turns",
                1500,
                "[css(CHEVRON).transitionProperty,"
                " parseFloat(css(CHEVRON).transitionDuration) > 0]",
                _is(["transform", True]),
            ),
            (
                "chevron_turned",
                1500,
                "!['none', css(CHEVRON).transform]"
                ".includes(css('#row-1 .day-table__open').transform)",
                _is(True),
            ),
            (
                "opened_row_unruled",
                1500,
                "css(OPENED_DAY).borderBottomColor",
                _is(CLEAR),
            ),
            (
                "opened_row_rule_kept_solid",
                1500,
                "css(OPENED_DAY).borderBottomStyle",
                _is("solid"),
            ),
            ("opened_row_bold", 1500, "weight(OPENED_DAY) > weight(PLAIN)", _is(True)),
            (
                "week_start_ruled",
                1500,
                "css(CELL).borderTopStyle",
                _is("solid"),
            ),
            ("today_bold", 1500, "weight(TODAY) > weight(PLAIN)", _is(True)),
            ("today_bare", 1500, "css(TODAY).backgroundColor", _is(CLEAR)),
            (
                "highlighter_haloed_in_its_wash",
                1500,
                "css(MARK).boxShadow.startsWith(css(MARK).backgroundColor)"
                " && parseFloat(css(MARK).boxShadow.split(' ').pop()) > 0",
                _is(True),
            ),
            (
                "total_joins_its_types",
                1500,
                "[...document.querySelectorAll("
                "'.day-table > * > tr > .day-table__total')]"
                ".map(c => Math.round(gutter(c)))",
                _is([0] * (1 + 31 + 1)),
            ),
            (
                "taupymas_band_as_islaidos_textTransform",
                1500,
                "css(LONE_BAND).textTransform === css(BAND).textTransform",
                _is(True),
            ),
            (
                "taupymas_band_as_islaidos_letterSpacing",
                1500,
                "css(LONE_BAND).letterSpacing === css(BAND).letterSpacing",
                _is(True),
            ),
            (
                "taupymas_band_as_islaidos_fontSize",
                1500,
                "css(LONE_BAND).fontSize === css(BAND).fontSize",
                _is(True),
            ),
            (
                "taupymas_band_as_islaidos_fontFamily",
                1500,
                "css(LONE_BAND).fontFamily === css(BAND).fontFamily",
                _is(True),
            ),
            (
                "taupymas_band_as_islaidos_color",
                1500,
                "css(LONE_BAND).color === css(BAND).color",
                _is(True),
            ),
            (
                "taupymas_band_as_islaidos_fontWeight",
                1500,
                "css(LONE_BAND).fontWeight === css(BAND).fontWeight",
                _is(True),
            ),
            (
                "taupymas_band_as_islaidos_borderBottomStyle",
                1500,
                "css(LONE_BAND).borderBottomStyle === css(BAND).borderBottomStyle",
                _is(True),
            ),
            (
                "opened_day_crosses_no_gutter",
                1500,
                "css(OPENED).borderLeftStyle",
                _is("none"),
            ),
            (
                "day_column_unruled",
                1500,
                "[...new Set([...document.querySelectorAll('.day-table > * > tr')]"
                ".filter(tr => tr.children.length > 1).flatMap(tr => ["
                "getComputedStyle(tr.children[0]).borderRightStyle,"
                " getComputedStyle(tr.children[1]).borderLeftStyle]))]",
                _is(["none"]),
            ),
            (
                "today_figures_in_their_columns",
                1500,
                "[...document.querySelectorAll('#row-7 > .main__group-start')]"
                ".map((c, i) => { const above = document.querySelectorAll("
                "'#row-6 > .main__group-start')[i];"
                " const start = e => e.getBoundingClientRect().left + e.clientLeft"
                " + parseFloat(getComputedStyle(e).paddingLeft);"
                " return Math.round(start(c) - start(above)); })",
                _is([0, 0]),
            ),
            (
                "total_head_as_its_neighbours",
                1500,
                "weight(HEAD + '.day-table__total') === weight(HEAD + ':nth-child(2)')",
                _is(True),
            ),
            (
                "total_bold",
                1500,
                "weight('#row-4 > .day-table__total') > weight(PLAIN)",
                _is(True),
            ),
            (
                "opened_room_above",
                1500,
                "parseFloat(css(OPENED).paddingTop) > 0",
                _is(True),
            ),
            (
                "opened_more_room_below",
                1500,
                "parseFloat(css(OPENED).paddingBottom)"
                " > parseFloat(css(OPENED).paddingTop)",
                _is(True),
            ),
            ("opened_flush_left", 1500, "css(OPENED).paddingLeft", _is("0px")),
            ("opened_flush_right", 1500, "css(OPENED).paddingRight", _is("0px")),
            ("opened_ruled", 1500, "css(OPENED).borderBottomStyle", _is("solid")),
            (
                "list_pinned",
                1500,
                "[css(LIST).position, css(LIST).left]",
                _is(["sticky", "0px"]),
            ),
            ("list_box", 1500, "css(LIST).boxSizing", _is("border-box")),
            ("list_scrolls_alone", 1500, "css(LIST).overflowX", _is("auto")),
            (
                "list_narrower_than_its_box",
                1500,
                "list.offsetWidth < box.clientWidth",
                _is(True),
            ),
            (
                "list_fills_a_phone_s_box",
                360,
                "list.offsetWidth === box.clientWidth",
                _is(True),
            ),
            ("list_inset", 1500, "parseFloat(css(LIST).paddingLeft) > 0", _is(True)),
            ("list_flush_on_a_phone", 360, "css(LIST).paddingLeft", _is("0px")),
            ("list_head_unpinned", 1500, "css(LIST + ' thead th').left", _is("auto")),
            (
                "list_head_wraps",
                1500,
                "css(LIST + ' thead th').whiteSpace",
                _is("normal"),
            ),
            # a day row greys with its pinned cell, an opened day keeps its paper (Q43);
            # one row at a time: DevTools forgets a held :hover when the next is set
            (
                "hovered_pinned_cell",
                1500,
                "css(DAY).backgroundColor",
                _token("hair-soft", "backgroundColor"),
                _hovering("#row-4"),
            ),
            (
                "hovered_cell",
                1500,
                "css(CELL).backgroundColor",
                _token("hair-soft", "backgroundColor"),
                _hovering("#row-4"),
            ),
            (
                "hovered_weekend_cell",
                1500,
                "css(WEEKEND_CELL).backgroundColor",
                _token("hair-soft", "backgroundColor"),
                _hovering("#row-2"),
            ),
            (
                "hovered_ground_cut_by_taupymas_gutter",
                1500,
                "css(TAUPYMAS).borderLeftColor",
                _token("paper", "borderLeftColor"),
                _hovering("#row-4"),
            ),
            (
                "hovered_taupymas_gutter_ruled",
                1500,
                "css(TAUPYMAS).borderLeftStyle",
                _is("solid"),
                _hovering("#row-4"),
            ),
            (
                "hovered_opened_day",
                1500,
                "css(OPENED).backgroundColor",
                _token("paper", "backgroundColor"),
                _hovering(".day-table__opened"),
            ),
        ]
    )
    def test_each_part_of_the_opened_day_table_draws_its_look(
        self, _, width, read, expected, act=_as_loaded
    ):
        self._open_the_first_day(width)
        act(self)

        assert self.page.evaluate(
            "() => {" + DAY_TABLE_PARTS + f" return {read}; }}"
        ) == expected(self)

    # of two rules between rows one draws, read as painted: the skin hides the other by
    # its width; the 4th a Monday, the 3rd a Sunday
    @parameterized.expand(
        [
            ("week_start", "1999-01-07", "#row-3", "#row-4", ["band", "hair"]),
            ("today", "1999-01-07", "#row-6", "#row-7", ["paper", "ink"]),
            (
                "today_before_a_week_start",
                "1999-01-03",
                "#row-3",
                "#row-4",
                ["ink", "paper"],
            ),
            ("ordinary", "1999-01-07", "#row-4", "#row-5", ["hair-soft", "paper"]),
            (
                "a_later_week_start",
                "1999-01-03",
                "#row-10",
                "#row-11",
                ["band", "hair"],
            ),
            (
                "today_on_the_first",
                "1999-01-01",
                "thead tr:last-child",
                "#row-1",
                ["ink", "paper"],
            ),
        ]
    )
    def test_where_two_day_table_rules_meet_one_draws(
        self, _, today, upper, lower, drawn
    ):
        with time_machine.travel(today):
            self.open_at(reverse("bookkeeping:month_days", args=[1]), 1500)

            x, above, below = self.page.evaluate(
                "([upper, lower]) => {"
                " document.querySelector(lower).scrollIntoView({block: 'center'});"
                " const cell = s => document.querySelector(s + ' > :nth-child(2)')"
                "  .getBoundingClientRect();"
                " const [up, low] = [cell(upper), cell(lower)];"
                " return [Math.round((low.left + low.right) / 2),"
                "  Math.round(up.bottom) - 1, Math.round(low.top)]; }",
                [upper, lower],
            )
            shot = self._shot()
        # the five tokens paint five colours, so a pixel names one
        painted = {
            self._rgb(token): token
            for token in ("paper", "band", "hair", "hair-soft", "ink")
        }

        assert (
            len(painted),
            [
                painted.get(shot.getpixel((x, y)), shot.getpixel((x, y)))
                for y in (above, below)
            ],
        ) == (5, drawn)

    # each block's first cell stands a gutter from the cell before, wider than that
    # cell's padding, and painted paper over its whole height: it cuts the row's rules
    @parameterized.expand(
        [
            ("band", ".day-table__band"),
            ("head", "thead tr:last-child"),
            ("week_start", "#row-4"),
            ("weekday", "#row-5"),
            ("weekend", "#row-2"),
            ("total", "tfoot tr"),
        ]
    )
    def test_a_day_table_row_parts_its_blocks_by_a_paper_gutter(self, _, row):
        self._open_the_first_day(1500)

        gutters = self.page.evaluate(
            "(selector) => {"
            + GUTTER_GAP
            + " const row = document.querySelector('.day-table ' + selector);"
            " row.scrollIntoView({block: 'center'});"
            " return [...row.querySelectorAll(':scope > .main__group-start')]"
            "  .map(c => { const r = c.getBoundingClientRect();"
            " const before = c.previousElementSibling;"
            " return [gutter(c) > parseFloat(getComputedStyle(before).paddingRight),"
            "  Math.round(r.left), Math.round(r.left + c.clientLeft),"
            "  Math.round(r.top), Math.round(r.bottom)]; }); }",
            row,
        )
        shot = self._shot()

        assert [
            (wide, _pixels(shot, range(left, right), range(top, bottom)))
            for wide, left, right, top, bottom in gutters
        ] == [(True, {self._rgb("paper")})] * 2

    def test_a_day_tables_gutters_keep_their_width_on_a_phone(self):
        self._open_the_first_day(1500)
        wide = self._gutter_gaps()
        self.page.set_viewport_size({"width": 360, "height": 900})

        assert (len(wide), self._gutter_gaps()) == (2, wide)

    # today's two rules run across the gutter in ink (the 3rd a Sunday before a Monday,
    # the 1st's top rule the head's); on a weekend, today's paper stops at them
    @parameterized.expand(
        [
            *(
                (
                    name,
                    day,
                    lambda shot, before, left, right, top, bottom: _pixels(
                        shot, range(before, right), (top, bottom)
                    ),
                    lambda test: [{test._rgb("ink")}] * 2,
                )
                for name, day in (
                    ("ink_rules_across_on_a_weekday", 7),
                    ("ink_rules_across_before_a_week_start", 3),
                    ("ink_rules_across_on_the_first", 1),
                )
            ),
            # the gutter's middle pixel row keeps today's paper, the cell past it is
            # the weekend's grey
            (
                "paper_stops_at_them_on_a_weekend",
                2,
                lambda shot, before, left, right, top, bottom: (
                    _pixels(shot, range(left, right), [(top + bottom) // 2]),
                    _pixels(shot, range(right, right + 4), [(top + bottom) // 2]),
                ),
                lambda test: [({test._rgb("paper")}, {test._rgb("band")})] * 2,
            ),
        ]
    )
    def test_today_inks_its_rules_across_its_gutters_and_stops_its_paper_at_them(
        self, _, day, paint, expected
    ):
        gutters, shot = self._todays_gutters(day)

        assert [paint(shot, *gutter) for gutter in gutters] == expected(self)

    @time_machine.travel("1999-01-07")
    def _open_the_first_day(self, width: int):
        """January's day table at `width`, a plan of 1,00 a day and 2,50 spent on the
        1st, opened and its chevron turned."""
        DayPlanFactory(year=1999, month=1, price=100)
        ExpenseFactory(date=date(1999, 1, 1), price=250)
        self.open_at(reverse("bookkeeping:month_days", args=[1]), width)
        _press_the_first_day(self)
        self.page.evaluate(
            "() => new Promise(done =>"
            " Promise.all(document.querySelector('#row-1 .day-table__open')"
            "  .getAnimations().map(a => a.finished)).then(() => done()))"
        )

    def _todays_gutters(self, day: int):
        """Each of today's gutters, today the `day`th of January 1999 at 1500, as the
        left of the cell before it and its (left, right, top, bottom) pixels: as wide
        as the row below's, its top the pixel row of the rule above it; and the shot."""
        with time_machine.travel(date(1999, 1, day)):
            self.open_at(reverse("bookkeeping:month_days", args=[1]), 1500)
        gutters = self.page.evaluate(
            "(day) => { const [today, below] = [day, day + 1].map(d => [..."
            "  document.querySelectorAll('.day-table #row-' + d"
            "  + ' > .main__group-start')]);"
            " today[0].parentElement.scrollIntoView({block: 'center'});"
            " return today.map((c, i) => { const r = c.getBoundingClientRect();"
            " const b = below[i].getBoundingClientRect().left + below[i].clientLeft;"
            " return [Math.round(c.previousElementSibling.getBoundingClientRect().left),"
            "  Math.round(r.left), Math.round(b),"
            "  Math.round(r.top) - (c.clientTop ? 0 : 1), Math.round(r.bottom) - 1]; });"
            " }",
            day,
        )
        return gutters, self._shot()

    def _shot(self) -> Image.Image:
        shot = Image.open(io.BytesIO(self.page.screenshot()))
        return shot.convert("RGB")

    def _gutter_gaps(self) -> list[int]:
        """The px between the 5th's block starts and the cells before them."""
        return self.page.evaluate(
            "() => {"
            + GUTTER_GAP
            + " return [...document.querySelectorAll('#row-5 > .main__group-start')]"
            "  .map(c => Math.round(gutter(c))); }"
        )

    def _rgb(self, token: str) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", self.skin(token)))


# each sort header's arrow, its ::before's computed style
ARROWS = (
    "[...document.querySelectorAll('.month-table th > .sort-th')]"
    "  .map(button => getComputedStyle(button, '::before'))"
)
# Bootstrap Icons' chevron-up and chevron-down (Q190), as `content` computes them
UP, DOWN = f'"{chr(0xF286)}"', f'"{chr(0xF282)}"'
# the table opens by Viso; January's header is then unsorted
SORTED_HEADER = ".month-table th[aria-sort] > .sort-th"
JANUARY_HEADER = ".month-table thead tr:last-child > th:nth-child(2) > .sort-th"
SORT_CONTROL_PARTS = ".sort-control > *"


CONTROL_LABEL = ".sort-control__label"
CHOSEN_PICK = '.sort-control__pick[aria-pressed="true"]'
OTHER_PICK = '.sort-control__pick[aria-pressed="false"]'
CHOSEN_MONTH = '.sort-control__month:has(option:checked:not([value=""]))'


def _style(selector: str, prop: str) -> str:
    """A read of the first element matching `selector`: its computed `prop`, or null."""
    return (
        f"(e => e && getComputedStyle(e).{prop})(document.querySelector('{selector}'))"
    )


def _sorted_by_march(test):
    """A row's act: Detailed opened sorted by March, a month and no total."""
    test.open_at(f"{reverse('bookkeeping:detailed')}?order=3", 1280)


def _arrow(selector: str, prop: str) -> str:
    """A read of a sort header's arrow: its ::before's computed `prop`, or null."""
    return (
        f"(e => e && getComputedStyle(e, '::before').{prop})"
        f"(document.querySelector('{selector}'))"
    )


def _tab_to(selector: str):
    """A row's act: the keyboard's Tab lands on `selector`."""

    def act(test):
        # a part that is no Tab stop is never reached, and the read says so
        reachable = test.page.evaluate(
            "(selector) => { const own = document.querySelector(selector);"
            " return !!own && own.tabIndex >= 0; }",
            selector,
        )
        if reachable:
            test.page.evaluate(FOCUS_THE_STOP_BEFORE, selector)
            test.page.keyboard.press("Tab")

    return act


@pytest.mark.webtest
class BookkeepingMonthDetailedAndSummary(TestCase, Browser):
    def _open_detailed(self, width: int = 1280):
        """Detailed at `width`, an income added."""
        IncomeFactory()
        self.open_at(reverse("bookkeeping:detailed"), width)

    def test_a_month_table_stripes_its_even_rows_and_its_pinned_cell_opaquely(self):
        IncomeFactory(income_type=IncomeTypeFactory(title="Kitos"))
        self._open_detailed()

        shades = self.page.evaluate(
            "() => {"
            "return [...document.querySelectorAll('.month-table tbody tr')].map(tr =>"
            " [0, 1].map(i => { const s = getComputedStyle(tr.children[i]);"
            " return [s.backgroundColor, s.backgroundImage]; }));"
            " }"
        )

        # the pinned name cell lays the stripe over paper, so nothing scrolls into
        # view under it
        paper, stripe = self.skin("paper"), self.skin("stripe")
        assert shades == [
            [[paper, "none"], [CLEAR, "none"]],
            [[paper, f"linear-gradient({stripe}, {stripe})"], [stripe, "none"]],
        ]

    # the skin alone sets the name column left (its cells carry no class); of the 14
    # headers the name's arrow points up, every figure's down
    @parameterized.expand(
        [
            (
                "name_column_left",
                "[...document.querySelectorAll("
                "  '.month-table :is(thead tr:last-child, tbody tr, tfoot tr)')]"
                "  .map(tr => getComputedStyle(tr.children[0]).textAlign)",
                ["left"] * 3,
            ),
            (
                "arrow_face",
                ARROWS + ".map(s => s.fontFamily)",
                ["bootstrap-icons"] * 14,
            ),
            ("arrow_glyph", ARROWS + ".map(s => s.content)", [UP] + [DOWN] * 13),
        ]
    )
    def test_each_part_of_a_month_tables_head_wears_its_look(self, _, read, expected):
        self._open_detailed()

        assert self.page.evaluate(f"() => {{ return {read}; }}") == expected

    # the sorted header keeps an ink arrow and a heavier label, another's arrow shows
    # on hover or Tab; the control's chosen pick or month is heavier on an ink line
    @parameterized.expand(
        [
            (
                "sorted_label_heavier",
                _sorted_by_march,
                f"[document.querySelector('{SORTED_HEADER}'),"
                f" document.querySelector('{JANUARY_HEADER}')]"
                ".map(e => e && +getComputedStyle(e).fontWeight)"
                ".reduce((sorted, other) => sorted > other)",
                lambda test: True,
            ),
            (
                "sorted_arrow_shows",
                _as_loaded,
                _arrow(SORTED_HEADER, "visibility"),
                lambda test: "visible",
            ),
            (
                "sorted_arrow_ink",
                _as_loaded,
                _arrow(SORTED_HEADER, "color"),
                lambda test: test.skin("ink"),
            ),
            (
                "other_arrow_hidden",
                _as_loaded,
                _arrow(JANUARY_HEADER, "visibility"),
                lambda test: "hidden",
            ),
            (
                "hovered_arrow_shows",
                _hovering(JANUARY_HEADER),
                _arrow(JANUARY_HEADER, "visibility"),
                lambda test: "visible",
            ),
            (
                "hovered_arrow_faint",
                _hovering(JANUARY_HEADER),
                _arrow(JANUARY_HEADER, "color"),
                lambda test: test.skin("ink-faint"),
            ),
            (
                "tabbed_arrow_shows",
                _tab_to(JANUARY_HEADER),
                _arrow(JANUARY_HEADER, "visibility"),
                lambda test: "visible",
            ),
            (
                "tabbed_header_ringed",
                _tab_to(JANUARY_HEADER),
                f"(e => e && getComputedStyle(e).outlineStyle)"
                f"(document.querySelector('{JANUARY_HEADER}'))",
                lambda test: "solid",
            ),
            (
                "label_muted",
                _as_loaded,
                _style(CONTROL_LABEL, "color"),
                lambda test: test.skin("ink-muted"),
            ),
            (
                "pick_ink",
                _as_loaded,
                _style(OTHER_PICK, "color"),
                lambda test: test.skin("ink"),
            ),
            (
                "pick_display_face",
                _as_loaded,
                _style(OTHER_PICK, "fontFamily"),
                lambda test: test.skin("display", "fontFamily"),
            ),
            (
                "pick_pointer",
                _as_loaded,
                _style(OTHER_PICK, "cursor"),
                lambda test: "pointer",
            ),
            (
                "label_and_picks_on_one_baseline",
                _as_loaded,
                f"(parts => {{ const bottoms = parts.map(e => {{"
                f" const text = document.createRange(); text.selectNodeContents(e);"
                f" return text.getBoundingClientRect().bottom; }});"
                f" return Math.abs(bottoms[0] - bottoms[1]) <= 1; }})"
                f"([document.querySelector('{CONTROL_LABEL}'),"
                f" document.querySelector('{OTHER_PICK}')])",
                lambda test: True,
            ),
            (
                "chosen_heavier",
                _as_loaded,
                f"[{_style(CHOSEN_PICK, 'fontWeight')}, {_style(OTHER_PICK, 'fontWeight')}]"
                ".map(Number).reduce((chosen, other) => chosen > other)",
                lambda test: True,
            ),
            (
                "chosen_underline_ink",
                _as_loaded,
                f"[{_style(CHOSEN_PICK, 'borderBottomStyle')},"
                f" {_style(CHOSEN_PICK, 'borderBottomColor')}]",
                lambda test: ["solid", test.skin("ink")],
            ),
            (
                "other_underline_clear",
                _as_loaded,
                f"[{_style(OTHER_PICK, 'borderBottomStyle')},"
                f" {_style(OTHER_PICK, 'borderBottomColor')}]",
                lambda test: ["solid", "rgba(0, 0, 0, 0)"],
            ),
            (
                "starts_with_the_names",
                _as_loaded,
                "(([label, cell]) => Math.abs(label.getBoundingClientRect().left"
                " - cell.getBoundingClientRect().left"
                " - parseFloat(getComputedStyle(cell).paddingLeft)) <= 2)"
                f"([document.querySelector('{CONTROL_LABEL}'),"
                " document.querySelector('.month-table tbody td')])",
                lambda test: True,
            ),
            # March is not this month on the travelled date, so it is in the list
            (
                "chosen_month_heavier",
                _sorted_by_march,
                f"[{_style(CHOSEN_MONTH, 'fontWeight')}, {_style(OTHER_PICK, 'fontWeight')}]"
                ".map(Number).reduce((chosen, other) => chosen > other)",
                lambda test: True,
            ),
            (
                "chosen_month_underline_ink",
                _sorted_by_march,
                f"[{_style(CHOSEN_MONTH, 'borderBottomStyle')},"
                f" {_style(CHOSEN_MONTH, 'borderBottomColor')}]",
                lambda test: ["solid", test.skin("ink")],
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_each_part_of_a_sort_wears_its_look(self, _, act, read, expected):
        self._open_detailed()
        act(self)

        assert self.page.evaluate(f"() => {{ return {read}; }}") == expected(self)

    # A14: the widest sorted month labels, at their weight with their arrow, stay in
    # their column at each desktop width the month table's fixed columns squeeze
    @parameterized.expand(
        [(width, order) for width in (768, 1280, 1700) for order in ("11", "12")]
    )
    def test_a_sorted_month_label_fits_its_column(self, width, order):
        IncomeFactory()
        self.open_at(f"{reverse('bookkeeping:detailed')}?order={order}", width)

        fits = self.page.evaluate(
            "(selector) => { const label = document.querySelector(selector);"
            " if (!label) return null;"
            " const [own, cell] = [label, label.parentElement]"
            "  .map(e => e.getBoundingClientRect());"
            " return [own.left >= cell.left, own.right <= cell.right]; }",
            SORTED_HEADER,
        )

        assert fits == [True, True]

    # A8: on a phone the control sits above the box that scrolls, each of its parts
    # whole inside the tab; it wraps, the month list first to go down
    def test_the_sort_control_fits_above_its_scroll_box_on_a_phone(self):
        self._open_detailed(360)

        fit = self.page.evaluate(
            "(parts) => { const control = document.querySelector('.sort-control');"
            " if (!control) return null;"
            " const box = document.querySelector('.month-table').getBoundingClientRect();"
            " const tab = document.querySelector('#tab_content').getBoundingClientRect();"
            " const rects = [...document.querySelectorAll(parts)]"
            "  .map(e => e.getBoundingClientRect());"
            " const label = rects[0];"
            " return [control.getBoundingClientRect().bottom <= box.top,"
            "  rects.map(p => [p.left >= tab.left, p.right <= tab.right]),"
            "  rects.slice(1).map(p => p.top >= label.bottom)]; }",
            SORT_CONTROL_PARTS,
        )

        # each part inside the tab; the picks on the label's line, the month list below
        assert fit == [
            True,
            [[True, True]] * 5,
            [False, False, False, True],
        ]

    # a header's button takes its cell's text as it is, with no padding of its own
    @parameterized.expand(
        [(prop,) for prop in ("fontSize", "letterSpacing", "textTransform", "color")]
        + [("no_padding_of_its_own",)]
    )
    def test_a_sort_header_s_button_wears_its_cell_s_text(self, prop):
        self._open_detailed()

        read = self.page.evaluate(
            "(prop) => { const button = document.querySelector("
            "'.month-table thead tr:last-child > th:first-child > .sort-th');"
            " const cell = button.parentElement;"
            " if (prop === 'no_padding_of_its_own')"
            "  return getComputedStyle(button).padding === '0px';"
            " return getComputedStyle(button)[prop] === getComputedStyle(cell)[prop]; }",
            prop,
        )

        assert read is True

    # Q376: an arrow hidden keeps its room, so a hover moves no header's label
    def test_a_hovered_header_keeps_its_width(self):
        self._open_detailed()
        widths = (
            "() => [...document.querySelectorAll('.month-table .sort-th')]"
            ".map(button => button.getBoundingClientRect().width)"
        )
        unhovered = self.page.evaluate(widths)

        self.force_hover(JANUARY_HEADER)

        assert self.page.evaluate(widths) == unhovered

    # A11: a pick, a header or the month list swaps the control with its table on
    # Išlaidos, where each type's Panel is its own target
    @parameterized.expand(
        [
            (
                "pick",
                lambda test: test.page.locator(
                    "#detailed-maistas-table-pick-title"
                ).click(),
                ["Beta", "Zeta"],
                "Pavadinimas",
                "",
            ),
            (
                "header",
                lambda test: test.page.locator(
                    ".month-table thead tr:last-child > th:nth-child(4) > .sort-th"
                ).click(),
                ["Beta", "Zeta"],
                "",
                "3",
            ),
            (
                "month_list",
                lambda test: test.page.select_option(
                    "#detailed-maistas-table-months", "3"
                ),
                ["Beta", "Zeta"],
                "",
                "3",
            ),
        ]
    )
    # March is never this month, so the list holds it and no pick takes it
    @time_machine.travel("1999-06-15")
    def test_a_sort_on_an_expense_panel_swaps_its_control_with_its_table(
        self, _, act, rows, pressed, listed
    ):
        food = ExpenseTypeFactory(title="Maistas")
        # Zeta's total is the larger, so the table opens Zeta first
        for name, month, price in (("Zeta", 1, 9), ("Beta", 3, 5)):
            ExpenseFactory(
                date=date(1999, month, 1),
                price=price,
                expense_type=food,
                expense_name=ExpenseNameFactory(title=name, parent=food),
            )
        self.open_at(reverse("bookkeeping:detailed_expenses"), 1500)

        act(self)
        self.wait_until_idle()

        assert self.page.evaluate(
            "() => [document.querySelectorAll('#detailed-maistas-table').length,"
            " [...document.querySelectorAll('#detailed-maistas-table tbody tr')]"
            "  .map(tr => tr.children[0].textContent),"
            " [...document.querySelectorAll('[aria-pressed=\"true\"]')]"
            "  .map(pick => pick.textContent).join(),"
            " document.querySelector('#detailed-maistas-table-months').value]"
        ) == [1, rows, pressed, listed]

    # Q375: htmx gives focus back by id, so a keyboard sort stays on its control
    @parameterized.expand(
        [
            (
                "pick",
                "#detailed-income-table-pick-title",
                lambda test: test.page.keyboard.press("Enter"),
            ),
            (
                "month_list",
                "#detailed-income-table-months",
                lambda test: test.page.select_option(
                    "#detailed-income-table-months", "3"
                ),
            ),
            (
                "header",
                "#detailed-income-table-sort-3",
                lambda test: test.page.keyboard.press("Enter"),
            ),
        ]
    )
    # March is never this month, so the list holds it
    @time_machine.travel("1999-06-15")
    def test_a_keyboard_sort_keeps_the_focus_on_its_control(self, _, part, press):
        self._open_detailed()
        _tab_to(part)(self)
        press(self)
        self.wait_until_idle()

        # the sticky head's placeholder copy keeps no id, so the focus has one home
        assert self.page.evaluate(
            "(part) => [document.activeElement.id,"
            " document.querySelectorAll(part).length]",
            part,
        ) == [part[1:], 1]

    def test_a_sortable_header_s_arrow_is_the_day_chevron_s_size(self):
        IncomeFactory()
        self.open_at(reverse("bookkeeping:month_days", args=[1]), 1280)
        chevron = self.page.evaluate(
            "() => {"
            "return getComputedStyle(document.querySelector('.day-table__open'))"
            "  .fontSize;"
            " }"
        )
        self.open_at(reverse("bookkeeping:detailed"), 1280)

        arrows = self.page.evaluate(
            f"() => {{ return {ARROWS}.map(s => s.fontSize); }}"
        )

        # an icon glyph is one size wherever it is drawn (sass.md *Type*, Q250)
        assert arrows == [chevron] * 14

    @parameterized.expand([(360, True), (1500, False)])
    def test_month_table_fades_its_edge_only_while_it_scrolls(self, width, fade):
        self._open_detailed(width)

        faded = self.page.evaluate(
            "() => {"
            "return getComputedStyle(document.querySelector('.month-table'))"
            "  .maskImage !== 'none';"
            " }"
        )
        assert faded is fade

    def test_the_summary_expense_column_is_half_the_title_width(self):
        ExpenseFactory()
        self.open_at(reverse("bookkeeping:summary_expenses"), 1500)
        self.page.evaluate(
            "() => {document.querySelector('#id_types option').selected = true; }"
        )
        self.page.locator("[name='search']").first.click()
        self.wait_until_idle()

        widths = self.page.evaluate(
            "() => {"
            "const table = document.querySelector('table.main');"
            "const title = getComputedStyle(table).getPropertyValue("
            "  '--title-col-width');"
            "const probe = document.body.appendChild(document.createElement('div'));"
            "probe.style.width = `calc(${title} / 2)`;"
            "return [table.querySelector('thead th').getBoundingClientRect().width,"
            " probe.getBoundingClientRect().width];"
            " }"
        )

        column, half_title = widths
        assert column == pytest.approx(half_title, abs=2)

    def test_a_swap_beside_a_table_with_no_pin_library_throws_nothing(self):
        # the summary draws a .sticky-table and loads no sticky-table-headers.js
        self.open(reverse("bookkeeping:summary_savings_and_incomes"))
        self.page.evaluate(
            "() => {"
            + CATCH_ERRORS
            + f" htmx.ajax('GET', '{reverse('incomes:new')}', '#mainModal'); }}"
        )
        self.wait_until_idle()

        swap = self.page.evaluate(
            "() => {"
            "return {tables: document.querySelectorAll('.sticky-table').length,"
            " form: !!document.querySelector('#mainModal .modal-form'), errors};"
            " }"
        )
        assert swap == {"tables": 1, "form": True, "errors": []}
