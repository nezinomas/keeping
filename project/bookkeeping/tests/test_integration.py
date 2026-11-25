import json
import re
from datetime import date

import pytest
import time_machine
from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from parameterized import parameterized
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

from ...accounts.models import AccountBalance
from ...accounts.tests.factories import AccountFactory
from ...core.tests.test_integration_browser import (
    FIND_TIP,
    GAIN,
    HARM,
    INK,
    INK_FAINT,
    INK_MUTED,
    NO_ANCHORING,
    TIP_BOX,
    Browser,
)
from ...debts.tests.factories import LendFactory
from ...expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ...incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ...journals.tests.factories import JournalFactory
from ...pensions.tests.factories import PensionFactory, PensionTypeFactory
from ...plans.tests.factories import DayPlanFactory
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
MONTH_CHART_ROOTS = "#chart-targets-container .highcharts-root"
# the dev DB's longest fund name
LONGEST_FUND = "VALL - Vanguard FTSE GLB AL-CAP ETF"
# the dev DB's expense types, Laisvalaikis the longest
DEV_DB_EXPENSE_TYPES = (
    "Apranga Buitinės Būstas Darbas Gėrimai Kelionės Kita Laisvalaikis Maistas"
    " Mokesčiai Paskolos Sveikata Transportas Vaikas"
).split()
YEAR_STRIP = ".overview-grid__column:first-child .panel:first-child"
EXPENSE_PARTS = "#chart-expenses-container .highcharts-data-label text"
HAIR, HAIR_SOFT = "rgb(207, 214, 218)", "rgb(225, 230, 232)"
DATA_RGB, TINT = "rgb(22, 105, 155)", "rgba(22, 105, 155, 0.22)"  # --skin-data
YEAR_0, HARM_SOFT = "rgb(110, 151, 178)", "rgb(196, 127, 134)"
# a current month's mark at the theme's inactive opacity, 0.35
TINT_FADED = "color(srgb 0.0862745 0.411765 0.607843 / 0.0768628)"
DATA_FADED = "color(srgb 0.0862745 0.411765 0.607843 / 0.35)"
HARM_FADED = "color(srgb 0.490196 0.152941 0.2 / 0.35)"
CLEAR = "rgba(0, 0, 0, 0)"
STRIPE = "rgba(22, 34, 43, 0.035)"
BAND = "rgb(249, 249, 249)"
PAPER = "rgb(255, 255, 255)"
BODY_FACE = (
    '"Segoe UI Variable Text", "Segoe UI", -apple-system, "Helvetica Neue", Arial,'
    " sans-serif"
)
NO_INCOMES_TIP = "th > .tip[data-tip^='Nebūtinos išlaidos']"
WASH = "rgba(232, 194, 26, 0.3)"
BALANCE_CHART = {
    "columns": [[TINT, YEAR_0], [HARM_SOFT, HARM]] + [[TINT, YEAR_0]] * 10,
    "figures": [["0,3k", INK_MUTED], ["-1,5k", INK_MUTED]],
    "zero": [[INK]],
    "zero_at": [0],
    "series": 1,
    "legend": 0,
}
# per row, each cell with a left rule, by position from 1, and its colour; no width:
# a scaled display snaps 1px to a device pixel
LEFT_RULES = (
    "const leftRules = rows => [...rows].map(tr =>"
    " [...tr.children].flatMap((c, i) => {"
    " const s = getComputedStyle(c);"
    " return s.borderLeftStyle === 'solid' ? [[i + 1, s.borderLeftColor]] : [];"
    " }));"
)
# the page's uncaught errors, gathered into window.errors from here on
CATCH_ERRORS = (
    " window.errors = []; addEventListener('error', e => errors.push(e.message));"
)
DEBTS_SWITCH = "#table-balance .switch"
# the switch at arguments[0]: its colours and face, its button's box against its
# track and label, the track's pill and its knob's box inside it, to 0.1px
SWITCH_LOOK = """
    const own = document.querySelector(arguments[0]);
    const track = own.querySelector('.switch__track');
    const knob = own.querySelector('.switch__knob');
    const label = own.querySelector('.switch__label');
    const [b, t, k, l] = [own, track, knob, label]
        .map(e => e.getBoundingClientRect());
    const [s, ts, ks, ls] = [own, track, knob, label].map(e => getComputedStyle(e));
    const px = v => Math.round(v * 10) / 10;
    return {
        colours: [ts.backgroundColor, ks.backgroundColor, ls.color,
            s.backgroundColor],
        face: [ls.fontFamily.split(',')[0], ls.fontSize, ls.fontWeight],
        border: s.borderTopStyle,
        track: [px(t.width), px(t.height), ts.borderRadius],
        knob: [ks.borderRadius, px(k.left - t.left), px(k.top - t.top),
            px(k.width), px(k.height)],
        gap: px(l.left - t.right),
        hugs: Math.abs(b.left - t.left) < 0.5 && Math.abs(b.right - l.right) < 0.5
            && Math.abs(b.height - Math.max(t.height, l.height)) < 0.5,
        middle: Math.abs(t.top + t.bottom - l.top - l.bottom) < 1,
    };
"""
# focus the page's tab stop just before the one at arguments[0]
FOCUS_THE_STOP_BEFORE = (
    "const stops = [...document.querySelectorAll("
    "  'a[href], button, input, select, textarea, [tabindex]')]"
    "  .filter(e => e.tabIndex >= 0 && e.checkVisibility());"
    " stops[stops.indexOf(document.querySelector(arguments[0])) - 1].focus();"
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


def test_index_chart_scripts_hold_no_colour_literal():
    # a chart reads the skin's tokens: a literal or a legacy token is the bug; the one
    # named colour allowed is an alpha step's `color-mix(..., N%, transparent)` (Q78)
    scripts = ("chart_index_months.js", "chart_index_expenses.js", "chart_paper.js")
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


def drawn_charts(browser, roots):
    return browser.execute_script(
        f"return document.querySelectorAll('{roots}').length;"
    )


def force_hover(browser, selector: str):
    """DevTools holds `:hover` on the element, as a pointer resting on it."""
    cdp = browser.execute_cdp_cmd
    root = cdp("DOM.getDocument", {})["root"]["nodeId"]
    node = cdp("DOM.querySelector", {"nodeId": root, "selector": selector})
    cdp("CSS.enable", {})
    cdp(
        "CSS.forcePseudoState",
        {"nodeId": node["nodeId"], "forcedPseudoClasses": ["hover"]},
    )


def reload_charts(test, roots):
    """Roots marked on load, then each read after one reload."""
    drawn_on_load = test.browser.execute_script(
        f"const drawn = document.querySelectorAll('{roots}');"
        " drawn.forEach(root => root.dataset.drawnOnLoad = '');"
        " window.draws = 0;"
        + CATCH_ERRORS
        # one counter, however many reloads a test reads
        + " window.countsDraws ||="
        " !!Highcharts.addEvent(Highcharts.Chart, 'load', () => window.draws++);"
        " htmx.trigger(document.body, 'reload');"
        " return drawn.length;"
    )
    test.wait_until_idle()

    return {"drawn_on_load": drawn_on_load} | test.browser.execute_script(
        f"return {{roots: [...document.querySelectorAll('{roots}')]"
        ".map(root => 'drawnOnLoad' in root.dataset ? 'stale' : 'redrawn'),"
        " draws: window.draws, errors: window.errors};"
    )


# each mark under `q` read as the computed `keys` of its style
LOOK = (
    "const look = (q, ...keys) => [...document.querySelectorAll(q)]"
    "  .map(mark => keys.map(key => getComputedStyle(mark)[key]));"
)


def tooltip_at(x: int) -> str:
    """A `read_chart` script's start: the tooltip opened on month `x`, its lines `tip`."""
    return (
        f"const at = c.series.map(s => s.points[{x}]);"
        " c.tooltip.refresh(c.options.tooltip.shared ? at : at[0]);"
        " const tip = c.tooltip.label.text.element.innerText.split('\\n')"
        "  .filter(Boolean);"
    )


def page_overflow(browser):
    """How far the page runs past the window's width."""
    return browser.execute_script(
        "const page = document.documentElement;"
        " return page.scrollWidth - page.clientWidth;"
    )


# a header tip's bubble against its cell, its scroll box, the window and the page;
# whole within 2px, since the points are whole pixels and its edges are not
TIP_BUBBLE = (
    TIP_BOX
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
        page_overflow: page.scrollWidth - page.clientWidth,
    };
"""
)
# where the bubble lies against its trigger: under it or beside it, 8px away, its
# middle on the trigger's
TIP_AGAINST_ITS_TRIGGER = (
    TIP_BOX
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
"""
)


# the open bubble's fade, which a minimized Chrome creates and never runs: the
# transition's property, length and the opacity it starts from and ends at
TIP_FADE = (
    FIND_TIP
    + """
    const [fade] = document.getAnimations().filter(a => a.effect.target === tip
        && a.effect.pseudoElement === '::before');
    return fade ? [fade.transitionProperty,
        getComputedStyle(tip, '::before').transitionDuration.split(', ')[0],
        ...fade.effect.getKeyframes().map(k => k.opacity)] : [];
"""
)


def _the_longest_names():
    # a funds table and the accounts table run wider than a phone's column; the
    # dev DB's longest fund and pension names
    IncomeFactory()
    SavingFactory(saving_type=SavingTypeFactory(title=LONGEST_FUND))
    PensionFactory(pension_type=PensionTypeFactory(title="Artea Ambicingas Index 16+"))


def _a_debt_wider_than_a_phone():
    # its figures run wider than a phone's column
    LendFactory(price=2_000_000_000)


def _a_fund_and_a_pension():
    SavingFactory()
    PensionFactory()


@pytest.mark.webtest
class BookkeepingIndex(TestCase, Browser):
    def test_a_pressed_nav_act_closes_its_menu(self):
        url = reverse("incomes:new")
        act = self.browser.find_element(
            By.CSS_SELECTOR, f"#main-nav button[hx-get='{url}']"
        )
        menu = act.find_element(By.XPATH, "./ancestor::div[@class='dropdown']")
        menu.find_element(By.CSS_SELECTOR, ".dropdown__btn").click()
        WebDriverWait(self.browser, timeout=2).until(lambda _: act.is_displayed())
        act.click()
        self.wait_until_idle()

        assert self.browser.find_elements(By.CSS_SELECTOR, "#mainModal .modal-form")
        assert not self.browser.execute_script(
            "return arguments[0].matches(':focus-within')", menu
        )

    def test_charts_draw_flat_named_one_hue_bars_and_two_marked_lines_on_their_averages(
        self,
    ):
        IncomeFactory(price=120000)
        for title, price in (
            ("Transportas remontas", 60000),
            ("Transportas kuras", 180000),
        ):
            ExpenseFactory(expense_type=ExpenseTypeFactory(title=title), price=price)
        self.open_at(INDEX_TABS["charts"].url, 1500)

        drawn = self.browser.execute_script(
            "const all = q => [...document.querySelectorAll(q)];"
            f" {LOOK}"
            " const lines = '#chart-incomes-expenses-container ';"
            " return {bars: look('#chart-expenses-container .highcharts-point',"
            "  'fill', 'stroke', 'strokeWidth'),"
            " types: all('#chart-expenses-container .highcharts-xaxis-labels text')"
            "  .map(label => label.textContent),"
            " lines: look(lines + '.highcharts-series .highcharts-graph',"
            "  'stroke', 'fill'),"
            " rules: look(lines + '.highcharts-plot-line', 'stroke', 'strokeDasharray'),"
            " rule_labels: all(lines + '.chart-rule-label').map(l => l.textContent),"
            " legend: all(lines + '.highcharts-legend-item text')"
            "  .map(item => item.textContent)};"
        )
        markers = self.read_chart(
            "chart-incomes-expenses-container",
            "return c.series.map(s => s.symbol);",
        )
        drawn["horizontal"] = self.read_chart(
            "chart-expenses-container", "return c.inverted;"
        )

        assert (drawn, markers) == (
            {
                "bars": [[TINT, YEAR_0, "1px"]] * 3,
                # whole and flat, biggest first; the factory's own type spent nothing
                "types": ["Transportas kuras", "Transportas remontas", "Expense Type"],
                "lines": [[DATA_RGB, "none"], [HARM, "none"]],
                "rules": [[DATA_RGB, "1px, 3px"], [HARM, "1px, 3px"]],
                # the twelve months of a past year: 1.200€ and 2.400€ over twelve
                "rule_labels": ["Vidurkis: 100€", "Vidurkis: 200€"],
                "legend": ["Pajamos", "Išlaidos"],
                "horizontal": True,
            },
            ["circle", "diamond"],
        )

    def test_a_line_whose_average_is_nought_draws_no_rule(self):
        # a year with no expenses: its line lies at nought, read against no rule (Q122)
        IncomeFactory(price=120000)
        self.open_at(INDEX_TABS["charts"].url, 1500)

        drawn = self.browser.execute_script(
            f"{LOOK}"
            " const lines = '#chart-incomes-expenses-container ';"
            " return {rules: look(lines + '.highcharts-plot-line', 'stroke'),"
            " rule_labels: [...document.querySelectorAll(lines + '.chart-rule-label')]"
            "  .map(l => l.textContent)};"
        )

        assert drawn == {"rules": [[DATA_RGB]], "rule_labels": ["Vidurkis: 100€"]}

    # one column a month, a month at nought in the tint; a figure is muted, off a
    # month at nought, and below 768px left to the tooltip
    @parameterized.expand(
        [(1500, BALANCE_CHART), (767, BALANCE_CHART | {"figures": []})]
    )
    def test_the_balance_chart_draws_each_month_s_balance_against_a_zero_rule(
        self, width, expected
    ):
        IncomeFactory(price=50000)
        ExpenseFactory(price=20000)
        ExpenseFactory(date=date(1999, 2, 1), price=150000)
        self.open_at(INDEX_TABS["charts"].url, width)
        drawn = self.browser.execute_script(
            f"{LOOK}"
            " const box = '#chart-balance-container ';"
            " return {columns: look(box + '.highcharts-point', 'fill', 'stroke'),"
            " figures: [...document.querySelectorAll("
            "  box + '.highcharts-data-label text')]"
            "  .map(f => [f.textContent, getComputedStyle(f).fill]),"
            " zero: look(box + '.highcharts-plot-line', 'stroke'),"
            " series: document.querySelectorAll("
            "  box + '.highcharts-series:not(.highcharts-markers)').length,"
            " legend: document.querySelectorAll(box + '.highcharts-legend-item')"
            "  .length};"
        )
        drawn["zero_at"] = self.read_chart(
            "chart-balance-container",
            "return c.yAxis[0].plotLinesAndBands.map(rule => rule.options.value);",
        )

        assert drawn == expected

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

    def test_a_year_with_no_expenses_draws_one_bar_and_no_figure(self):
        self.open_at(INDEX_TABS["charts"].url, 1500)

        drawn = self.browser.execute_script(
            "return getComputedStyle(document.querySelector("
            "  '#chart-expenses-container .highcharts-point')).fill;"
        )

        assert (drawn, self._texts(EXPENSE_PARTS)) == (TINT, [])

    @parameterized.expand([(1500,), (360,)])
    def test_each_expense_bar_ends_in_its_whole_sum_and_share_in_the_muted_figure(
        self, width
    ):
        for title, price in (("Big", 12345000), ("Small", 4115000)):
            ExpenseFactory(expense_type=ExpenseTypeFactory(title=title), price=price)
        self.open_at(INDEX_TABS["charts"].url, width)
        drawn = self.browser.execute_script(
            f"const look = getComputedStyle(document.querySelector('{EXPENSE_PARTS}'));"
            " const chart = document.querySelector('#chart-expenses-container svg')"
            "  .getBoundingClientRect();"
            f" return {{look: [look.fill, look.fontSize, look.fontWeight],"
            f" inside: [...document.querySelectorAll('{EXPENSE_PARTS}')]"
            "  .every(f => f.getBoundingClientRect().right <= chart.right)};"
        )

        # the factory's own type, spent nothing, gets the last bar and no figure
        assert (self._texts(EXPENSE_PARTS), drawn) == (
            ["123.450€ · 75,0%", "41.150€ · 25,0%"],
            {"look": [INK_MUTED, "12px", "400"], "inside": True},
        )

    def test_the_widest_expense_figure_ends_inside_its_chart_after_load_and_a_reload(
        self,
    ):
        # on a phone: the room is laid out on load; once a long type's name joins,
        # the bar leaves its figure no room of its own, and the reload redraws it
        ExpenseFactory(expense_type=ExpenseTypeFactory(title="Big"), price=10000000)
        self.open_at(INDEX_TABS["charts"].url, 360)
        on_load = self.widest_expense_figure_inside()
        ExpenseFactory(
            expense_type=ExpenseTypeFactory(title="Laisvalaikis ir pramogos"),
            price=9000000,
        )
        reload_charts(self, CHART_ROOTS)

        assert (on_load, self.widest_expense_figure_inside()) == (True, True)

    def test_the_money_axes_read_from_100_in_thousands_either_way(self):
        self._open_charts_with_two_types(1500)

        axes = [
            self._texts(f"#{chart} .highcharts-yaxis-labels text")
            for chart in (
                "chart-expenses-container",
                "chart-balance-container",
                "chart-incomes-expenses-container",
            )
        ]

        assert axes == [
            ["0", "0,1k", "0,2k", "0,3k", "0,4k"],
            ["-0,6k", "-0,4k", "-0,2k", "0"],
            ["0", "0,2k", "0,4k", "0,6k"],
        ]

    @time_machine.travel("1999-03-15")
    def test_the_current_month_draws_paler_and_the_months_after_it_gap(self):
        IncomeFactory(date=date(1999, 3, 1), price=50000)
        ExpenseFactory(date=date(1999, 12, 1), price=10000)
        self.open_at(INDEX_TABS["charts"].url, 1500)

        drawn = {
            chart: self.read_chart(
                chart,
                tooltip_at(2) + " return {y: c.series[0].points.map(p => p.y),"
                "  fills: c.series.map(s => [0, 2].map(x =>"
                "   getComputedStyle(s.points[x].graphic.element).fill)),"
                "  tip: tip[0]};",
            )
            for chart in ("chart-balance-container", "chart-incomes-expenses-container")
        }

        # December already holds an expense, so it draws
        assert drawn == {
            "chart-balance-container": {
                "y": [0, 0, 500, *[None] * 8, -100],
                "fills": [[TINT, TINT_FADED]],
                "tip": "Kovas (iki šiol)",
            },
            "chart-incomes-expenses-container": {
                "y": [0, 0, 500, *[None] * 8, 0],
                "fills": [[DATA_RGB, DATA_FADED], [HARM, HARM_FADED]],
                "tip": "Kovas (iki šiol)",
            },
        }

    # a phone prints every other month; the widened edges' tick past December
    # prints empty
    @parameterized.expand(
        [
            (
                1500,
                ["Sausis", "Vasaris", "Kovas", "Balandis", "Gegužė", "Birželis"]
                + ["Liepa", "Rugpjūtis", "Rugsėjis", "Spalis", "Lapkritis", "Gruodis"],
            ),
            (360, ["Sausis", "Kovas", "Gegužė", "Liepa", "Rugsėjis", "Lapkritis", ""]),
        ]
    )
    def test_the_month_axis_names_each_month_and_no_tick_past_december(
        self, width, months
    ):
        self._open_charts_with_two_types(width)

        assert (
            self._texts("#chart-balance-container .highcharts-xaxis-labels text")
            == months
        )

    def test_each_chart_tooltip_prints_whole_euros(self):
        self._open_charts_with_two_types(1500)

        tips = {
            chart: self.read_chart(
                chart,
                tooltip_at(0)
                + " return [getComputedStyle(c.tooltip.label.text.element).color,"
                "  ...tip];",
            )
            for chart in (
                "chart-expenses-container",
                "chart-balance-container",
                "chart-incomes-expenses-container",
            )
        }

        # in ink; the lines chart's tooltip gives the month's balance too
        assert tips == {
            "chart-expenses-container": [INK, "Big", "300€ · 75,0%"],
            "chart-balance-container": [INK, "Sausis", "Balansas: -400€"],
            "chart-incomes-expenses-container": [
                INK,
                "Sausis",
                "Pajamos: 0€",
                "Išlaidos: 400€",
                "Balansas: -400€",
            ],
        }

    # no open debt: the third column is empty and keeps its track
    @parameterized.expand([(992, True), (991, False)])
    def test_the_overview_grid_spaces_its_panels_in_three_columns_from_992_or_one(
        self, width, beside
    ):
        self.open_at(INDEX_TABS["overview"].url, width)
        a, b, c = self._boxes(".overview-grid__column")
        year_strip, forecast = self._boxes(".overview-grid__column:first-child > *")
        under_the_accounts = self.browser.execute_script(
            "const grid = document.querySelector('.overview-grid');"
            " const accounts = grid.previousElementSibling;"
            " return grid.getBoundingClientRect().top"
            "  - accounts.getBoundingClientRect().bottom"
            "  - parseFloat(getComputedStyle(grid.parentElement).rowGap);"
        )

        assert {
            "beside": a["top"] == b["top"] == c["top"]
            and a["right"] < b["left"]
            and b["right"] < c["left"],
            "stacked": a["bottom"] <= b["top"] and b["bottom"] <= c["top"],
            "middle_widest": b["width"] > a["width"]
            and round(a["width"]) == round(c["width"]),
            # each column as tall as its Panels, the empty one flat
            "empty_column_flat": c["bottom"] == c["top"],
            "panels_24px_apart": round(forecast["top"] - year_strip["bottom"]),
            # past the tab's own row gap
            "grid_32px_under_the_accounts": round(under_the_accounts),
        } == {
            "beside": beside,
            "stacked": not beside,
            "middle_widest": beside,
            "empty_column_flat": True,
            "panels_24px_apart": 24,
            "grid_32px_under_the_accounts": 32,
        }

    def test_a_signed_figure_is_gain_or_harm_text_and_a_zero_is_not(self):
        for title, have in (("Even", 10000), ("Gain", 15000), ("Loss", 5000)):
            account = AccountFactory(title=title)
            IncomeFactory(account=account, price=10000)
            AccountWorthFactory(account=account, price=have)

        self.open_at(INDEX_TABS["overview"].url, 1500)
        looks = self._looks(
            # Delta's zero is drawn "ok": a gain, unlike every other zero (Q26)
            delta_ok="#accounts tbody tr:nth-child(1) td:last-child",
            delta_gain="#accounts tbody tr:nth-child(2) td:last-child",
            delta_loss="#accounts tbody tr:nth-child(3) td:last-child",
            # Even + Gain + Loss: a zero, ink as every total row's unsigned figure
            delta_total="#accounts tfoot td:last-child",
            # the year strip's end, not highlighted: a figure, not a sign
            year_end=f"{YEAR_STRIP} td:nth-child(2)",
        )
        # a signed total keeps its colour on the skin's ink total row (Q35)
        account = AccountFactory(title="Gain 2")
        IncomeFactory(account=account, price=10000)
        AccountWorthFactory(account=account, price=12000)
        self.open_at(INDEX_TABS["overview"].url, 1500)
        looks |= self._looks(delta_total_gain="#accounts tfoot td:last-child")
        fund = SavingTypeFactory(title="Up")
        buy(fund, 100000)
        worth(fund, 150000)
        self.open_at(INDEX_TABS["funds"].url, 1500)
        looks |= self._looks(profit_total="#savings tfoot td:last-child")
        self.open_at(INDEX_TABS["balance"].url, 1500)
        looks |= self._looks(
            zero_month="#table-balance tbody tr:nth-child(2) td:nth-child(4)"
        )

        assert looks == {
            "delta_ok": [GAIN, True],
            "delta_gain": [GAIN, True],
            "delta_loss": [HARM, True],
            "delta_total": [INK, True],
            "delta_total_gain": [GAIN, True],
            "profit_total": [GAIN, True],
            "year_end": [INK, True],
            "zero_month": [INK_FAINT, True],
        }

    # the year's 1 000,00 flow against the accounts' balance, on each tab
    @parameterized.expand(
        [
            ("overview", "#accounts", 100000, [CLEAR, "none"]),
            ("balance", "#table-balance", 100000, [CLEAR, "none"]),
            ("overview", "#accounts", 99900, [WASH, '"! "']),
            ("balance", "#table-balance", 99900, [WASH, '"! "']),
        ]
    )
    def test_a_cash_flow_mismatch_wears_the_attention_wash_on_each_tab(
        self, tab, table, accounts_balance, mark
    ):
        IncomeFactory(price=100000)
        AccountBalance.objects.filter(year=1999).update(balance=accounts_balance)
        self.open_at(INDEX_TABS[tab].url, 1500)
        cell = f"{table} tfoot [data-check]"

        assert (
            self.browser.execute_script(
                "const cell = document.querySelector(arguments[0]);"
                " return [getComputedStyle(cell).backgroundColor,"
                " getComputedStyle(cell, '::before').content];",
                cell,
            )
            == mark
        )

    @parameterized.expand([(1500,), (360,)])
    def test_the_debts_switch_is_a_tab_stop_that_enter_space_and_a_click_press(
        self, width
    ):
        IncomeFactory()
        self.open_at(INDEX_TABS["balance"].url, width)
        self.browser.execute_script(FOCUS_THE_STOP_BEFORE, DEBTS_SWITCH)
        ActionChains(self.browser).send_keys(Keys.TAB).perform()
        tab_stop = self.browser.execute_script(
            "return document.activeElement.matches(arguments[0]);", DEBTS_SWITCH
        )
        reads = [self._debts_switch()]
        for press in (Keys.ENTER, Keys.SPACE, None):
            if press:
                ActionChains(self.browser).send_keys(press).perform()
            else:
                self.browser.find_element(By.CSS_SELECTOR, DEBTS_SWITCH).click()
            self.wait_two_frames()
            reads.append(self._debts_switch())
        # a Worth save's reload draws it afresh, off (Q173)
        self.browser.execute_script("htmx.trigger(document.body, 'reload');")
        self.wait_until_idle()
        self.wait_two_frames()
        reads.append(self._debts_switch())

        # visible cells span every column; Space scrolls nothing, and the switch
        # stays in the window, at the right end of Balansas' line (Q168, Q175)
        closed = {
            "checked": "false",
            "spans": [7],
            "in_view": True,
            "on_the_title_line": True,
            "scroll_y": 0,
            "page_scrolls": True,
        }
        opened = closed | {"checked": "true", "spans": [11]}
        assert (tab_stop, reads) == (True, [closed, opened, closed, opened, closed])

    def test_the_debts_switch_draws_an_ink_track_its_knob_and_its_label(self):
        self.open_at(INDEX_TABS["balance"].url, 1500)
        looks = []
        for _press in range(2):
            looks.append(self.browser.execute_script(SWITCH_LOOK, DEBTS_SWITCH))
            self.browser.find_element(By.CSS_SELECTOR, DEBTS_SWITCH).click()
            self.wait_two_frames()
        self.browser.execute_script(FOCUS_THE_STOP_BEFORE, DEBTS_SWITCH)
        ActionChains(self.browser).send_keys(Keys.TAB).perform()
        ring = self.browser.execute_script(
            "const s = getComputedStyle(document.querySelector(arguments[0]));"
            " return [s.outlineStyle, s.outlineColor, s.outlineOffset];",
            DEBTS_SWITCH,
        )

        # a hair track off, an ink one on, the knob paper: no hue (Q175); the knob
        # inset 0.1rem at the track's left, then its right
        off = {
            "colours": [HAIR, PAPER, INK, CLEAR],
            "face": ['"Bahnschrift SemiCondensed"', "13px", "400"],
            "border": "none",
            "track": [25.6, 14.4, "7.2px"],
            "knob": ["50%", 1.6, 1.6, 11.2, 11.2],
            "gap": 6.4,
            "hugs": True,
            "middle": True,
        }
        on = off | {
            "colours": [INK, PAPER, INK, CLEAR],
            "knob": ["50%", 12.8, 1.6, 11.2, 11.2],
        }
        assert (looks, ring) == ([off, on], ["solid", INK, "2px"])

    def test_insert_clears_each_worth_row(self):
        AccountFactory(title="Account 0")
        AccountFactory(title="Account 1")
        self.open(INDEX_TABS["overview"].url)

        self.press_the_pill("bookkeeping:accounts_worth_new")
        price_ids = ["id_form-0-price", "id_form-1-price"]
        for price_id in price_ids:
            self.browser.find_element(By.ID, price_id).send_keys("5")
        self.browser.find_element(By.ID, "_new").click()
        self.wait_until_idle()

        values = [
            self.browser.find_element(By.ID, price_id).get_attribute("value")
            for price_id in price_ids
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
        self.browser.execute_script(
            "window.tabSwaps = 0;"
            " htmx.on('htmx:after:swap', e => {"
            " if (e.detail.ctx.target.id === 'tab_content') tabSwaps++; });"
        )
        self.browser.find_element(By.ID, "id_form-0-price").send_keys("5")
        self.browser.find_element(By.ID, "_close").click()
        self.wait_until_idle()

        assert self.browser.execute_script(
            "return {tab_swaps: tabSwaps,"
            " modal_hidden: document.getElementById('mainModalContainer').hidden,"
            " form: !!document.querySelector('#mainModal .modal-form')};"
        ) == {"tab_swaps": 1, "modal_hidden": True, "form": False}

    @parameterized.expand([(tab.name,) for tab in INDEX_TABS])
    def test_every_index_tab_fits_a_phone(self, tab):
        _the_longest_names()
        self.open_at(INDEX_TABS[tab].url, 360)

        assert page_overflow(self.browser) == 0

    @parameterized.expand(
        [
            (
                "funds",
                _the_longest_names,
                INDEX_TABS["funds"].url,
                ".panel .table-responsive",
                [True, True],
            ),
            # the no-incomes and debts tables: the year strip and forecast fit
            (
                "overview",
                _a_debt_wider_than_a_phone,
                INDEX_TABS["overview"].url,
                ".overview-grid .table-responsive",
                [False, False, True, True],
            ),
        ]
    )
    def test_a_wide_table_scrolls_in_its_box_on_a_phone(
        self, _, build, url, boxes, scrolls
    ):
        build()
        self.open_at(url, 360)

        fit = self.browser.execute_script(
            "return {width: innerWidth, scrolls: [...document.querySelectorAll("
            "  arguments[0])].map(box => box.scrollWidth > box.clientWidth)};",
            boxes,
        ) | {"page_overflow": page_overflow(self.browser)}

        assert fit == {"width": 360, "page_overflow": 0, "scrolls": scrolls}

    def test_the_no_incomes_head_mutes_its_cut_and_its_hint_under_a_help_cursor(self):
        journal = JournalFactory()
        journal.unnecessary_expenses = json.dumps([ExpenseTypeFactory().pk])
        journal.save()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        looks = self.browser.execute_script(
            LOOK + " return [...look('th > .main__figure--muted', 'color'),"
            " ...look(arguments[0], 'color', 'cursor')];",
            NO_INCOMES_TIP,
        )

        # the cut and the "?" beside the label, both muted (Q166, Q177)
        assert looks == [[INK_MUTED], [INK_MUTED, "help"]]

    @parameterized.expand([(1500,), (360,)])
    def test_the_unnecessary_expenses_tip_opens_whole_under_its_header(self, width):
        # six types and Taupymas: a list taller than its table
        journal = JournalFactory()
        types = [ExpenseTypeFactory(title=f"Type {n}") for n in range(6)]
        journal.unnecessary_savings = True
        journal.unnecessary_expenses = json.dumps([t.pk for t in types])
        journal.save()
        self.open_at(INDEX_TABS["overview"].url, width)
        self.browser.execute_script(
            FIND_TIP + " tip.scrollIntoView({block: 'center'});", NO_INCOMES_TIP
        )
        hidden = self.browser.execute_script(TIP_BUBBLE, NO_INCOMES_TIP)
        self.browser.execute_script(FIND_TIP + " tip.focus();", NO_INCOMES_TIP)
        read = (
            [hidden["box_scrolls"], hidden["page_overflow"]],
            self._tip_opens(NO_INCOMES_TIP),
            self.browser.execute_script(TIP_BUBBLE, NO_INCOMES_TIP),
        )

        whole = {
            "lines": 8,
            "whole": True,
            "below_its_header": True,
            "gap_is_8px": True,
            "in_the_window": True,
            "leaves_its_box": True,
            "box_scrolls": False,
            "page_overflow": 0,
        }
        assert read == ([False, 0], True, whole)

    def test_a_tip_at_the_edge_of_a_scrolled_table_opens_whole_past_it_its_text_left(
        self,
    ):
        long = "Type 6, the long one of eight"
        for n in range(1, 9):
            ExpenseTypeFactory(title=long if n == 6 else f"Type {n}")
        tip = f".tip[data-tip='{long}']"
        self.open_at(INDEX_TABS["balance"].url, 360)
        scrolled = self.browser.execute_script(
            FIND_TIP + " tip.scrollIntoView({block: 'center', inline: 'end'});"
            " tip.focus({preventScroll: true});"
            " const box = tip.closest('.table-responsive');"
            " return [box.scrollLeft > 0,"
            "  box.scrollLeft + box.clientWidth < box.scrollWidth,"
            "  getComputedStyle(tip, '::before').textAlign];",
            tip,
        )
        read = self.browser.execute_script(TIP_BUBBLE, tip)

        # scrolled, and not to its end, where a box fades its edge: that mask would
        # cut the bubble where it leaves the box
        assert (scrolled, read) == (
            [True, True, "left"],
            {
                "lines": 1,
                "whole": True,
                "below_its_header": True,
                "gap_is_8px": True,
                "in_the_window": True,
                "leaves_its_box": True,
                "box_scrolls": True,
                "page_overflow": 0,
            },
        )

    def test_a_tip_with_no_room_under_its_header_opens_over_it_and_the_dock(self):
        journal = JournalFactory()
        journal.unnecessary_savings = True
        journal.save()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        find_header = (
            FIND_TIP + " const header = tip.closest('th').getBoundingClientRect();"
        )
        header_bottom = self.browser.execute_script(
            find_header + " return header.bottom;", NO_INCOMES_TIP
        )
        # the window ends 2px under the header, so the dock lies over it
        self.browser.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": 1500,
                "height": round(header_bottom) + 2,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )
        placed = self.browser.execute_script(
            find_header + " tip.focus({preventScroll: true});"
            " const own = tip.getBoundingClientRect();"
            " const middle = (own.left + own.right) / 2;"
            " const dock = document.querySelector('.quick-add').getBoundingClientRect();"
            " const at = y => document.elementsFromPoint(middle, y);"
            " return [innerHeight - header.bottom < 3,"
            "  at(dock.top + 3).some(e => e.matches('.quick-add')),"
            "  at(dock.top + 3)[0] === tip, at(header.top - 20)[0] === tip];",
            NO_INCOMES_TIP,
        )

        # no room under the header; 3px into the dock the bubble lies over it, and
        # 20px over the header it is drawn too
        assert placed == [True, True, True, True]

    def test_a_browser_without_anchoring_opens_a_tip_against_its_trigger(self):
        journal = JournalFactory()
        journal.unnecessary_savings = True
        journal.save()
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        queries = self.browser.execute_script(NO_ANCHORING)
        read = {}
        for name, tip in (("check", "#accounts td .tip"), ("list", NO_INCOMES_TIP)):
            self.browser.execute_script(
                FIND_TIP + " tip.scrollIntoView({block: 'center'});"
                " tip.focus({preventScroll: true});",
                tip,
            )
            read[name] = self.browser.execute_script(TIP_AGAINST_ITS_TRIGGER, tip)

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

    def test_tab_in_a_tip_cell_stops_on_its_trigger_and_opens_a_paper_tip(self):
        journal = JournalFactory()
        journal.unnecessary_savings = True
        journal.save()
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        # a header's icon (its button takes the focus), a body cell's name, a header's
        # "?" after its label and sum
        tips = {
            "refresh": ("#accounts th .tip", "#accounts th .tip button"),
            "check": ("#accounts td .tip", "#accounts td .tip"),
            "unnecessary": (NO_INCOMES_TIP, NO_INCOMES_TIP),
        }
        looks = {}
        for name, (tip, focused) in tips.items():
            # Tab from the cell's start: nothing before the trigger is a stop
            shut = self.browser.execute_script(
                FIND_TIP + " const cell = tip.closest('th, td');"
                " cell.tabIndex = -1; cell.focus();"
                " return getComputedStyle(tip, '::before').opacity;",
                tip,
            )
            ActionChains(self.browser).send_keys(Keys.TAB).perform()
            looks[name] = [
                self.browser.execute_script(
                    "return document.activeElement"
                    "  === document.querySelector(arguments[0]);",
                    focused,
                ),
                self._tip_opens(tip),
                *self.browser.execute_script(
                    FIND_TIP + " const b = getComputedStyle(tip, '::before');"
                    " return [b.backgroundColor, b.color, b.fontFamily, b.textShadow,"
                    "  b.boxShadow, getComputedStyle(tip, '::after').content,"
                    "  b.boxSizing, b.borderRadius, b.fontSize, b.lineHeight,"
                    "  b.textAlign];",
                    tip,
                ),
                [shut, self.browser.execute_script(TIP_FADE, tip)],
                self.browser.execute_script(TIP_AGAINST_ITS_TRIGGER, tip)["side"],
            ]

        # its tip open on the focus: ink on paper in the body face, unshadowed, no
        # arrow, small, left in a rounded box; shut unseen, it fades in on its side
        paper_tip = [True, True, INK, PAPER, BODY_FACE, "none", "none", "none"]
        paper_tip += ["border-box", "3px", "13px", "14.3px", "left"]
        paper_tip += [["0", ["opacity", "0.3s", "0", "1"]]]
        assert looks == {
            "refresh": [*paper_tip, "beside"],
            "check": [*paper_tip, "beside"],
            "unnecessary": [*paper_tip, "under"],
        }

    def test_space_on_the_refresh_icon_posts_once_and_gives_the_focus_back(self):
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        # each request htmx sends, and the tab's content marked: a reload drops it
        self.browser.execute_script(
            "const cell = document.querySelector('#accounts th .tip').closest('th');"
            " cell.tabIndex = -1; cell.focus();"
            " window.sent = [];"
            + CATCH_ERRORS
            + " document.addEventListener('htmx:before:request', e => {"
            "  const r = e.detail.ctx.request;"
            "  sent.push([r.method, new URL(r.action, location).pathname,"
            "   !!new Headers(r.headers).get('X-CSRFToken')]); });"
            " document.querySelector('#accounts').dataset.stale = '';"
        )
        ActionChains(self.browser).send_keys(Keys.TAB).send_keys(Keys.SPACE).perform()
        self.wait_until_idle()

        assert self.browser.execute_script(
            "return [sent, !!document.querySelector('#accounts[data-stale]'),"
            " document.activeElement.id, errors];"
        ) == [
            [
                ["POST", reverse("bookkeeping:regenerate_balances"), True],
                ["GET", INDEX_TABS["overview"].url, False],
            ],
            False,
            "refresh-accounts",
            [],
        ]

    def test_the_refresh_icon_inks_and_its_mouse_focused_tip_opens_only_on_hover(self):
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        # a mouse press leaves the focus on the icon after the reload; only a
        # keyboard's focus keeps its tip open off the hover
        icon = "const icon = document.getElementById('refresh-accounts');"
        looks = self.browser.execute_script(
            icon + " const s = getComputedStyle(icon);"
            " const tip = () => getComputedStyle(icon.closest('.tip'), '::before')"
            "  .display;"
            " icon.focus({focusVisible: false}); const mouse = tip(); icon.blur();"
            " icon.focus({focusVisible: true}); const keys = tip();"
            " return [s.color, s.borderTopStyle, s.backgroundColor, s.padding,"
            "  mouse, keys];"
        )
        # the minimized webtest Chrome fires no hover: DevTools forces one
        force_hover(self.browser, "#refresh-accounts")
        hovered_icon = self.browser.execute_script(
            icon + " return getComputedStyle(icon).color;"
        )
        force_hover(self.browser, ".tip:has(> #refresh-accounts)")
        # the tip's display transitions: read once it has settled
        hovered_tip = self.browser.execute_async_script(
            icon + " const done = arguments[0];"
            " icon.blur(); icon.focus({focusVisible: false});"
            " const tip = icon.closest('.tip');"
            " Promise.all(tip.getAnimations({subtree: true}).map(a => a.finished))"
            "  .then(() => done(getComputedStyle(tip, '::before').display));"
        )

        assert (looks, hovered_icon, hovered_tip) == (
            [INK_MUTED, "none", CLEAR, "0px", "none", "block"],
            INK,
            "block",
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
        funds, pensions = self.browser.execute_script(
            "return [...document.querySelectorAll('.panel table.main')].map(t => {"
            " const name = t.querySelector('tbody td');"
            " return [name.getBoundingClientRect().width,"
            " name.nextElementSibling.getBoundingClientRect().left]; });"
        )
        assert funds == pensions

    def test_the_longest_fund_name_keeps_one_line_at_1500(self):
        self._open_funds_with_a_long_and_a_short_name(1500)

        assert (
            self.browser.execute_script(
                "const range = document.createRange();"
                " range.selectNodeContents("
                "document.querySelector('#savings tbody td'));"
                " return range.getClientRects().length;"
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
                        [[i, HAIR] for i in (2, 3, 4, 5, 6)],
                        [[1, HAIR], [2, HAIR]],
                        [[i, HAIR] for i in (2, 4, 6, 10, 12)],
                        [[i, HAIR_SOFT] for i in (2, 4, 6, 10, 12)],
                        [[i, HAIR_SOFT] for i in (2, 4, 6, 10, 11)],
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
                        [[i, HAIR] for i in (2, 3, 4)],
                        [[i, HAIR] for i in (5, 7, 11)],
                        *[[[i, HAIR_SOFT] for i in (5, 7, 11)]] * 14,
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
                        [[3, HAIR], [4, HAIR], [5, HAIR], [6, HAIR]],
                        [[i, HAIR] for i in (5, 8, 11, 14)],
                        *[[[i, HAIR_SOFT] for i in (5, 8, 11)] + [[14, HAIR]]] * 2,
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
            self.browser.execute_script(
                LEFT_RULES + " return [...document.querySelectorAll(arguments[0])]"
                "  .map(t => leftRules(t.querySelectorAll('tr')));",
                tables,
            )
            == rules
        )

    def _tip_opens(self, selector: str) -> bool:
        # its box, not its opacity: a minimized Chrome draws no frame, so the fade
        # never runs
        return self.browser.execute_script(
            "return getComputedStyle("
            "  document.querySelector(arguments[0]), '::before').display === 'block';",
            selector,
        )

    def _looks(self, **cells):
        """Each cell's colour, and whether its background is its row's first cell's."""
        return self.browser.execute_script(
            "return Object.fromEntries(Object.entries(arguments[0]).map(([k, q]) => {"
            " const cell = document.querySelector(q);"
            " const own = getComputedStyle(cell);"
            " const row = getComputedStyle(cell.parentElement.firstElementChild);"
            " return [k, [own.color, own.backgroundColor === row.backgroundColor]];"
            " }));",
            cells,
        )

    def _open_charts_with_two_types(self, width: int):
        for title, price in (("Big", 30000), ("Small", 10000)):
            ExpenseFactory(expense_type=ExpenseTypeFactory(title=title), price=price)
        self.open_at(INDEX_TABS["charts"].url, width)

    def _boxes(self, selector: str) -> list[dict]:
        return self.browser.execute_script(
            "return [...document.querySelectorAll(arguments[0])].map(e => {"
            " const r = e.getBoundingClientRect();"
            " return {top: r.top, bottom: r.bottom, left: r.left, right: r.right,"
            "  width: r.width}; });",
            selector,
        )

    def widest_expense_figure_inside(self) -> bool:
        return self.browser.execute_script(
            "const box = document.querySelector('#chart-expenses-container svg')"
            "  .getBoundingClientRect();"
            f" const ends = [...document.querySelectorAll('{EXPENSE_PARTS}')]"
            "  .filter(f => f.textContent)"
            "  .map(f => f.getBoundingClientRect().right);"
            " return ends.length > 0 && Math.max(...ends) <= box.right;"
        )

    def _texts(self, selector: str) -> list[str]:
        return self.browser.execute_script(
            "return [...document.querySelectorAll(arguments[0])]"
            "  .map(e => e.textContent);",
            selector,
        )

    def _debts_switch(self) -> dict:
        """Its state, the debt columns it shows, whether it is in the window and at
        its title line's right end, and how far the page has scrolled and can."""
        return self.browser.execute_script(
            "const own = document.querySelector(arguments[0]);"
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
            " page_scrolls: page.scrollHeight > innerHeight};",
            DEBTS_SWITCH,
        )

    def press_the_pill(self, url_name):
        url = reverse(url_name)
        self.browser.find_element(
            By.CSS_SELECTOR, f".quick-add__pill[hx-get='{url}']"
        ).click()
        self.wait_until_idle()


@pytest.mark.webtest
class BookkeepingChartTabs(TestCase, Browser):
    # the index's and Month's chart tabs, each page opened on its first tab; a tab
    # opened by its URL is the reload test's row
    @parameterized.expand(
        [
            ("index", INDEX_TABS["overview"].url, "charts", CHART_ROOTS, 3),
            ("month", MONTH_TABS["days"].url, "plan", MONTH_CHART_ROOTS, 1),
        ]
    )
    def test_a_charts_tab_draws_its_charts_by_click(self, _, url, tab, roots, drawn):
        self.open(url)
        self.click_tab(tab)

        assert drawn_charts(self.browser, roots) == drawn

    # opened by its URL and reloaded twice: a chart drawn by a script inside the tab
    # would draw again on every swap; a tab with no chart must find none to redraw
    @parameterized.expand(
        [
            ("index_overview", INDEX_TABS["overview"].url, CHART_ROOTS, 0),
            ("index_charts", INDEX_TABS["charts"].url, CHART_ROOTS, 3),
            ("month_days", MONTH_TABS["days"].url, MONTH_CHART_ROOTS, 0),
            ("month_plan", MONTH_TABS["plan"].url, MONTH_CHART_ROOTS, 1),
        ]
    )
    def test_a_reload_redraws_each_chart_once_and_throws_nothing(
        self, _, url, roots, drawn
    ):
        self.open(url)

        reloads = [reload_charts(self, roots) for _ in range(2)]

        assert (
            reloads
            == [
                {
                    "drawn_on_load": drawn,
                    "roots": ["redrawn"] * drawn,
                    "draws": drawn,
                    "errors": [],
                }
            ]
            * 2
        )


@pytest.mark.webtest
class BookkeepingMonth(TestCase, Browser):
    # the dev DB's fourteen types; the day column read after the box scrolls its end
    @parameterized.expand([(1500, False), (360, True)])
    def test_the_day_table_fits_a_desktop_and_pins_its_day_on_a_phone(
        self, width, scrolls
    ):
        for title in DEV_DB_EXPENSE_TYPES:
            ExpenseTypeFactory(title=title)
        self.open_at(MONTH_TABS["days"].url, width)

        fit = self.browser.execute_script(
            "const box = document.querySelector('#tab_content > .table-responsive');"
            " const scrolls = box.scrollWidth > box.clientWidth;"
            " box.scrollLeft = box.scrollWidth;"
            " const day = document.querySelector('#row-1 > td:first-child');"
            " return {scrolls, scrolled: box.scrollLeft > 0,"
            "  pinned: Math.abs(day.getBoundingClientRect().left"
            "   - box.getBoundingClientRect().left) < 1};"
        ) | {"page_overflow": page_overflow(self.browser)}

        assert fit == {
            "scrolls": scrolls,
            "scrolled": scrolls,
            "pinned": True,
            "page_overflow": 0,
        }

    def test_a_day_opens_closes_and_opens_again_after_two_month_swaps(self):
        ExpenseFactory(date=date(1999, 1, 1))
        self.open(MONTH_TABS["days"].url)
        self.browser.execute_script(CATCH_ERRORS)
        for month in ("Vasaris", "Sausis"):
            self.browser.find_element(
                By.XPATH, f"//button[@class='filter-line__item'][.='{month}']"
            ).click()
            self.wait_until_idle()

        shown = []
        for _ in range(3):
            self.browser.find_element(By.CSS_SELECTOR, "#row-1 > td").click()
            self.wait_until_idle()
            self.wait_two_frames()
            shown.append(
                self.browser.execute_script(
                    "return document.querySelector('#row-1 + .day-table__opened')"
                    "  .checkVisibility();"
                )
            )

        assert (shown, self.browser.execute_script("return errors;")) == (
            [True, False, True],
            [],
        )

    def test_the_day_table_colours_only_an_over_plan_day_and_a_behind_plan_month(
        self,
    ):
        # a plan of 1,00 a day and 2,50 spent on Saturday the 2nd: its Diena over plan
        # on a weekend row; no figure reads 0,00
        DayPlanFactory(year=1999, month=1, price=100)
        ExpenseFactory(date=date(1999, 1, 2), price=250)
        self.open_at(reverse("bookkeeping:month_days", args=[1]), 1500)

        looks = self.browser.execute_script(
            "const rows = [...document.querySelectorAll('.day-table tbody tr[id]')];"
            " const day = tr => tr.id.slice(4);"
            " const figures = rows.flatMap(tr => [...tr.querySelectorAll("
            "  'td.main__figure')].filter(td => td.textContent.trim())"
            "  .map(td => [day(tr), td, getComputedStyle(td)]));"
            " return {"
            "  over: rows.flatMap(tr => [...tr.querySelectorAll('[data-plan=\"over\"]')]"
            "   .map(td => [day(tr), getComputedStyle(td).backgroundColor]))"
            "   .filter(([, colour]) => colour !== arguments[0]),"
            "  behind: figures.filter(([, , s]) => s.color !== arguments[1])"
            "   .map(([d, , s]) => [d, s.color, s.fontWeight]),"
            "  fills: [...new Set(rows.flatMap(tr => [...tr.children].slice(1)"
            "   .filter(td => td.dataset.plan !== 'over')"
            "   .map(td => (tr.dataset.day || '') + ' '"
            "    + getComputedStyle(td).backgroundColor)))].sort(),"
            " };",
            CLEAR,
            INK,
        )

        assert looks == {
            "over": [["2", WASH]],
            "behind": [["2", HARM, "600"]],
            "fills": [f" {CLEAR}", f"week-start {CLEAR}", f"weekend {BAND}"],
        }

    # January 1999: the 1st a Friday, opened; the 2nd a Saturday; the 4th a Monday;
    # today the 7th. The opened list is 64rem wide, or its box's width on a phone
    @parameterized.expand(
        [(1500, "41.6px", "1024px", False), (360, "0px", "297px", True)]
    )
    @time_machine.travel("1999-01-07")
    def test_each_part_of_the_day_table_and_its_opened_list_draws_its_look(
        self, width, list_inset, list_width, list_fills_box
    ):
        DayPlanFactory(year=1999, month=1, price=100)
        ExpenseFactory(date=date(1999, 1, 1), price=250)
        self.open_at(reverse("bookkeeping:month_days", args=[1]), width)
        self.browser.find_element(By.CSS_SELECTOR, "#row-1 > td").click()
        self.wait_until_idle()
        self.wait_two_frames()
        self.browser.execute_async_script(
            "const done = arguments[0];"
            " Promise.all(document.querySelector('#row-1 .day-table__open')"
            "  .getAnimations().map(a => a.finished)).then(() => done());"
        )

        looks = self.browser.execute_script(
            "const q = s => document.querySelector(s);"
            " const css = (s, ...keys) => { const c = getComputedStyle(q(s));"
            "  return keys.map(k => c[k]); };"
            " return {"
            "  box: css('#tab_content > .table-responsive', 'containerType'),"
            "  table: css('.day-table', 'borderCollapse'),"
            "  band: css('.day-table__band > th:nth-child(2)', 'textAlign',"
            "   'borderBottomStyle', 'borderBottomColor'),"
            "  band_blank: css('.day-table__band > th:first-child',"
            "   'borderBottomStyle'),"
            "  head: css('thead tr:last-child > th:nth-child(2)', 'whiteSpace'),"
            "  pinned_head: css('thead tr:last-child > th:first-child', 'position',"
            "   'zIndex'),"
            "  day: css('#row-4 > td:first-child', 'backgroundColor', 'whiteSpace',"
            "   'cursor', 'fontFamily'),"
            "  weekday: css('#row-4 .day-table__weekday', 'display', 'width',"
            "   'marginLeft', 'fontSize', 'color'),"
            "  weekend_weekday: css('#row-2 .day-table__weekday', 'color',"
            "   'fontWeight'),"
            "  chevron: css('#row-4 .day-table__open', 'display', 'marginLeft',"
            "   'fontSize', 'color', 'transitionDuration'),"
            "  opened_row: css('#row-1 > td:nth-child(2)', 'borderBottomColor',"
            "   'fontWeight'),"
            "  opened_chevron: css('#row-1 .day-table__open', 'transform', 'color'),"
            "  week_start: css('#row-4 > td:nth-child(2)', 'borderTopStyle',"
            "   'borderTopColor'),"
            "  today: css('#row-7 > td:nth-child(2)', 'borderTopColor',"
            "   'borderBottomColor', 'fontWeight', 'backgroundColor'),"
            "  total: css('#row-4 > .day-table__total', 'fontWeight'),"
            "  opened: css('.day-table__opened > td', 'padding',"
            "   'borderBottomStyle', 'borderBottomColor', 'backgroundColor'),"
            "  list: css('.day-table__list', 'position', 'left', 'boxSizing',"
            "   'width', 'paddingLeft', 'overflowX'),"
            "  list_fills_box: q('.day-table__list').offsetWidth"
            "   === q('#tab_content > .table-responsive').clientWidth,"
            "  list_head: css('.day-table__list thead th', 'left', 'whiteSpace'),"
            " };"
        )
        # a day row hovered with its pinned cell, an opened day keeping its paper (Q43);
        # one at a time, as DevTools forgets a held :hover when the next is set
        looks["hover"] = [
            self._hovered(row, cell)
            for row, cell in (
                ("#row-4", "td:first-child"),
                ("#row-4", "td:nth-child(2)"),
                (".day-table__opened", "td"),
            )
        ]

        assert looks == {
            "box": ["inline-size"],
            "table": ["separate"],
            "band": ["center", "solid", HAIR],
            "band_blank": ["none"],
            "head": ["nowrap"],
            "pinned_head": ["sticky", "1"],
            "day": [PAPER, "nowrap", "pointer", BODY_FACE],
            "weekday": ["inline-block", "18px", "6px", "12px", INK_MUTED],
            "weekend_weekday": [INK, "600"],
            "chevron": ["inline-block", "2px", "10px", INK_MUTED, "0.2s"],
            "opened_row": [CLEAR, "600"],
            "opened_chevron": ["matrix(0, 1, -1, 0, 0, 0)", INK],
            "week_start": ["solid", HAIR],
            "today": [INK, INK, "600", CLEAR],
            "total": ["600"],
            "opened": ["12px 0px 24px", "solid", HAIR, PAPER],
            "list": ["sticky", "0px", "border-box", list_width, list_inset, "auto"],
            "list_head": ["auto", "normal"],
            "list_fills_box": list_fills_box,
            "hover": [HAIR_SOFT, HAIR_SOFT, PAPER],
        }

    # separate borders do not merge: of two rules between rows, one draws, and an
    # ordinary row or a later Monday keeps its own; the 4th is a Monday, the 3rd a Sunday
    @parameterized.expand(
        [
            ("week_start", "1999-01-07", "#row-3", "#row-4", [False, True]),
            ("today", "1999-01-07", "#row-6", "#row-7", [False, True]),
            (
                "today_before_a_week_start",
                "1999-01-03",
                "#row-3",
                "#row-4",
                [True, False],
            ),
            ("ordinary", "1999-01-07", "#row-4", "#row-5", [True, False]),
            ("a_later_week_start", "1999-01-03", "#row-10", "#row-11", [False, True]),
            (
                "today_on_the_first",
                "1999-01-01",
                "thead tr:last-child",
                "#row-1",
                [True, False],
            ),
        ]
    )
    def test_where_two_day_table_rules_meet_one_draws(
        self, _, today, upper, lower, drawn
    ):
        with time_machine.travel(today):
            self.open_at(reverse("bookkeeping:month_days", args=[1]), 1500)

            rules = self.browser.execute_script(
                "const width = (s, side) => parseFloat(getComputedStyle("
                "  document.querySelector(s + ' > :nth-child(2)'))[side]);"
                " return [width(arguments[0], 'borderBottomWidth') > 0,"
                "  width(arguments[1], 'borderTopWidth') > 0];",
                upper,
                lower,
            )

        assert rules == drawn

    def _hovered(self, row: str, cell: str) -> str:
        force_hover(self.browser, row)
        return self.browser.execute_script(
            "return getComputedStyle(document.querySelector(arguments[0]))"
            "  .backgroundColor;",
            f"{row} > {cell}",
        )


@pytest.mark.webtest
class BookkeepingMonthDetailedAndSummary(TestCase, Browser):
    def test_a_month_table_stripes_its_even_rows_and_its_pinned_cell_opaquely(self):
        IncomeFactory()
        IncomeFactory(income_type=IncomeTypeFactory(title="Kitos"))
        self.open_at(reverse("bookkeeping:detailed"), 1280)

        shades = self.browser.execute_script(
            "return [...document.querySelectorAll('.month-table tbody tr')].map(tr =>"
            " [0, 1].map(i => { const s = getComputedStyle(tr.children[i]);"
            " return [s.backgroundColor, s.backgroundImage]; }));"
        )

        # the pinned name cell lays the stripe over paper, so nothing scrolls into
        # view under it
        assert shades == [
            [[PAPER, "none"], [CLEAR, "none"]],
            [[PAPER, f"linear-gradient({STRIPE}, {STRIPE})"], [STRIPE, "none"]],
        ]

    def test_a_month_table_sets_its_name_column_left(self):
        IncomeFactory()
        self.open_at(reverse("bookkeeping:detailed"), 1280)

        aligns = self.browser.execute_script(
            "return [...document.querySelectorAll("
            "  '.month-table :is(thead tr:last-child, tbody tr, tfoot tr)')]"
            "  .map(tr => getComputedStyle(tr.children[0]).textAlign);"
        )

        # the skin alone aligns it: the cells carry no class of their own
        assert aligns == ["left"] * 3

    def test_a_sortable_header_draws_the_paper_arrow(self):
        IncomeFactory()
        self.open_at(reverse("bookkeeping:detailed"), 1280)

        arrows = self.browser.execute_script(
            "return [...document.querySelectorAll('.sortable-header-row th > a')]"
            "  .map(a => getComputedStyle(a, '::before'))"
            "  .map(s => [s.fontFamily, s.content]);"
        )

        # Bootstrap Icons' chevron-expand, not the legacy Glyphicons sort (Q190)
        assert set(map(tuple, arrows)) == {("bootstrap-icons", '""')}

    @parameterized.expand([(360, True), (1500, False)])
    def test_month_table_fades_its_edge_only_while_it_scrolls(self, width, fade):
        IncomeFactory()
        self.open_at(reverse("bookkeeping:detailed"), width)

        faded = self.browser.execute_script(
            "return getComputedStyle(document.querySelector('.month-table'))"
            "  .maskImage !== 'none';"
        )
        assert faded is fade

    def test_a_swap_beside_a_table_with_no_pin_library_throws_nothing(self):
        # the summary draws a .sticky-table and loads no sticky-table-headers.js
        self.open(reverse("bookkeeping:summary_savings_and_incomes"))
        self.browser.execute_script(
            CATCH_ERRORS
            + f" htmx.ajax('GET', '{reverse('incomes:new')}', '#mainModal');"
        )
        self.wait_until_idle()

        swap = self.browser.execute_script(
            "return {tables: document.querySelectorAll('.sticky-table').length,"
            " form: !!document.querySelector('#mainModal .modal-form'), errors};"
        )
        assert swap == {"tables": 1, "form": True, "errors": []}
