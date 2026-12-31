import time
from datetime import date
from unittest.mock import patch
from urllib.parse import urlparse

import pytest
import time_machine
from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import (
    FIND_TIP,
    PINNED,
    RACE_WAIT,
    SCROLL_PAST_THE_TOP_OF,
    Browser,
    PlaywrightTimeoutError,
)
from ...core.tests.utils import MONTH_NAMES, select_year
from ...expenses.models import Expense, ExpenseName, ExpenseType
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
from ...savings.tests.factories import SavingTypeFactory
from ...users.tests.factories import UserFactory
from .. import balance_sources
from ..tabs import INDEX_TABS, MONTH_TABS
from .factories import AccountWorthFactory, PensionWorthFactory
from .helper import FAILED_REFRESH, REFRESH_URL
from .signals.helpers import buy, worth, worth_date

pytestmark = pytest.mark.django_db

CHART_ROOTS = (
    "#chart-balance-container .highcharts-root,"
    " #chart-expenses-container .highcharts-root,"
    " #chart-incomes-expenses-container .highcharts-root"
)
SUMMARY_CHART_ROOTS = (
    "#chart-balance-container .highcharts-root,"
    " #chart-incomes-container .highcharts-root,"
    " #chart-incomes-types-container .highcharts-root"
)
SAVED_CHART_ROOT = "#chart-saved-container .highcharts-root"
FUNDS_CHART_ROOTS = '[id^="chart-funds-"] .highcharts-root'
SMALL_CHART_ROOTS = '[id^="chart-small-"] .highcharts-root'
# a Small chart's `read_chart` reads: the years labelled, the figures printed
SMALL_CHART_YEARS = (
    "return c.xAxis[0].tickPositions.map(p => c.xAxis[0].categories[p]);"
)
SMALL_CHART_TOTAL = (
    "return c.container.closest('.panel').querySelector('.panel__aside').textContent;"
)
SMALL_CHART_FIGURES = (
    "return c.series[0].points.filter(p => p.dataLabel)"
    ".map(p => p.dataLabel.element.textContent);"
)
FUNDS_CHART = "chart-funds-funds-container"
FUNDS_SUM_CHART = "chart-funds-funds_shares_pensions-container"
# a Summary chart's `read_chart` script: each series' name, points and printed
# figures
SUMMARY_FIGURES = (
    "return c && c.series.map(s => [s.name, s.points.map(p => p.y),"
    " s.points.filter(p => p.dataLabel)"
    ".map(p => p.dataLabel.element.textContent)]);"
)
# the Summary Tab each chart is on, opened at a Span by its path
SUMMARY_TAB_PATHS = {
    "chart-balance-container": "/summary/balance/",
    "chart-incomes-container": "/summary/balance/",
    "chart-incomes-types-container": "/summary/balance/",
    "chart-saved-container": "/summary/saved/",
    FUNDS_CHART: "/summary/funds/",
    FUNDS_SUM_CHART: "/summary/funds/",
}
PLAN_CHART = "chart-plan-container"
FREE_MONEY_CHART = "chart-free-money-container"
LAST_YEAR_CHART = "chart-last-year-container"
# a `read_chart` expression: the Free money chart's points that print a figure
FREE_MONEY_FIGURES = (
    "c.series.flatMap(s => s.points.filter(p => p.dataLabel"
    " && p.dataLabel.visibility !== 'hidden'))"
)
FREE_MONEY_FIGURE_TEXTS = (
    f"return {FREE_MONEY_FIGURES}.map(p => [p.x, p.dataLabel.textStr]);"
)
# the open tooltip's lines as `tip`, none while Highcharts hides it by `visibility`
# or before it first opens
TIP_LINES = (
    " const label = c.tooltip.label;"
    " const tip = label && label.element.checkVisibility({visibilityProperty: true})"
    "  ? label.text.element.innerText.split('\\n').filter(Boolean) : [];"
)
# the tooltip's lines on the 3rd, the fact's and the plan's
FREE_MONEY_TOOLTIP_ON_THE_3RD = (
    "c.tooltip.refresh([c.series[0].points[2], c.series[1].points[2]]);"
    f"{TIP_LINES} return tip;"
)
THE_26TH = date(1999, 1, 26)
# the lines chart's year, over by now: its averages divide by twelve
A_PAST_YEAR = date(1999, 1, 1)
MONTH_CHART_ROOTS = (
    f"#{PLAN_CHART} .highcharts-root, #{LAST_YEAR_CHART} .highcharts-root,"
    f" #{FREE_MONEY_CHART} .highcharts-root"
)
# (date, type, cents) the Last year chart draws in January 1999 on the 19th: 123,45
# this year, 50,45 last year to the 19th, 60,45 its whole month
WHOLE_EUROS = (
    (date(1999, 1, 2), "Maistas", 12345),
    (date(1998, 1, 2), "Maistas", 5045),
    (date(1998, 1, 25), "Maistas", 1000),
)
# Maistas' 113 beside its whole month of 118 last year; Kuras none last year
MARK_PAST_A_FIGURE = (
    (date(1999, 1, 2), "Maistas", 11300),
    (date(1999, 1, 2), "Kuras", 5000),
    (date(1998, 1, 2), "Maistas", 9800),
    (date(1998, 1, 25), "Maistas", 2000),
)


def tip_on_the_first_bar(row: int) -> str:
    """A `read_chart` script: the tooltip's lines once the pointer reaches the first
    bar of row `row`."""
    return (
        f"const bar = c.series[0].points[{row}].graphic.element;"
        " const r = bar.getBoundingClientRect();"
        " const at = {bubbles: true, clientX: r.x + r.width / 2,"
        "  clientY: r.y + r.height / 2};"
        " bar.dispatchEvent(new MouseEvent('mouseover', at));"
        " bar.dispatchEvent(new MouseEvent('mousemove', at));"
        f"{TIP_LINES} return tip;"
    )


# a type at its plan, one at exactly 110 % of it and one a cent past that
PLAN_STATES = (("Within", 1000, 1000), ("Near", 1000, 1100), ("Over", 1000, 1101))
# (type, plan, spent): over 110 %, up to it, at plan, short, no plan, a bar too short
# to hold its figure, one held by less than the plot's left margin, and none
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
# Safari gives a pressed button no focus: the body takes it
PRESS_AS_SAFARI = """() => document.addEventListener('mousedown', event => {
    if (event.target.closest('button')) {
        event.preventDefault();
        document.body.focus();
    }
})"""
EXPENSE_PARTS = "#chart-expenses-container .highcharts-data-label text"
TWO_BIG_TYPES = [("Big", 12345000), ("Small", 4115000)]
# 51,25 % and 48,75 % of their 144,80: a float falls a hair short of both halves,
# divided first or in euros
HALF_SHARES = (7421, 7059)
# the expenses chart's one bar in a year with no expenses
NO_EXPENSES_TYPES = ["Išlaidų nėra"]
MONTH_CHARTS = ("chart-balance-container", "chart-incomes-expenses-container")
TOOLTIP_CHARTS = ("chart-expenses-container", *MONTH_CHARTS)
NO_INCOMES_TIP = "th > .tip[data-tip^='Nebūtinos išlaidos']"
BALANCE_MONTHS = "#chart-balance-container .highcharts-xaxis-labels text"
# a body cell's name, a header's "?" after its label and sum
TIPS = ("#accounts td .tip", NO_INCOMES_TIP)
# the page's uncaught errors, gathered into window.errors from here on
CATCH_ERRORS = (
    " window.errors = []; addEventListener('error', e => errors.push(e.message));"
)
DEBTS_SWITCH = "#table-balance .switch"
# its state, and the columns its visible cells span: every column (Q168)
DEBTS_OFF = {"checked": "false", "spans": [7]}
DEBTS_ON = DEBTS_OFF | {"checked": "true", "spans": [11]}
# focus the page's tab stop just before the one at `selector`
FOCUS_THE_STOP_BEFORE = (
    "(selector) => { const stops = [...document.querySelectorAll("
    "  'a[href], button, input, select, textarea, [tabindex]')]"
    "  .filter(e => e.tabIndex >= 0 && e.checkVisibility());"
    " stops[stops.indexOf(document.querySelector(selector)) - 1].focus(); }"
)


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


def _zero_part(key: str) -> str:
    """A `read_chart` expression: the y axis' part at 0, its band (`to`) or its rule
    (`value`)."""
    return f"c.yAxis[0].plotLinesAndBands.find(part => part.options.{key} === 0)"


def tooltip_on_mark(series: str, x: int) -> str:
    """A `read_chart` script's start: a pointer moved onto the centre of point `x` of
    the series `series` names, as a user's would, the tooltip's lines `tip`. The chart
    is scrolled into view first: a point below the fold hits no element. The event's
    `view` makes its `pageY` count the scroll, which Highcharts reads."""
    return (
        "c.renderTo.scrollIntoView({block: 'center', behavior: 'instant'});"
        f" const mark = c.series.find(s => s.options.id === '{series}')"
        f".points[{x}].graphic.element.getBoundingClientRect();"
        " const at = {clientX: mark.left + mark.width / 2,"
        " clientY: mark.top + mark.height / 2, bubbles: true, view: window};"
        " const hit = document.elementFromPoint(at.clientX, at.clientY);"
        " ['mouseover', 'mousemove'].forEach("
        "  type => hit.dispatchEvent(new MouseEvent(type, at)));"
        f"{TIP_LINES}"
    )


def tooltip_at(x: int) -> str:
    """A `read_chart` script's start: the tooltip opened on point `x`, its lines `tip`,
    none while it is hidden."""
    return (
        f"const at = c.series.map(s => s.points[{x}]);"
        " c.tooltip.refresh(c.options.tooltip.shared ? at : at[0]);"
        f"{TIP_LINES}"
    )


def _spend_on(spent):
    """Each (date, type, cents) an expense of a type of that title, one type a title."""
    titles = dict.fromkeys(title for _, title, _ in spent)
    types = {title: ExpenseTypeFactory(title=title) for title in titles}
    for day, title, cents in spent:
        ExpenseFactory(
            date=day,
            expense_type=types[title],
            expense_name=ExpenseNameFactory(parent=types[title]),
            price=cents,
        )


def _spend(spent):
    """Each (title, cents) spent on 1 January 1999, one type a title."""
    _spend_on([(date(1999, 1, 1), title, cents) for title, cents in spent])


def _unnecessary_savings():
    journal = JournalFactory()
    journal.unnecessary_savings = True
    journal.save()


def _three_tips():
    _unnecessary_savings()
    AccountWorthFactory()


def _no_rows():
    """Seeds nothing: the tab draws with no rows."""


def _summary_years():
    """Incomes and expenses in each of the 12 years up to today's, so each Span draws
    its own years."""
    salary = IncomeTypeFactory(title="Salary", type="salary")
    for year in range(date.today().year - 11, date.today().year + 1):
        IncomeFactory(date=date(year, 1, 1), price=100000 + year, income_type=salary)
        ExpenseFactory(date=date(year, 1, 1), price=50000 + year)


def _savings_each_year():
    """1.000,00 of incomes and 250,00 of savings in each of the 12 years up to
    today's."""
    fund = SavingTypeFactory(title="Fondas A")
    for year in range(date.today().year - 11, date.today().year + 1):
        IncomeFactory(date=date(year, 1, 1), price=100000)
        buy(fund, 25000, when=date(year, 1, 1))


def _monthly_incomes():
    """1998 over 12 months: 1.200,00 of salary is 100 a month, and with 1.200,00 other
    all incomes are 200; 1999 over its 6 months reached: 720,00 of salary is 120, with
    360,00 other all incomes 180; 2000 is Coming and draws a gap."""
    salary = IncomeTypeFactory(title="Salary", type="salary")
    other = IncomeTypeFactory(title="Other", type="other")
    for year, salary_price, other_price in (
        (1998, 120000, 120000),
        (1999, 72000, 36000),
    ):
        IncomeFactory(date=date(year, 1, 1), price=salary_price, income_type=salary)
        IncomeFactory(date=date(year, 1, 1), price=other_price, income_type=other)
    IncomeFactory(date=date(2000, 1, 1), price=120000, income_type=salary)


def _incomes_and_expenses(expenses):
    """1.000,00 of incomes in 1998 and 2.000,00 in 1999, and `expenses`."""

    def seed():
        for year, price in ((1998, 100000), (1999, 200000)):
            IncomeFactory(date=date(year, 1, 1), price=price)
        for year, price in expenses:
            ExpenseFactory(date=date(year, 1, 1), price=price)

    return seed


def _income_types():
    """Alga, the biggest over 1997-1999, earned 900,00 and 800,00 and nothing in 1999;
    Kita 100,00, 200,00 and 300,00."""
    alga = IncomeTypeFactory(title="Alga")
    kita = IncomeTypeFactory(title="Kita")
    for year, price in ((1997, 90000), (1998, 80000)):
        IncomeFactory(date=date(year, 1, 1), price=price, income_type=alga)
    for year, price in ((1997, 10000), (1998, 20000), (1999, 30000)):
        IncomeFactory(date=date(year, 1, 1), price=price, income_type=kita)


def _half_shares():
    """Alga and Kita earned `HALF_SHARES` in 1999."""
    for title, price in zip(("Alga", "Kita"), HALF_SHARES, strict=True):
        IncomeFactory(
            date=date(1999, 1, 1),
            price=price,
            income_type=IncomeTypeFactory(title=title),
        )


def _saved_years():
    """1996: an expense alone, neither incomes nor savings; 1997: 1.000,00 of incomes
    and no savings; 1998: 2.000,00 of incomes and 500,00 of savings; 1999: 300,00 of
    savings and no incomes."""
    ExpenseFactory(date=date(1996, 1, 1))
    fund = SavingTypeFactory(title="Fondas A")
    for year, price in ((1997, 100000), (1998, 200000)):
        IncomeFactory(date=date(year, 1, 1), price=price)
    for year, price in ((1998, 50000), (1999, 30000)):
        buy(fund, price, when=date(year, 1, 1))


def _a_fund_down_30_cents():
    """1.000,00 paid in in 1997, worth 999,70 at its end: a loss of 0,03 %."""
    fund = SavingTypeFactory(title="Fund")
    buy(fund, 100000, when=date(1997, 1, 1))
    worth(fund, 99970, year=1997)


def _funds_years(first=1997):
    """Fondai: `first` 1.000,00 paid in, worth 1.200,00 at its end; the next year
    1.500,00, worth 1.300,00, a loss; one fund in each other group, so each of the
    six charts draws."""
    fund = SavingTypeFactory(title="Fondas A", type="funds")
    for year, paid, worth_of in ((first, 100000, 120000), (first + 1, 50000, 130000)):
        buy(fund, paid, when=date(year, 1, 1))
        worth(fund, worth_of, year=year)
    for kind in ("shares", "pensions"):
        other = SavingTypeFactory(title=f"Kitas {kind}", type=kind)
        buy(other, 10000, when=date(first + 1, 1, 1))
        worth(other, 10000, year=first + 1)
    pension = PensionFactory(date=date(first + 1, 1, 1))
    PensionWorthFactory(
        pension_type=pension.pension_type, date=worth_date(year=first + 1)
    )


def _funds_last_years():
    """`_funds_years` in the two years before today's, inside every Span."""
    _funds_years(date.today().year - 2)


def _picked_items():
    """Three types this year, Kava with two names, so a search can match a type, a name
    or neither: Duona the biggest, then Kava, then Žaislai."""
    on = date(date.today().year, 1, 1)
    items = {}
    for type_title, names, price in (
        ("Duona", ("Batonas",), 30000),
        ("Kava", ("Pupelės", "Malta"), 20000),
        ("Žaislai", ("Lėlės",), 10000),
    ):
        expense_type = ExpenseTypeFactory(title=type_title)
        spent_on = [
            ExpenseNameFactory(title=name, parent=expense_type) for name in names
        ]
        ExpenseFactory(
            date=on, expense_type=expense_type, expense_name=spent_on[0], price=price
        )
        items[type_title] = expense_type.pk
    return items


def _a_short_bar():
    """Alga, the biggest over 1997-1999, earned 900,00, 800,00 and 30,00, the last 3 %
    of 1999; Kita 100,00, 200,00 and 970,00."""
    alga = IncomeTypeFactory(title="Alga")
    kita = IncomeTypeFactory(title="Kita")
    for year, price in ((1997, 90000), (1998, 80000), (1999, 3000)):
        IncomeFactory(date=date(year, 1, 1), price=price, income_type=alga)
    for year, price in ((1997, 10000), (1998, 20000), (1999, 97000)):
        IncomeFactory(date=date(year, 1, 1), price=price, income_type=kita)


def _one_narrow_share():
    """Alga earned 1.000,00 in each of 1994-1999, all of five years' incomes; in 1999
    Kita, Nuoma and Dovanos 3.333,00 each beside it, so its 1999 share is 9,1 %, a
    label narrower than 1994-1998's 100,0 %."""
    alga = IncomeTypeFactory(title="Alga")
    for year in range(1994, 2000):
        IncomeFactory(date=date(year, 1, 1), price=100000, income_type=alga)
    for title in ("Kita", "Nuoma", "Dovanos"):
        kind = IncomeTypeFactory(title=title)
        IncomeFactory(date=date(1999, 1, 1), price=333300, income_type=kind)


def _as_opened(test, container: str):
    """No redraw: the chart as its page drew it."""


def _toggle_the_second_series(test, container: str):
    """What a legend click runs: the second series hidden, then shown again."""
    test.read_chart(
        container, "c.series[1].setVisible(false); c.series[1].setVisible(true);"
    )
    test.wait_two_frames()


def _narrow_to_360(test, container: str):
    test.reflow_to(360, container)


def _widen_to_1500(test, container: str):
    test.reflow_to(1500, container)


def _draws(reload):
    """A reload's charts: those drawn on load, each root's state, the draws."""
    return [reload["drawn_on_load"], reload["roots"], reload["draws"]]


def _errors(reload):
    return reload["errors"]


def _hovering(selector: str):
    """A row's act: DevTools holds `:hover` on `selector`."""
    return lambda test: test.force_hover(selector)


def _is(value):
    """A row's expected `value`, as a function of the test."""
    return lambda _: value


def _still(_):
    """A row's act: none."""


def _last_year(read: str):
    """A row's read: `read` run on the Last year chart."""
    return lambda test: test.read_chart(LAST_YEAR_CHART, read)


def _last_year_rows(test):
    """The Plan chart's rows, then the Last year chart's rows and its points a series."""
    return [
        test._read_plan("return chart.xAxis[0].categories;"),
        *test.read_chart(
            LAST_YEAR_CHART,
            "return [c.xAxis[0].categories, c.series.map(s => s.points.length)];",
        ),
    ]


# Kuras and Maistas on 2 January of 1999 and of 1998
TWO_YEARS_OF_TWO_TYPES = [
    (date(year, 1, 2), title, cents)
    for title, cents in (("Kuras", 1000), ("Maistas", 3000))
    for year in (1999, 1998)
]
BAR_FIGURES = "return c.series.map(s => s.points.map(p => p.dataLabel?.textStr));"
# the Free money chart's day labels a reader sees
SHOWN_DAYS = (
    "const shown = [...c.container.querySelectorAll("
    "'.highcharts-xaxis-labels text')]"
    ".filter(t => getComputedStyle(t).visibility !== 'hidden'"
    " && t.getBBox().width > 0);"
    " return shown.map(t => t.textContent);"
)
POINTS_AND_RULES = (
    "return [c.series.map(s => s.points.length), c.xAxis[0].plotLinesAndBands.length];"
)


def _press_the_first_day(test):
    test.page.locator("#row-1 > td").first.click()
    test.wait_until_idle()
    test.wait_two_frames()


TWO_TYPES = [("Transportas remontas", 60000), ("Transportas kuras", 180000)]


def _expense_names(test):
    """The Expenses chart's bar names a reader sees."""
    return test._each(
        "#chart-expenses-container .highcharts-xaxis-labels text",
        "e.checkVisibility({visibilityProperty: true}) && e.textContent",
    )


def _line_rules(test):
    """The lines chart's average rules: the values they are drawn at, then each one's
    label with its state."""
    values = test.read_chart(
        "chart-incomes-expenses-container",
        "return c.yAxis[0].plotLinesAndBands.map(rule => rule.options.value);",
    )
    labels = test._each(
        "#chart-incomes-expenses-container .chart-rule-label",
        "[e.textContent,"
        " [...e.classList].find(c => c.startsWith('chart-rule-label--'))]",
    )
    return [values, labels]


DEBTS_PRESSES = (
    ("click", lambda test: test._click_the_debts_switch()),
    ("enter", lambda test: test._key_on_the_debts_switch("Enter")),
    ("space", lambda test: test._key_on_the_debts_switch("Space")),
)


class _Webtest(TestCase, Browser):
    def setUp(self):
        super().setUp()
        # the user's year; this file's dates and expected years are set against it
        select_year(UserFactory(), 1999)


# a failed `race`'s `second`s: one doing nothing, one clicking what is not there
def _no_step(test):
    pass


def _click_nowhere(test):
    test.page.locator("#nowhere").click()


# (name, `second`, `drawn`, the step its error names)
FAILED_RACES = (
    ("drawn_never_true", _no_step, "() => false", "`drawn` (() => false)"),
    ("second_never_done", _click_nowhere, "() => true", "`second`"),
)


@pytest.mark.webtest
class BookkeepingIndex(_Webtest):
    # `race`, Browser's: a `second` sent late lands (a pause stands in for the busy
    # CPU its scrim comment names), and the page's animations and waits run as before
    @parameterized.expand(
        [
            (
                "landing",
                lambda test: test.page.locator("#tab-balance").get_attribute(
                    "aria-selected"
                ),
                "true",
            ),
            (
                "leaving_the_animations_running",
                lambda test: test._timeline_runs(),
                True,
            ),
            (
                "leaving_waits_past_the_race_cut",
                lambda test: test._waits_past_the_race_cut(),
                True,
            ),
        ]
    )
    def test_a_races_second_sent_late(self, _, read, expected):
        self.open("/")
        self.race(
            INDEX_TABS["funds"].url,
            lambda: self.page.locator("#tab-funds").click(),
            self._click_balance_late,
            "() => !!document.querySelector('#tab_content :not([data-old])')",
        )

        assert read(self) == expected

    # `race`, Browser's: a step that never ends fails in seconds, not after a 30 s
    # timeout, and lets its held answer through
    @parameterized.expand(
        [
            row
            for name, second, drawn, step in FAILED_RACES
            for row in (
                (
                    f"{name}_naming_the_step",
                    second,
                    drawn,
                    lambda test, raised, took: (str(raised.value), took < 10),
                    (
                        f"race on {INDEX_TABS['funds'].url}: {step} not done in 5 s",
                        True,
                    ),
                ),
                (
                    f"{name}_releasing_its_held_answer",
                    second,
                    drawn,
                    lambda test, raised, took: test.page.evaluate(
                        "() => !!document.querySelector("
                        "'#tab_content .stat-cards:not([data-old])')"
                    ),
                    True,
                ),
            )
        ]
    )
    def test_a_failed_race(self, _, second, drawn, read, expected):
        self.open("/")
        started = time.monotonic()
        with pytest.raises(AssertionError) as raised:
            self.race(
                INDEX_TABS["funds"].url,
                lambda: self.page.locator("#tab-funds").click(),
                lambda: second(self),
                drawn,
            )
        took = time.monotonic() - started
        self.wait_until_idle()

        assert read(self, raised, took) == expected

    # the chevron opens the menu, the name its page, and a pointer over either nothing
    @parameterized.expand(
        [
            ("chevron_pressed", lambda test: None, ("/books/", "1999", True)),
            (
                "chevron_pressed_again",
                lambda test: test._year_chevron().click(),
                ("/books/", "1999", False),
            ),
            (
                "escape",
                lambda test: test.page.keyboard.press("Escape"),
                ("/books/", "1999", False),
            ),
            (
                "pressed_outside",
                lambda test: test.page.mouse.click(700, 600),
                ("/books/", "1999", False),
            ),
            (
                "a_row_focused",
                lambda test: test._press_keys("Tab", "Tab"),
                ("/books/", "1999", True),
            ),
            (
                "tabbed_past_its_end",
                lambda test: test._leave_the_last_year(),
                ("/books/", "1999", False),
            ),
            (
                "chevron_pressed_with_a_row_focused",
                lambda test: (test._press_keys("Tab"), test._year_chevron().click()),
                ("/books/", "1999", False),
            ),
            (
                "chevron_pressed_in_safari_with_a_row_focused",
                lambda test: (
                    test.page.evaluate(PRESS_AS_SAFARI),
                    test._press_keys("Tab"),
                    test._year_chevron().click(),
                ),
                ("/books/", "1999", False),
            ),
            # a press between the rows, or in Safari on one, focuses no row
            (
                "edge_pressed_with_a_row_focused",
                lambda test: (
                    test._press_keys("Tab"),
                    test._year_menu().click(position={"x": 100, "y": 3}),
                ),
                ("/books/", "1999", True),
            ),
            (
                "tabbed_on_from_a_pressed_edge",
                lambda test: (
                    test._year_menu().click(position={"x": 100, "y": 3}),
                    test._press_keys("Tab", "Enter"),
                ),
                ("/books/", "2004", False),
            ),
            # the browser may keep the page whole for Back
            (
                "page_left",
                lambda test: test.page.evaluate(
                    "() => window.dispatchEvent(new PageTransitionEvent('pagehide'))"
                ),
                ("/books/", "1999", False),
            ),
            (
                "a_year_picked",
                lambda test: test._year_menu().get_by_text("2001").click(),
                ("/books/", "2001", False),
            ),
        ]
    )
    @time_machine.travel("2003-06-15")
    def test_a_press_on_its_chevron_opens_the_year_menu(self, _, then, expected):
        self.open("/books/")
        self._year_chevron().click()

        then(self)
        self.wait_until_idle()

        assert (
            self.page.url.removeprefix(self.live_server_url),
            self._year_name().text_content().strip(),
            self._year_menu().is_visible(),
        ) == expected

    @parameterized.expand(
        [
            ("name", lambda test: test._year_name().hover(), ("/books/", False)),
            ("chevron", lambda test: test._year_chevron().hover(), ("/books/", False)),
            ("name_pressed", lambda test: test._year_name().click(), ("/", False)),
        ]
    )
    @time_machine.travel("2003-06-15")
    def test_the_year_menu_stays_shut(self, _, act, expected):
        self.open("/books/")

        act(self)
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            self.page.url.removeprefix(self.live_server_url),
            self._year_menu().is_visible(),
        ) == expected

    # another window takes the focus from a row, and no element of the page gets it
    @time_machine.travel("2003-06-15")
    def test_the_year_menu_outlasts_a_lost_focus(self):
        errors = self.watch_page_errors()
        self.open("/books/")
        self._year_chevron().click()
        self._press_keys("Tab")

        self.page.evaluate("() => document.activeElement.blur()")
        self.wait_two_frames()

        assert (self._year_menu().is_visible(), errors) == (True, [])

    def _press_keys(self, *keys):
        for key in keys:
            self.page.keyboard.press(key)

    def _leave_the_last_year(self):
        self._year_menu().locator("a").last.focus()
        self._press_keys("Tab")

    def _year_name(self):
        return self.page.locator('#main-nav a[href="/"]')

    def _year_chevron(self):
        return self.page.locator('#main-nav [popovertarget="menu-bookkeeping"]')

    def _year_menu(self):
        return self.page.locator("#menu-bookkeeping")

    # its bars named biggest first; a year with no expenses draws no figure
    @parameterized.expand(
        [
            (
                "named_biggest_first",
                1500,
                TWO_TYPES,
                _expense_names,
                ["Transportas kuras", "Transportas remontas"],
            ),
            ("named_with_no_expenses", 1500, [], _expense_names, NO_EXPENSES_TYPES),
            (
                "figures_1500",
                1500,
                TWO_BIG_TYPES,
                lambda test: test._texts(EXPENSE_PARTS),
                ["123.450€ · 75,0%", "41.150€ · 25,0%"],
            ),
            (
                "figures_360",
                360,
                TWO_BIG_TYPES,
                lambda test: test._texts(EXPENSE_PARTS),
                ["123.450€ · 75,0%", "41.150€ · 25,0%"],
            ),
            (
                "figures_at_a_half",
                1500,
                list(zip(("Big", "Small"), HALF_SHARES, strict=True)),
                lambda test: test._texts(EXPENSE_PARTS),
                ["74€ · 51,3%", "71€ · 48,8%"],
            ),
            (
                "figures_no_expenses",
                1500,
                [],
                lambda test: test._texts(EXPENSE_PARTS),
                [],
            ),
        ]
    )
    def test_the_expenses_chart_draws_each_bar(self, _, width, spent, read, expected):
        _spend(spent)
        self.open_at(INDEX_TABS["charts"].url, width)

        assert read(self) == expected

    # its two lines named; a past year: 1.200€ and 2.400€ over twelve, nought ruled by
    # nothing (Q122), each rule named in its line's state
    @parameterized.expand(
        [
            (
                "names",
                [240000],
                lambda test: test._texts(
                    "#chart-incomes-expenses-container .highcharts-legend-item text"
                ),
                ["Pajamos", "Išlaidos"],
            ),
            (
                "rules_both",
                [240000],
                _line_rules,
                [
                    [100, 200],
                    [
                        ["Vidurkis: 100€", "chart-rule-label--data"],
                        ["Vidurkis: 200€", "chart-rule-label--harm"],
                    ],
                ],
            ),
            (
                # 17,94€ over twelve is 1,495€: 1€ as its Card reads, not 1,50€'s 2€
                "rules_an_average_just_under_1_50",
                [1794],
                _line_rules,
                [
                    [100, 1.495],
                    [
                        ["Vidurkis: 100€", "chart-rule-label--data"],
                        ["Vidurkis: 1€", "chart-rule-label--harm"],
                    ],
                ],
            ),
            (
                "rules_no_expenses",
                [],
                _line_rules,
                [[100], [["Vidurkis: 100€", "chart-rule-label--data"]]],
            ),
        ]
    )
    def test_the_lines_chart_draws_its_lines(self, _, spent, read, expected):
        self._open_the_lines_chart(spent)

        assert read(self) == expected

    # a column a month; figures, none at nought nor below 768px; nought ruled; one
    # series, so no legend
    @parameterized.expand(
        [
            (f"{role}_{width}", width, role, expected)
            for width, figures in ((1500, ["0,3k", "-1,5k"]), (767, []))
            for role, expected in (
                ("figures", _is(figures)),
                ("zero_at", _is([0])),
                ("series", _is(1)),
                ("legend", _is(0)),
            )
        ]
    )
    def test_the_balance_chart_draws_a_column_a_month(self, _, width, role, expected):
        assert self._balance_chart(width)[role] == expected(self)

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

    # March 1999: the months after it gaps (December already holds an expense, so it
    # draws), its tooltip naming it so far
    @parameterized.expand(
        [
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

    # the lines chart's tooltip gives the month's balance too
    def test_each_chart_tooltip_prints_whole_euros(self):
        self._open_charts_with_two_types(1500)

        assert {
            chart: self.read_chart(chart, tooltip_at(0) + " return tip;")
            for chart in TOOLTIP_CHARTS
        } == {
            "chart-expenses-container": ["Big", "300€ · 75,0%"],
            "chart-balance-container": ["Sausis", "Balansas: -400€"],
            "chart-incomes-expenses-container": [
                "Sausis",
                "Pajamos: 0€",
                "Išlaidos: 400€",
                "Balansas: -400€",
            ],
        }

    # a press turns it on, a second press off, a Worth save's reload draws it off
    # (Q173); off as the tab opens is the server's markup, test_index.py's
    @parameterized.expand(
        [
            *(
                (f"on_by_{name}_{width}", width, (press,), DEBTS_ON)
                for width in (1500, 360)
                for name, press in DEBTS_PRESSES
            ),
            *(
                (f"off_by_{name}_{width}", width, (DEBTS_PRESSES[0][1], act), DEBTS_OFF)
                for width in (1500, 360)
                for name, act in (
                    *DEBTS_PRESSES,
                    ("reload", lambda test: test.reload_the_tab()),
                )
            ),
        ]
    )
    def test_each_act_on_the_debts_switch_turns_it(self, _, width, acts, expected):
        self._open_the_debts(width)

        for act in acts:
            act(self)

        assert self._debts_switch() == expected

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

    def test_tab_on_a_phone_reaches_each_worth_row_s_name_first(self):
        AccountFactory(title="Account 0")
        AccountFactory(title="Account 1")
        self.open_at(INDEX_TABS["overview"].url, 360)
        self.page.locator(".quick-add__launch").click()
        self.press_the_pill("bookkeeping:accounts_worth_new", drawn_in=".launcher__own")
        self.page.evaluate(FOCUS_THE_STOP_BEFORE, "#id_form-0-date")

        focused = []
        for _ in range(6):
            self.page.keyboard.press("Tab")
            focused.append(self.page.evaluate("() => document.activeElement.id"))

        assert focused == [
            "id_form-0-account",
            "id_form-0-date",
            "id_form-0-price",
            "id_form-1-account",
            "id_form-1-date",
            "id_form-1-price",
        ]

    @parameterized.expand(
        [
            (f"{name}_{role}", tab, url_name, owner_factory, role, expected)
            for name, tab, url_name, owner_factory in (
                (
                    "accounts",
                    "overview",
                    "bookkeeping:accounts_worth_new",
                    AccountFactory,
                ),
                (
                    "savings",
                    "funds",
                    "bookkeeping:savings_worth_new",
                    SavingTypeFactory,
                ),
                (
                    "pensions",
                    "funds",
                    "bookkeeping:pensions_worth_new",
                    PensionTypeFactory,
                ),
            )
            for role, expected in (
                ("tab_swaps", 1),
                ("modal_open", False),
                ("form", False),
            )
        ]
    )
    def test_a_worth_saved_from_its_pill_leaves_only_the_reloaded_tab(
        self, _, tab, url_name, owner_factory, role, expected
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

        saved = self.page.evaluate(
            "() => { return {tab_swaps: tabSwaps,"
            " modal_open: document.getElementById('mainModalContainer').open,"
            " form: !!document.querySelector('#mainModal .modal-form')}; }"
        )
        assert saved[role] == expected

    # a body cell's name, a header's "?" after its label and sum: shut as loaded, and
    # a Tab from its cell's start opens it, so nothing before it is a stop
    @parameterized.expand(
        [
            (f"{name}_{act_name}", tip, act, opens)
            for name, tip in (("check", TIPS[0]), ("unnecessary", TIPS[1]))
            for act_name, act, opens in (
                ("shut_as_loaded", lambda test, tip: None, False),
                ("opened_by_tab", lambda test, tip: test._tab_into(tip), True),
            )
        ]
    )
    def test_tab_from_a_tip_cell_s_start_opens_its_tip(self, _, tip, act, opens):
        _three_tips()
        self.open_at(INDEX_TABS["overview"].url, 1500)

        act(self, tip)

        assert self._tip_opens(tip) == opens

    # one POST, then the tab's GET, which drops the stale mark; no error, and the
    # focus back on the button
    @parameterized.expand(
        [
            (
                "posts_once_then_reloads",
                "sent",
                lambda test: [
                    ["POST", REFRESH_URL, True],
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
    def test_space_on_the_refresh_button_refreshes_the_tab_in_place(
        self, _, read, expected
    ):
        self._press_space_on_the_refresh_button()

        assert self.page.evaluate(f"() => {{ return {read}; }}") == expected(self)

    # a refresh whose sync fails: its Check line swapped for the failed one, the focus
    # kept on the button, and a second press swaps the line again
    @parameterized.expand(
        [
            (
                "draws_the_failed_line",
                1,
                "document.querySelector('#check-line-accounts .check-line__text')"
                ".textContent.trim()",
                FAILED_REFRESH,
            ),
            ("keeps_the_focus", 1, "document.activeElement.id", "refresh-accounts"),
            (
                "swaps_again",
                2,
                "[sent.length, !!document.querySelector('#check-line-accounts[data-stale]')]",
                [2, False],
            ),
            ("throws_nothing", 2, "errors", []),
        ]
    )
    def test_a_failed_refresh_swaps_in_a_failed_line_that_keeps_working(
        self, _, presses, read, expected
    ):
        with patch.object(balance_sources, "sync_pensions", side_effect=DatabaseError):
            self._press_space_on_the_refresh_button()
            for _press in range(presses - 1):
                self.page.evaluate(
                    "() => { document.querySelector('#check-line-accounts')"
                    ".dataset.stale = ''; }"
                )
                self.page.keyboard.press("Space")
                self.wait_until_idle()

        assert self.page.evaluate(f"() => {{ return {read}; }}") == expected

    def _tip_opens(self, selector: str) -> bool:
        """Whether the tip is in a state its rule opens it in: hovered, or holding
        the focus."""
        return self.page.evaluate(
            "(selector) => document.querySelector(selector)"
            "  .matches(':hover, :focus')",
            selector,
        )

    def _open_charts_in_march(self):
        IncomeFactory(date=date(1999, 3, 1), price=50000)
        ExpenseFactory(date=date(1999, 12, 1), price=10000)
        self.open_at(INDEX_TABS["charts"].url, 1500)

    def _balance_chart(self, width: int) -> dict:
        """A year's 500,00 income against 200,00 then 1.500,00 spent."""
        IncomeFactory(price=50000)
        ExpenseFactory(price=20000)
        ExpenseFactory(date=date(1999, 2, 1), price=150000)
        self.open_at(INDEX_TABS["charts"].url, width)
        drawn = self.page.evaluate(
            "() => { const box = '#chart-balance-container ';"
            " const figures = box + '.highcharts-data-label text';"
            " return {"
            " figures: [...document.querySelectorAll(figures)].map(f => f.textContent),"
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

    def _open_the_lines_chart(self, spent: list[int]):
        """A past year's 1.200,00 income and `spent`, on the charts tab."""
        IncomeFactory(date=A_PAST_YEAR, price=120000)
        for price in spent:
            ExpenseFactory(date=A_PAST_YEAR, price=price)
        self.open_at(INDEX_TABS["charts"].url, 1500)

    def _tab_into(self, tip: str):
        """Tab from the start of the tip's cell."""
        self.page.evaluate(
            "(selector) => {" + FIND_TIP + " const cell = tip.closest('th, td');"
            " cell.tabIndex = -1; cell.focus(); }",
            tip,
        )
        self.page.keyboard.press("Tab")

    def _press_space_on_the_refresh_button(self):
        """Space on the Check line's button, each request htmx sends kept in `sent`, the
        tab's content marked stale: a reload drops the mark."""
        AccountWorthFactory()
        self.open_at(INDEX_TABS["overview"].url, 1500)
        self.page.evaluate(
            "() => { document.getElementById('refresh-accounts').focus();"
            " window.sent = [];"
            + CATCH_ERRORS
            + " document.addEventListener('htmx:before:request', e => {"
            "  const r = e.detail.ctx.request;"
            "  sent.push([r.method, new URL(r.action, location).pathname,"
            "   !!new Headers(r.headers).get('X-CSRFToken')]); });"
            " document.querySelector('#accounts').dataset.stale = ''; }"
        )
        self.page.keyboard.press("Space")
        self.wait_until_idle()

    def _expense_axis_with(self, price: int) -> list[str]:
        """The expense chart's axis labels once a third type, after the test's two,
        spends `price`."""
        _spend([("Huge", price)])
        self.open(INDEX_TABS["charts"].url)
        return self.y_axis_labels("chart-expenses-container")

    def _open_charts_with_two_types(self, width: int):
        _spend([("Big", 30000), ("Small", 10000)])
        self.open_at(INDEX_TABS["charts"].url, width)
        self.wait_for_charts_to_fit()

    def _each(self, selector: str, read: str) -> list:
        """`read`, an expression of `e`, for each element `selector` matches."""
        return self.page.evaluate(
            f"(selector) => [...document.querySelectorAll(selector)].map(e => {read})",
            selector,
        )

    def _texts(self, selector: str) -> list[str]:
        return self._each(selector, "e.textContent")

    def _open_the_debts(self, width: int):
        IncomeFactory()
        self.open_at(INDEX_TABS["balance"].url, width)

    def _click_the_debts_switch(self):
        self.page.locator(DEBTS_SWITCH).click()
        self.wait_two_frames()

    def _key_on_the_debts_switch(self, key):
        """`key` pressed on the switch, reached by Tab, as a keyboard user does."""
        self.page.evaluate(FOCUS_THE_STOP_BEFORE, DEBTS_SWITCH)
        self.page.keyboard.press("Tab")
        self.page.keyboard.press(key)
        self.wait_two_frames()

    def _debts_switch(self) -> dict:
        """Its state and the debt columns it shows."""
        return self.page.evaluate(
            "(selector) => { const own = document.querySelector(selector);"
            " const rows = document.querySelector('#table-balance table').rows;"
            " return {checked: own.getAttribute('aria-checked'),"
            " spans: [...new Set([...rows].map(row => [...row.cells]"
            "  .filter(c => c.checkVisibility())"
            "  .reduce((sum, c) => sum + c.colSpan, 0)))]}; }",
            DEBTS_SWITCH,
        )

    def _click_balance_late(self):
        self.page.wait_for_timeout(500)
        self.page.locator("#tab-balance").click()

    def _waits_past_the_race_cut(self) -> bool:
        """Whether a wait may last a second past `race`'s cut."""
        ends = self.page.evaluate("() => performance.now()") + (RACE_WAIT + 1) * 1000
        try:
            self.page.wait_for_function("(ends) => performance.now() > ends", arg=ends)
        except PlaywrightTimeoutError:
            return False
        return True

    def _timeline_runs(self) -> bool:
        """Whether the page's animation clock moves over 100 ms."""
        before = self.page.evaluate("() => document.timeline.currentTime")
        self.page.wait_for_timeout(100)
        return self.page.evaluate("(t) => document.timeline.currentTime > t", before)

    def press_the_pill(self, url_name, drawn_in=".quick-add__bar"):
        url = reverse(url_name)
        self.page.locator(f"{drawn_in} .quick-add__pill[hx-get='{url}']").click()
        self.wait_until_idle()


# what the launcher lists, whole and in order
ENTRY_ROWS = [
    "Išlaidas",
    "Gėrimą",
    "Pajamas",
    "Pervedimą",
    "Taupymą",
    "Paskolinti",
    "Pasiskolinti",
]
LINE_ROWS = [
    "Sąskaitą",
    "Pajamų rūšį",
    "Išlaidų rūšį",
    "Išlaidų pavadinimą",
    "Fondą",
    "Skaitiklį",
]
# counts each opening, and keeps whether the page took a key before the browser
WATCH_THE_LAUNCHER = """
window.launcherOpenings = 0;
window.keysTaken = [];
window.secondClicks = [];
window.escapesHeard = 0;
['click', 'dblclick'].forEach(type => document.addEventListener(type, event => {
    if (event.detail === 2) secondClicks.push(type);
}));
document.addEventListener('beforetoggle', event => {
    if (event.target.id === 'launcher' && event.newState === 'open') launcherOpenings++;
}, true);
window.addEventListener('keydown', event => {
    if (event.key.toLowerCase() === 'k') keysTaken.push(event.defaultPrevented);
    if (event.key === 'Escape' && document.querySelector('#launcher').open) escapesHeard++;
});
"""
LAUNCHER_STATE = """() => {
    const dialog = document.querySelector('#launcher');
    const form = document.querySelector('#mainModal .modal-form');
    const shown = selector => [...dialog.querySelectorAll(selector)]
        .filter(element => element.checkVisibility())
        .map(element => element.textContent);
    return {
        open: dialog.open,
        headings: shown('.launcher__heading'),
        rows: shown('.launcher__row'),
        typed: dialog.querySelector('input').value,
        form: form?.checkVisibility() ? form.getAttribute('hx-post') : '',
        title: form?.querySelector('[name=title]')?.value ?? '',
        on_its_button: document.activeElement.matches('.quick-add__launch'),
        openings: launcherOpenings,
        keys_taken: keysTaken,
        second_clicks: secondClicks,
        escapes_heard: escapesHeard,
    };
}"""
LAUNCHER_SHUT = {
    "open": False,
    "headings": [],
    "rows": [],
    "typed": "",
    "form": "",
    "title": "",
    "on_its_button": False,
    "openings": 1,
    "keys_taken": [True],
    "second_clicks": [],
    "escapes_heard": 0,
    "asked": [],
    "errors": [],
}
LAUNCHER_OPEN = LAUNCHER_SHUT | {
    "open": True,
    "headings": ["Įrašą", "Sąrašo eilutę"],
    "rows": ENTRY_ROWS + LINE_ROWS,
}
EXPENSE_FORM = "/expenses/new/"
ACCOUNT_FORM = "/accounts/new/"
FUND_FORM = "/savings/type/new/"


def _keys(*keys):
    def press(test):
        for key in keys:
            test.page.keyboard.press(key)

    return press


def _launcher_filtered(text, *keys):
    def act(test):
        _keys("Control+k")(test)
        test.page.keyboard.type(text)
        _keys(*keys)(test)
        test.wait_until_idle()

    return act


def _hold_enter_in_the_filter(test):
    _launcher_filtered("islaid")(test)
    # the key's own repeat, on what its first press left focused
    test.page.keyboard.down("Enter")
    test.page.keyboard.down("Enter")
    test.page.keyboard.up("Enter")


def _hold_enter_on_the_button(test):
    test.page.locator(".quick-add__launch").focus()
    test.page.keyboard.down("Enter")
    test.page.keyboard.down("Enter")
    test.page.keyboard.up("Enter")


def _launcher_under_a_form(test):
    _launcher_filtered("fond", "Enter")(test)
    test.page.locator("#mainModal [name=title]").fill("Swed")
    _keys("Control+k")(test)


def _press_a_row_twice(test):
    _keys("Control+k")(test)
    test.launcher_row(EXPENSE_FORM).evaluate("row => { row.click(); row.click(); }")


def _double_click_a_row(test):
    _keys("Control+k")(test)
    row = test.launcher_row(EXPENSE_FORM)
    test.hold_request(EXPENSE_FORM, row.dblclick).continue_()
    test.page.locator("#mainModal .modal-form").wait_for()


def _double_click_the_page_after_a_form(test):
    _launcher_filtered("islaid")(test)
    test.launcher_row(EXPENSE_FORM).click()
    test.wait_until_idle()
    _keys("Escape")(test)
    test.page.locator("#tab_content").dblclick(position={"x": 1, "y": 1})


def _hold_tab_past_the_button(test):
    test.page.locator(".quick-add__launch").focus()
    _keys("Shift+Tab")(test)
    test.page.keyboard.down("Tab")
    test.page.keyboard.down("Tab")
    test.page.keyboard.up("Tab")


def _ctrl_k_over_another_dialog(test):
    test.page.evaluate(
        "() => { const other = document.createElement('dialog');"
        " document.body.append(other); other.showModal(); }"
    )
    _keys("Control+k")(test)


def _drag_out_of_the_filter(test):
    _launcher_filtered("fond")(test)
    box = test.page.locator("#launcher input").bounding_box()
    test.page.mouse.move(box["x"] + 30, box["y"] + 10)
    test.page.mouse.down()
    test.page.mouse.move(5, box["y"] + 10)
    test.page.mouse.up()


def _reopen_the_launcher_early(test):
    _keys("Control+k")(test)
    form = test.hold_request(ACCOUNT_FORM, test.launcher_row(ACCOUNT_FORM).click)
    _keys("Control+k")(test)
    form.continue_()
    test.page.locator("#mainModal .modal-form").wait_for()


@pytest.mark.webtest
class BookkeepingLauncher(_Webtest):
    @parameterized.expand(
        [
            ("ctrl_k", _keys("Control+k"), LAUNCHER_OPEN),
            ("cmd_k", _keys("Meta+k"), LAUNCHER_OPEN),
            ("ctrl_k_in_capitals", _keys("Control+K"), LAUNCHER_OPEN),
            (
                "button",
                lambda test: test.page.locator(".quick-add__launch").click(),
                LAUNCHER_OPEN | {"keys_taken": []},
            ),
            (
                "k_alone",
                _keys("k"),
                LAUNCHER_SHUT | {"openings": 0, "keys_taken": [False]},
            ),
            (
                "ctrl_shift_k",
                _keys("Control+Shift+K"),
                LAUNCHER_SHUT | {"openings": 0, "keys_taken": [False]},
            ),
            (
                "ctrl_alt_k",
                _keys("Control+Alt+k"),
                LAUNCHER_SHUT | {"openings": 0, "keys_taken": [False]},
            ),
            (
                "button_double_clicked",
                lambda test: test.page.locator(".quick-add__launch").dblclick(),
                LAUNCHER_OPEN | {"keys_taken": []},
            ),
            (
                "over_another_dialog",
                _ctrl_k_over_another_dialog,
                LAUNCHER_SHUT | {"openings": 0},
            ),
            (
                "tab_held_past_the_button",
                _hold_tab_past_the_button,
                LAUNCHER_SHUT | {"openings": 0, "keys_taken": []},
            ),
            (
                "the_page_double_clicked_after",
                _double_click_the_page_after_a_form,
                LAUNCHER_SHUT
                | {
                    "typed": "islaid",
                    "second_clicks": ["click", "dblclick"],
                    "asked": [EXPENSE_FORM],
                },
            ),
            (
                "mid_word",
                _launcher_filtered("rus"),
                LAUNCHER_OPEN
                | {
                    "headings": ["Sąrašo eilutę"],
                    "rows": ["Pajamų rūšį", "Išlaidų rūšį"],
                    "typed": "rus",
                },
            ),
            (
                "text_dragged_out",
                _drag_out_of_the_filter,
                LAUNCHER_OPEN
                | {"headings": ["Sąrašo eilutę"], "rows": ["Fondą"], "typed": "fond"},
            ),
            (
                "ctrl_k_over_the_list",
                _launcher_filtered("fond", "Control+k"),
                LAUNCHER_OPEN
                | {
                    "headings": ["Sąrašo eilutę"],
                    "rows": ["Fondą"],
                    "typed": "fond",
                    "keys_taken": [True, True],
                },
            ),
            (
                "filter_and_enter",
                _launcher_filtered("islaid", "Enter"),
                LAUNCHER_SHUT
                | {"typed": "islaid", "form": EXPENSE_FORM, "asked": [EXPENSE_FORM]},
            ),
            (
                "the_form_closed",
                _launcher_filtered("islaid", "Enter"),
                LAUNCHER_SHUT
                | {"typed": "islaid", "on_its_button": True, "asked": [EXPENSE_FORM]},
                _keys("Escape"),
            ),
            (
                "enter_held",
                _hold_enter_in_the_filter,
                LAUNCHER_SHUT
                | {"typed": "islaid", "form": EXPENSE_FORM, "asked": [EXPENSE_FORM]},
            ),
            (
                "nothing_found",
                _launcher_filtered("zzz", "Enter"),
                LAUNCHER_OPEN | {"headings": [], "rows": [], "typed": "zzz"},
            ),
            (
                "one_group",
                _launcher_filtered(" FOND "),
                LAUNCHER_OPEN
                | {"headings": ["Sąrašo eilutę"], "rows": ["Fondą"], "typed": " FOND "},
            ),
            (
                "reopened",
                _launcher_filtered("fond", "Escape", "Control+k"),
                LAUNCHER_OPEN | {"openings": 2, "keys_taken": [True, True]},
            ),
            ("escape", _keys("Control+k", "Escape"), LAUNCHER_SHUT),
            (
                "press_beside_it",
                _keys("Control+k"),
                LAUNCHER_SHUT,
                lambda test: test.page.mouse.click(5, 5),
            ),
            (
                "over_a_form",
                _launcher_under_a_form,
                LAUNCHER_SHUT
                | {
                    "typed": "fond",
                    "form": FUND_FORM,
                    "title": "Swed",
                    "keys_taken": [True, True],
                    "asked": [FUND_FORM],
                },
            ),
            (
                "twice",
                _press_a_row_twice,
                LAUNCHER_SHUT | {"form": EXPENSE_FORM, "asked": [EXPENSE_FORM]},
            ),
            # its second press lands on the page the closed list lay over
            (
                "double_clicked",
                _double_click_a_row,
                LAUNCHER_SHUT | {"on_its_button": True, "asked": [EXPENSE_FORM]},
                _keys("Escape"),
            ),
            (
                "reopened_early",
                _reopen_the_launcher_early,
                LAUNCHER_SHUT
                | {
                    "form": ACCOUNT_FORM,
                    "openings": 2,
                    "keys_taken": [True, True],
                    "asked": [ACCOUNT_FORM],
                },
            ),
            (
                "enter_held_on_the_button",
                _hold_enter_on_the_button,
                LAUNCHER_OPEN | {"keys_taken": []},
            ),
        ]
    )
    def test_an_act_leaves_the_launcher_so(self, _, act, expected, then=_no_step):
        errors = self.watch_page_errors()
        self.page.add_init_script(WATCH_THE_LAUNCHER)
        self.open(INDEX_TABS["balance"].url)
        asked = []
        self.page.on("request", lambda sent: asked.append(urlparse(sent.url).path))

        act(self)
        self.wait_until_idle()
        then(self)

        state = self.page.evaluate(LAUNCHER_STATE)
        # a form's own scripts aside
        forms = [path for path in asked if not path.startswith("/static/")]
        assert state | {"asked": forms, "errors": errors} == expected

    def test_ctrl_k_on_a_page_with_no_bar_stays_the_browsers(self):
        errors = self.watch_page_errors()
        self.page.context.clear_cookies()
        self.page.add_init_script(WATCH_THE_LAUNCHER)
        self.open(reverse("users:login"))

        self.page.keyboard.press("Control+k")

        assert (self.page.evaluate("() => keysTaken"), errors) == ([False], [])

    def launcher_row(self, url):
        return self.page.locator(f"#launcher [hx-get='{url}']")


@pytest.mark.webtest
class BookkeepingChartTabs(_Webtest):
    # the index's and Month's chart tabs, each page opened on its first tab; a tab
    # opened by its URL is the reload test's row
    @parameterized.expand(
        [
            ("index", _no_rows, INDEX_TABS["overview"].url, "charts", CHART_ROOTS, 3),
            ("month", _no_rows, MONTH_TABS["days"].url, "plan", MONTH_CHART_ROOTS, 3),
            (
                "summary",
                _summary_years,
                "/summary/balance/5/",
                "balance",
                SUMMARY_CHART_ROOTS,
                3,
            ),
            (
                "summary_saved",
                _saved_years,
                "/summary/balance/5/",
                "saved",
                SAVED_CHART_ROOT,
                1,
            ),
            (
                "summary_funds",
                _funds_last_years,
                "/summary/balance/5/",
                "funds",
                FUNDS_CHART_ROOTS,
                6,
            ),
            (
                "summary_expenses",
                _picked_items,
                "/summary/balance/5/",
                "expenses",
                SMALL_CHART_ROOTS,
                3,
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_a_charts_tab_draws_its_charts_by_click(
        self, _, seed, url, tab, roots, drawn
    ):
        seed()
        errors = self.watch_page_errors()
        self.open(url)
        self.click_tab(tab)

        assert (drawn_charts(self.page, roots), errors) == (drawn, [])

    # opened by its URL and reloaded twice: a chart drawn by a script inside the tab
    # would draw again on every swap; a tab with no chart must find none to redraw;
    # the draws a row, the errors a row of their own
    @parameterized.expand(
        [
            (
                "index_overview",
                _no_rows,
                INDEX_TABS["overview"].url,
                CHART_ROOTS,
                _draws,
                [0, [], 0],
            ),
            (
                "index_charts",
                _no_rows,
                INDEX_TABS["charts"].url,
                CHART_ROOTS,
                _draws,
                [3, ["redrawn"] * 3, 3],
            ),
            (
                "month_days",
                _no_rows,
                MONTH_TABS["days"].url,
                MONTH_CHART_ROOTS,
                _draws,
                [0, [], 0],
            ),
            (
                "month_plan",
                _no_rows,
                MONTH_TABS["plan"].url,
                MONTH_CHART_ROOTS,
                _draws,
                [3, ["redrawn"] * 3, 3],
            ),
            (
                "index_overview_errors",
                _no_rows,
                INDEX_TABS["overview"].url,
                CHART_ROOTS,
                _errors,
                [],
            ),
            (
                "index_charts_errors",
                _no_rows,
                INDEX_TABS["charts"].url,
                CHART_ROOTS,
                _errors,
                [],
            ),
            (
                "month_days_errors",
                _no_rows,
                MONTH_TABS["days"].url,
                MONTH_CHART_ROOTS,
                _errors,
                [],
            ),
            (
                "month_plan_errors",
                _no_rows,
                MONTH_TABS["plan"].url,
                MONTH_CHART_ROOTS,
                _errors,
                [],
            ),
            # the Summary's Tab opened at a Span other than the root's
            (
                "summary_balance",
                _summary_years,
                "/summary/balance/10/",
                SUMMARY_CHART_ROOTS,
                _draws,
                [3, ["redrawn"] * 3, 3],
            ),
            (
                "summary_balance_errors",
                _summary_years,
                "/summary/balance/10/",
                SUMMARY_CHART_ROOTS,
                _errors,
                [],
            ),
            (
                "summary_saved",
                _saved_years,
                "/summary/saved/10/",
                SAVED_CHART_ROOT,
                _draws,
                [1, ["redrawn"], 1],
            ),
            (
                "summary_saved_errors",
                _saved_years,
                "/summary/saved/10/",
                SAVED_CHART_ROOT,
                _errors,
                [],
            ),
            (
                "summary_funds",
                _funds_last_years,
                "/summary/funds/10/",
                FUNDS_CHART_ROOTS,
                _draws,
                [6, ["redrawn"] * 6, 6],
            ),
            (
                "summary_funds_errors",
                _funds_last_years,
                "/summary/funds/10/",
                FUNDS_CHART_ROOTS,
                _errors,
                [],
            ),
            # opened with no `types`: the six biggest, here all three
            (
                "summary_expenses",
                _picked_items,
                "/summary/expenses/10/",
                SMALL_CHART_ROOTS,
                _draws,
                [3, ["redrawn"] * 3, 3],
            ),
            (
                "summary_expenses_errors",
                _picked_items,
                "/summary/expenses/10/",
                SMALL_CHART_ROOTS,
                _errors,
                [],
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_a_reloaded_tab_redraws_cleanly(self, _, seed, url, roots, read, expected):
        seed()
        self.open(url)

        reloads = [reload_charts(self, roots) for _ in range(2)]

        assert [read(reload) for reload in reloads] == [expected] * 2

    # Balansas' three charts go with their Tab: none is kept behind the one drawn
    @time_machine.travel("1999-06-15")
    def test_a_summary_tab_keeps_no_chart_of_the_one_before(self):
        _saved_years()
        self.open("/summary/balance/5/")
        self.click_tab("saved")

        assert self.page.evaluate(
            "() => Highcharts.charts.filter(c => c).map(c => c.renderTo.id)"
        ) == ["chart-saved-container"]


@pytest.mark.webtest
class BookkeepingMonth(_Webtest):
    @parameterized.expand(
        [
            ("opens_closes_opens", "shown", [True, False, True]),
            ("throws_nothing", "errors", []),
            # the second step is the redrawn row's: it pushes the month two back
            ("stepped_twice", "stepped", ["/month/days/1/", "Sausis"]),
        ]
    )
    def test_a_day_opens_closes_and_opens_again_after_two_month_swaps_without_an_error(
        self, _, role, expected
    ):
        ExpenseFactory(date=date(1999, 1, 1))
        self.open(reverse("bookkeeping:month_days", args=[3]))
        self.page.evaluate("() => {" + CATCH_ERRORS + " }")
        # Vasaris, then Sausis
        for _ in range(2):
            self.page.locator("#month-step-before").click()
            self.wait_until_idle()
        stepped = self._shown_month()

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

        assert {"shown": shown, "errors": errors, "stepped": stepped}[role] == expected

    # a Month step on Planas opens the next month's Planas, its URL pushed; Back
    # opens the month before again
    @parameterized.expand(
        [
            ("pushed", "stepped", ["/month/plan/4/", "Balandis"]),
            ("charts_drawn_once", "charts", {"roots": 3, "draws": 3}),
            ("back", "back", ["/month/plan/3/", "Kovas"]),
            ("throws_nothing", "errors", []),
            # the navbar's Month item is swapped in out of band with the step
            ("navbar_renamed", "navbar", "Balandis"),
        ]
    )
    @time_machine.travel("1999-03-15")
    def test_a_month_step_on_planas_opens_the_next_months_planas(
        self, _, role, expected
    ):
        ExpenseTypeFactory(title="Maistas")
        self.open(reverse("bookkeeping:month_plan", args=[3]))
        self.page.evaluate(
            "() => { window.draws = 0;"
            + CATCH_ERRORS
            + " Highcharts.addEvent(Highcharts.Chart, 'load', () => window.draws++); }"
        )

        self.page.locator("#month-step-after").click()
        self.wait_until_idle()
        read = {
            "stepped": self._shown_month(),
            "charts": self.page.evaluate(
                f"() => {{ return {{roots: document.querySelectorAll("
                f"'{MONTH_CHART_ROOTS}').length, draws: window.draws}}; }}"
            ),
            "errors": self.page.evaluate("() => { return window.errors; }"),
            "navbar": self.page.locator("#nav-month > a").text_content().strip(),
        }
        self.page.go_back()
        self.wait_until_idle()
        read["back"] = self._shown_month()

        assert read[role] == expected

    # a key on the Month row, even pressed twice, keeps the focus in the row it redraws:
    # on the control pressed, or at the year's edge on the step left
    @parameterized.expand(
        [
            (
                "step_inside_the_year",
                3,
                "#month-step-after",
                "Enter",
                1,
                "month-step-after",
            ),
            (
                "step_to_gruodis",
                11,
                "#month-step-after",
                "Enter",
                1,
                "month-step-before",
            ),
            ("step_to_sausis", 2, "#month-step-before", "Enter", 1, "month-step-after"),
            (
                "step_pressed_twice",
                3,
                "#month-step-after",
                "Enter",
                2,
                "month-step-after",
            ),
            ("tab_by_enter", 3, "#tab-plan", "Enter", 1, "tab-plan"),
            ("tab_by_arrow", 3, "#tab-days", "ArrowRight", 1, "tab-plan"),
        ]
    )
    def test_a_key_on_the_month_row_keeps_the_focus_in_it(
        self, _, month, control, key, presses, focused
    ):
        self.open(reverse("bookkeeping:month_days", args=[month]))
        self.page.evaluate("() => {" + CATCH_ERRORS + " }")
        self.page.locator(control).focus()

        for _ in range(presses):
            self.page.keyboard.press(key)
        self.wait_until_idle()
        self.wait_two_frames()

        assert self.page.evaluate(
            "() => [document.activeElement.id, window.errors]"
        ) == [focused, []]

    # the first press's end must not use up the focus the second's answer needs
    def test_two_quick_keys_on_a_step_to_the_years_edge_keep_the_focus(self):
        self.open(reverse("bookkeeping:month_days", args=[11]))
        self.page.locator("#month-step-after").focus()

        self.race(
            "/month/days/12/",
            lambda: self.page.keyboard.press("Enter"),
            lambda: self.page.keyboard.press("Enter"),
            "() => !document.querySelector('#month-step-after')",
        )

        assert self.page.evaluate("() => document.activeElement.id") == (
            "month-step-before"
        )

    # the last click into the row wins: a step's answer is drawn, and the late answer
    # to a step or Tab clicked before it is not drawn over it
    @parameterized.expand(
        [
            ("after_a_step", "/month/days/4/", "#month-step-after"),
            ("after_a_tab", "/month/plan/", "#tab-plan"),
        ]
    )
    # Dienos draws from today: a fixed day draws the same page on any run's date
    @time_machine.travel("1999-03-15")
    def test_the_last_month_step_clicked_is_the_month_drawn(self, _, held, first):
        drawn = (
            "() => !!document.querySelector("
            "'#tab_content .day-table__band:not([data-old])')"
        )
        self.open(reverse("bookkeeping:month_days", args=[3]))
        self.race(
            held,
            lambda: self.page.locator(first).click(),
            lambda: self.page.locator("#month-step-before").click(),
            drawn,
        )

        assert [
            *self._shown_month(),
            self.page.locator("#nav-month > a").text_content().strip(),
            # a late Planas answer would leave no day band
            self.page.evaluate(drawn),
        ] == ["/month/days/2/", "Vasaris", "Vasaris", True]

    def _shown_month(self):
        """The page's path and its heading's month."""
        return [
            self.page.url.removeprefix(self.live_server_url),
            self.page.locator("h1.visually-hidden").text_content(),
        ]

    # the opened day's list is read under the day table's head, its own in its row
    @parameterized.expand([(1500,), (360,)])
    def test_a_scroll_past_an_opened_day_pins_the_day_tables_head_alone(self, width):
        # the month the test user views
        ExpenseFactory(date=date(1999, 12, 1))
        self.open_at(MONTH_TABS["days"].url, width)
        _press_the_first_day(self)

        self.page.evaluate(SCROLL_PAST_THE_TOP_OF, ".day-table__list .sticky-table")
        self.wait_two_frames()

        assert {
            "day table": self.page.evaluate(PINNED, ".day-table"),
            "opened day": self.page.evaluate(PINNED, ".day-table__list .sticky-table"),
        } == {"day table": True, "opened day": False}

    # the swapped-in day table is pinned once: its head pins on a scroll past it, and
    # the swapped-out one's pin is gone with its print style
    @parameterized.expand([("pinned", True), ("print_styles", 1)])
    def test_a_tab_swap_and_back_keeps_one_pin_of_the_day_table(self, role, expected):
        self.open(MONTH_TABS["days"].url)

        for tab in ("plan", "days"):
            self.click_tab(tab)
        self.page.evaluate(SCROLL_PAST_THE_TOP_OF, ".day-table")
        self.wait_two_frames()

        assert {
            "pinned": self.page.evaluate(PINNED, ".day-table"),
            "print_styles": self.page.locator("head style[media=print]").count(),
        }[role] == expected

    # Planas' money axes read from 100 in thousands (L15)
    @parameterized.expand(
        [
            (
                "plan",
                # stacked, below the pair's 1200 px: the Plan chart across the width
                lambda test: test._open_plan((("Maistas", 300000, 100000),), 1199),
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

    def _hover_a_plan_figure(self):
        figure = self._plan_element(
            "return chart.series[1].points[0].dataLabel.element;"
        )
        # no actionability wait: a label under its chart's tracker is no click target
        figure.hover(force=True)

    # each fact's and plan's figure, none for 0, the tooltip; a plan is a label with no
    # mark or tooltip, the chart no legend: the Panel's names the states (Q77-Q86)
    @parameterized.expand(
        [
            (
                "figures",
                {"rows": PLAN_PLACES},
                _still,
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
                "tooltip",
                {"rows": PLAN_PLACES},
                _still,
                tooltip_at(0) + " return tip;",
                _is(
                    ["Over", "Faktas: 400€", "Planas: 300€"],
                ),
            ),
            (
                "plan_marks",
                {"rows": PLAN_PLACES},
                _still,
                "return chart.series[1].points.some(point => point.graphic);",
                _is(False),
            ),
            (
                "no_chart_legend",
                {"rows": PLAN_STATES},
                _still,
                "return Boolean(chart.legend.display);",
                _is(False),
            ),
            (
                "no_tooltip_on_a_plan_figure",
                {"rows": PLAN_STATES},
                lambda test: test._hover_a_plan_figure(),
                "return chart.tooltip.isHidden === false ? 'open' : 'shut';",
                _is("shut"),
            ),
        ]
    )
    def test_the_plan_chart_draws_its_figures_and_tooltip_alone(
        self, _, opened, act, read, expected
    ):
        self._open_plan(**opened)

        act(self)

        assert self._read_plan(read) == expected(self)

    # per row, this year's bar and last year's (today's adds last year's whole month,
    # a coming one last year's alone); euros, a tooltip naming it; 0 draws nothing
    @parameterized.expand(
        [
            *(
                (
                    f"rows_{name}",
                    TWO_YEARS_OF_TWO_TYPES,
                    today,
                    _last_year_rows,
                    [["Maistas", "Kuras"], ["Maistas", "Kuras"], points],
                )
                for name, today, points in (
                    ("todays_month", date(1999, 1, 19), [2, 2, 2]),
                    ("past_month", date(1999, 2, 10), [2, 2]),
                    ("coming_month", date(1998, 12, 10), [2]),
                )
            ),
            (
                "figures",
                WHOLE_EUROS,
                date(1999, 1, 19),
                _last_year(BAR_FIGURES),
                [["123"], ["50"], [None]],
            ),
            # Kuras spent nothing last year: its bar of 0 prints no figure
            (
                "no_figure_on_0",
                MARK_PAST_A_FIGURE,
                date(1999, 1, 19),
                _last_year(BAR_FIGURES),
                [["113", "50"], ["98", None], [None]],
            ),
            (
                "tooltip",
                WHOLE_EUROS,
                date(1999, 1, 19),
                _last_year(tip_on_the_first_bar(0)),
                [
                    "Maistas",
                    "1999 iki 19 d.: 123€",
                    "1998 iki 19 d.: 50€",
                    "1998, visas mėnuo: 60€",
                ],
            ),
            # no mark drawn, none named
            (
                "tooltip_of_a_row_unmarked",
                MARK_PAST_A_FIGURE,
                date(1999, 1, 19),
                _last_year(tip_on_the_first_bar(1)),
                ["Kuras", "1999 iki 19 d.: 50€", "1998 iki 19 d.: 0€"],
            ),
            (
                "marked_rows",
                MARK_PAST_A_FIGURE,
                date(1999, 1, 19),
                _last_year("return c.get('whole-month').points.map(p => p.category);"),
                ["Maistas"],
            ),
        ]
    )
    def test_the_last_year_chart_draws_its_rows(self, _, spent, today, read, expected):
        _spend_on(spent)

        self._open_last_year(today)

        assert read(self) == expected

    def _open_last_year(self, today: date):
        """January 1999's Planas on `today`, once the Last year chart has drawn."""
        with time_machine.travel(today):
            self._open_planas(LAST_YEAR_CHART, 1280)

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
        # a bar or a line grows into place: the chart is read once it has drawn
        self.wait_for_chart(
            chart, "return c.series.every(series => series.finishedAnimating);"
        )

    def _read_plan(self, read: str):
        """`read` runs on `chart`, the Plan chart."""
        return self.read_chart(PLAN_CHART, "const chart = c;" + read)

    def _plan_element(self, read: str):
        """The element `read` returns, run on `chart`, the Plan chart."""
        return self.chart_element(PLAN_CHART, "const chart = c;" + read)

    # 26 spent on the 2nd; the 26th, 10 planned a day, ends 5 lower. Days labelled
    # each from 768 px, each third below (Q333, Q355); months as A4, A5 draw them
    @parameterized.expand(
        [
            (
                "figures",
                {"today": THE_26TH, "day_plan": 1000},
                FREE_MONEY_FIGURE_TEXTS,
                [[26, "-26€"], [31, "-31€"]],
            ),
            (
                "tooltip",
                {"today": THE_26TH, "day_plan": 1000},
                FREE_MONEY_TOOLTIP_ON_THE_3RD,
                ["3", "Faktas: -26€", "Planas: -30€"],
            ),
            (
                "today_chip",
                {"today": THE_26TH, "day_plan": 1000},
                "return c.xAxis[0].plotLinesAndBands[0].label.element.textContent;",
                "Šiandien",
            ),
            # the projection is no point the tooltip names
            (
                "projection_untracked",
                {"today": THE_26TH, "day_plan": 1000},
                "return c.series.map(s => Boolean(s.tracker));",
                [True, True, False],
            ),
            (
                "whole_euro_figures",
                {"today": date(1999, 1, 3), "day_plan": 1033},
                FREE_MONEY_FIGURE_TEXTS,
                [[3, "-26€"], [31, "-269€"]],
            ),
            (
                "whole_euro_tooltip",
                {"today": date(1999, 1, 3), "day_plan": 1033},
                FREE_MONEY_TOOLTIP_ON_THE_3RD,
                ["3", "Faktas: -26€", "Planas: -31€"],
            ),
            ("days_wide", {}, SHOWN_DAYS, [str(day) for day in range(1, 32)]),
            (
                "days_phone",
                {"width": 360},
                SHOWN_DAYS,
                [str(day) for day in range(1, 32, 3)],
            ),
            *(
                (
                    f"month_{name}",
                    {"spent": 0, "today": today, "day_plan": day_plan},
                    POINTS_AND_RULES,
                    expected,
                )
                for name, today, day_plan, expected in (
                    ("today", date(1999, 1, 26), 1000, [[26, 31, 2], 1]),
                    ("past", date(1999, 2, 10), 1000, [[31, 31], 0]),
                    ("coming", date(1998, 12, 10), 1000, [[0, 31], 0]),
                    ("no_plans_at_all", date(1999, 2, 10), 0, [[31, 31], 0]),
                )
            ),
        ]
    )
    def test_the_free_money_chart_draws_its_month(self, _, opened, read, expected):
        self._open_free_money(**opened)

        assert self.read_chart(FREE_MONEY_CHART, read) == expected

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

        # a rule off its axis keeps its element but draws no path
        assert self.read_chart(
            FREE_MONEY_CHART,
            f"const rule = {_zero_part('value')};"
            f" return [c.series.every(s => s.points.every(p => {side})),"
            " c.yAxis[0].min <= 0, c.yAxis[0].max >= 0,"
            " !!rule?.svgElem?.element.getAttribute('d')];",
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


# the table opens by Viso; January's header is then unsorted
JANUARY_HEADER = ".month-table thead tr:last-child > th:nth-child(2) > .sort-th"


def _three_expenses_of(title: str):
    """A type's: by Viso Zeta, Gama, Beta; by name Beta, Gama, Zeta; by March Gama,
    Beta, Zeta."""
    expense_type = ExpenseTypeFactory(title=title)
    for name, month, price in (("Zeta", 1, 9), ("Gama", 3, 5), ("Beta", 3, 2)):
        ExpenseFactory(
            date=date(1999, month, 1),
            price=price,
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(title=name, parent=expense_type),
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
class BookkeepingMonthDetailedAndSummary(_Webtest):
    def _printed_figures(self, container: str) -> list[list[str]]:
        """Each series' data labels a reader sees."""
        return self.read_chart(
            container,
            "return c.series.map(s => s.points.filter(p => p.dataLabel"
            " && p.dataLabel.visibility !== 'hidden')"
            ".map(p => p.dataLabel.element.textContent));",
        )

    def _open_detailed(self):
        """Detailed, an income added."""
        IncomeFactory()
        self.open_at(reverse("bookkeeping:detailed"), 1280)

    # an unsorted header's arrow, hidden as loaded, shows on hover or Tab
    @parameterized.expand(
        [
            ("hovered", _hovering(JANUARY_HEADER)),
            ("tabbed", _tab_to(JANUARY_HEADER)),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_a_sort_headers_arrow_shows_on_hover_or_tab(self, _, act):
        self._open_detailed()
        arrow = (
            "(header) => getComputedStyle("
            "document.querySelector(header), '::before').visibility"
        )
        shown = [self.page.evaluate(arrow, JANUARY_HEADER)]
        act(self)
        shown.append(self.page.evaluate(arrow, JANUARY_HEADER))

        assert shown == ["hidden", "visible"]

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

    # a save's reload asks for each Type table at the order it shows, a new one's at the
    # Tab's
    @time_machine.travel("1999-06-15")
    def test_a_saves_reload_keeps_each_expense_panels_order(self):
        for title in ("Maistas", "Namai", "Sportas"):
            _three_expenses_of(title)
        self.open_at(f"{reverse('bookkeeping:detailed_expenses')}?order=3", 1500)

        self.page.locator("#detailed-maistas-table-pick-total_col").click()
        self.wait_until_idle()
        self.page.locator("#detailed-sportas-table-sort-title").click()
        self.wait_until_idle()
        _three_expenses_of("Vaikas")
        self.reload_the_tab()
        # the listener the first reload drew
        self.reload_the_tab()

        assert self.page.evaluate(
            "() => Object.fromEntries("
            "[...document.querySelectorAll('.sorted-table')].map(table => [table.id,"
            " [...table.querySelectorAll('tbody tr')]"
            "  .map(tr => tr.children[0].textContent)]))"
        ) == {
            "detailed-maistas-table": ["Zeta", "Gama", "Beta"],
            "detailed-namai-table": ["Gama", "Beta", "Zeta"],
            "detailed-sportas-table": ["Beta", "Gama", "Zeta"],
            "detailed-vaikas-table": ["Gama", "Beta", "Zeta"],
        }

    # Q375: htmx gives focus back by id, so a keyboard sort stays on its control (no
    # pinned head's copy to strip: Detailed pins no table, unlike expenses' types tab)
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

        assert self.page.evaluate("() => document.activeElement.id") == part[1:]

    # the load draws the Spans again, and the focus stays on the one pressed
    @time_machine.travel("1999-06-15")
    def test_a_keyed_span_keeps_the_focus(self):
        _summary_years()
        self.open(reverse("bookkeeping:summary"))
        _tab_to("#summary-spans .span-item:nth-child(2)")(self)
        self.page.keyboard.press("Enter")
        self.wait_until_idle()

        assert self.page.evaluate("() => document.activeElement.textContent") == (
            "10 metų"
        )

    # the last Span clicked wins: Visi metai's twelve years are drawn, and the late
    # answer to 10 metų, clicked before it, is not drawn over them
    @time_machine.travel("1999-06-15")
    def test_the_last_span_clicked_is_the_span_drawn(self):
        _summary_years()
        drawn = (
            "() => document.querySelector("
            "'#summary-subnav .span-item[aria-current]')?.textContent === 'Visi metai'"
        )
        self.open(reverse("bookkeeping:summary"))
        self.click_tab("balance")
        self.race(
            "/summary/balance/10/",
            lambda: self.page.locator(".span-item", has_text="10").click(),
            lambda: self.page.locator(".span-item", has_text="Visi").click(),
            drawn,
        )

        assert [
            self.page.url.removeprefix(self.live_server_url),
            self.page.locator(
                "#summary-subnav .span-item[aria-current]"
            ).text_content(),
            self.read_chart(
                "chart-balance-container", "return c.xAxis[0].categories.length;"
            ),
        ] == ["/summary/balance/all/", "Visi metai", 12]

    # each series' euros and figures (averages 1999's: 2000 is Coming; Likutis all but
    # an even year's; a share where earned), then a year's tooltip lines
    @parameterized.expand(
        [
            (
                "monthly_incomes",
                _monthly_incomes,
                "chart-incomes-container",
                SUMMARY_FIGURES,
                [
                    ["Atlyginimas", [100, 120, None], ["0,1k"]],
                    ["Visos pajamos", [200, 180, None], ["0,2k"]],
                ],
            ),
            (
                "expenses_in_one_year",
                _incomes_and_expenses([(1999, 50000)]),
                "chart-balance-container",
                SUMMARY_FIGURES,
                [
                    ["Pajamos", [1000, 2000], []],
                    ["Išlaidos", [0, 500], []],
                    ["Likutis", [1000, 1500], ["1,0k", "1,5k"]],
                ],
            ),
            (
                "expenses_in_a_year_without_incomes",
                _incomes_and_expenses([(1997, 30000), (1998, 40000), (1999, 50000)]),
                "chart-balance-container",
                SUMMARY_FIGURES,
                [
                    ["Pajamos", [0, 1000, 2000], []],
                    ["Išlaidos", [300, 400, 500], []],
                    ["Likutis", [-300, 600, 1500], ["-0,3k", "0,6k", "1,5k"]],
                ],
            ),
            (
                "an_even_year",
                _incomes_and_expenses([(1998, 100000), (1999, 50000)]),
                "chart-balance-container",
                SUMMARY_FIGURES,
                [
                    ["Pajamos", [1000, 2000], []],
                    ["Išlaidos", [1000, 500], []],
                    ["Likutis", [0, 1500], ["1,5k"]],
                ],
            ),
            (
                "income_types",
                _income_types,
                "chart-incomes-types-container",
                SUMMARY_FIGURES,
                [
                    ["Alga", [900, 800, 0], ["90,0%", "80,0%"]],
                    ["Kita", [100, 200, 300], []],
                ],
            ),
            # Q39: incomes alone, savings alone, neither; B32: a share where both
            (
                "saved",
                _saved_years,
                "chart-saved-container",
                SUMMARY_FIGURES,
                [
                    ["Pajamos", [0, 1000, 2000, 0], []],
                    ["Taupymas", [0, 0, 500, 300], ["25%"]],
                ],
            ),
            # A2, A9: a bar as high as its Value, a loss year's fill stopped at it and
            # the money gone above; the Value printed over each bar
            (
                "funds",
                _funds_years,
                FUNDS_CHART,
                SUMMARY_FIGURES,
                [
                    ["Investuota", [1000, 1300, 1300], []],
                    ["Pelnas", [200, 0, 0], []],
                    ["Nuostolis", [0, 200, 200], ["1,2k", "1,3k", "1,3k"]],
                ],
            ),
            # A8: the tooltip opens over the invested fill and over the loss
            (
                "tooltip_funds_fill",
                _funds_years,
                FUNDS_SUM_CHART,
                tooltip_on_mark("invested", 0) + " return tip;",
                ["1997", "Vertė: 1.200€", "Investuota: 1.000€", "Pelnas: 200€, 20,0%"],
            ),
            (
                "tooltip_funds_loss",
                _funds_years,
                FUNDS_SUM_CHART,
                tooltip_on_mark("loss", 1) + " return tip;",
                [
                    "1998",
                    "Vertė: 1.500€",
                    "Investuota: 1.700€",
                    "Nuostolis: -200€, -11,8%",
                ],
            ),
            # a loss that reads 0 has no sign
            (
                "tooltip_funds_a_loss_that_reads_0",
                _a_fund_down_30_cents,
                FUNDS_SUM_CHART,
                tooltip_on_mark("invested", 0) + " return tip[3];",
                "Nuostolis: 0€, 0,0%",
            ),
            (
                "tooltip_balance",
                _incomes_and_expenses([(1999, 50000)]),
                "chart-balance-container",
                tooltip_at(1) + " return tip;",
                ["1999", "Pajamos: 2.000€", "Išlaidos: 500€", "Likutis: 1.500€"],
            ),
            (
                "tooltip_monthly_incomes",
                _monthly_incomes,
                "chart-incomes-container",
                tooltip_at(1) + " return tip;",
                ["1999", "Atlyginimas: 120€", "Visos pajamos: 180€"],
            ),
            (
                "tooltip_income_types",
                _income_types,
                "chart-incomes-types-container",
                tooltip_at(1) + " return tip;",
                ["1998", "Alga: 80,0%, 800€", "Kita: 20,0%, 200€"],
            ),
            (
                "income_types_at_a_half",
                _half_shares,
                "chart-incomes-types-container",
                SUMMARY_FIGURES,
                [["Alga", [74.21], ["51,3%"]], ["Kita", [70.59], []]],
            ),
            (
                "tooltip_income_types_at_a_half",
                _half_shares,
                "chart-incomes-types-container",
                tooltip_at(0) + " return tip;",
                ["1999", "Alga: 51,3%, 74€", "Kita: 48,8%, 71€"],
            ),
            # a hidden type leaves the others' whole
            (
                "tooltip_income_types_one_hidden",
                _half_shares,
                "chart-incomes-types-container",
                "c.series[0].setVisible(false);"
                " c.tooltip.refresh([c.series[1].points[0]]);"
                f"{TIP_LINES} return tip;",
                ["1999", "Kita: 100,0%, 71€"],
            ),
            (
                "income_types_one_hidden",
                _half_shares,
                "chart-incomes-types-container",
                "c.series[1].setVisible(false);"
                " return c.series[0].points[0].dataLabel.text.textStr;",
                "100,0%",
            ),
            (
                "tooltip_saved",
                _saved_years,
                "chart-saved-container",
                tooltip_at(2) + " return tip;",
                ["1998", "Pajamos: 2.000€", "Taupymas: 500€", "Dalis: 25,0%"],
            ),
            (
                "tooltip_saved_savings_hidden",
                _saved_years,
                "chart-saved-container",
                "c.series[1].setVisible(false);"
                " c.tooltip.refresh([c.series[0].points[2]]);"
                f"{TIP_LINES} return tip;",
                ["1998", "Pajamos: 2.000€"],
            ),
            (
                "tooltip_saved_no_incomes",
                _saved_years,
                "chart-saved-container",
                tooltip_at(3) + " return tip;",
                ["1999", "Pajamos: 0€", "Taupymas: 300€"],
            ),
            # Q25.1: one pane, the money axis
            (
                "saved_axes",
                _saved_years,
                "chart-saved-container",
                "return c.yAxis.map(axis => axis.options.title.text);",
                ["€ per metus"],
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_the_summary_draws_each_years_figures_and_tooltips(
        self, _, seed, container, read, expected
    ):
        seed()
        self.open(f"{SUMMARY_TAB_PATHS[container]}5/")

        assert self.read_chart(container, read) == expected

    # a figure shows while its mark holds it, on each redraw: Likutis' from 30 px a
    # year (PH-4), shares none wider than a bar (Q05.9), each no taller (Q05.21)
    @parameterized.expand(
        [
            (
                "likutis_crowded",
                _summary_years,
                360,
                "chart-balance-container",
                _as_opened,
                [[], [], []],
            ),
            (
                "saved_shares_crowded",
                _savings_each_year,
                360,
                "chart-saved-container",
                _as_opened,
                [[], []],
            ),
            (
                "shares_wider_than_bars",
                _summary_years,
                360,
                "chart-incomes-types-container",
                _as_opened,
                [[]],
            ),
            # at 560 px 1999's 9,1 % fits its 33 px bar, 1994-1998's 100,0 % does not
            (
                "one_share_wider_than_its_bar",
                _one_narrow_share,
                560,
                "chart-incomes-types-container",
                _as_opened,
                [[], [], [], []],
            ),
            (
                "a_share_taller_than_its_bar",
                _a_short_bar,
                1500,
                "chart-incomes-types-container",
                _as_opened,
                [["90,0%", "80,0%"], []],
            ),
            (
                "a_share_taller_than_its_bar_after_a_toggle",
                _a_short_bar,
                1500,
                "chart-incomes-types-container",
                _toggle_the_second_series,
                [["90,0%", "80,0%"], []],
            ),
            (
                "shares_wider_than_bars_after_narrowing",
                _one_narrow_share,
                1500,
                "chart-incomes-types-container",
                _narrow_to_360,
                [[], [], [], []],
            ),
            (
                "shares_back_after_widening",
                _one_narrow_share,
                360,
                "chart-incomes-types-container",
                _widen_to_1500,
                [
                    ["100,0%", "100,0%", "100,0%", "100,0%", "100,0%", "9,1%"],
                    [],
                    [],
                    [],
                ],
            ),
            (
                "likutis_crowded_after_narrowing",
                _summary_years,
                1500,
                "chart-balance-container",
                _narrow_to_360,
                [[], [], []],
            ),
            # each year's net is 1.000,00 + year less 500,00 + year
            (
                "likutis_back_after_widening",
                _summary_years,
                360,
                "chart-balance-container",
                _widen_to_1500,
                [[], [], ["0,5k"] * 12],
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_the_summary_prints_no_figure_its_mark_cannot_hold(
        self, _, seed, width, container, redraw, printed
    ):
        seed()
        self.open_at(f"{SUMMARY_TAB_PATHS[container]}all/", width)
        redraw(self, container)

        assert self._printed_figures(container) == printed


PICKER_BOX = "#expense-picker input[value='{}']"
RESULT_COLUMNS = (
    "() => [...(document.querySelector('#expense-results thead')?.querySelectorAll('th')"
    " ?? [])].map(th => th.textContent.trim()).slice(1, -1)"
)
TICKED = (
    "() => [...document.querySelectorAll('#expense-picker .picker__box:checked')]"
    ".map(box => box.nextElementSibling.dataset.title)"
)
RESULTS_REDRAWN = (
    "() => !!document.querySelector('#expense-results thead:not([data-old])')"
)
SEARCH = "#expense-picker-search"
SHOWN_ROWS = (
    "() => [...document.querySelectorAll('#expense-picker [data-title]')]"
    ".filter(row => row.checkVisibility()).map(row => row.dataset.title)"
)


PICKER_OPEN = "document.querySelector('details.picker').open"


def _sorts(table: str, key: str):
    return lambda test: test.page.locator(f"#detailed-{table}-table-sort-{key}").click()


def _lists(table: str, month: str):
    return lambda test: test.page.select_option(
        f"#detailed-{table}-table-months", month
    )


# a step in the history loads the page again
def _goes_back(test):
    with test.page.expect_event("load"):
        test.page.go_back(wait_until="commit")


def _refreshes(test):
    test.page.reload()


def _opens_tab(name: str):
    return lambda test: test.click_tab(name)


def _saves_an_expense_of(title: str):
    def act(test):
        _three_expenses_of(title)
        test.send_reload()

    return act


def _deletes_a_types_expenses_then_adds_one(test):
    Expense.objects.filter(expense_type__title="Namai").delete()
    test.reload_the_tab()
    _three_expenses_of("Namai")
    test.reload_the_tab()


def _opens_another_tab_and_back_then_saves(test):
    test.click_tab("incomes")
    test.click_tab("expenses")
    _saves_an_expense_of("Vaikas")(test)


def _saves_an_expense_then(act):
    """`act` after a new Type's expenses, which only a Tab asked for later draws."""

    def save_then_act(test):
        _three_expenses_of("Vaikas")
        act(test)

    return save_then_act


def _opens_another_tab_slowly_then_the_open_one(test):
    test.hold_request("/detailed/incomes/", test.page.locator("#tab-incomes").click)
    test.page.locator("#tab-expenses").click()


TWO_SORTS = (_sorts("maistas", "title"), _sorts("namai", "3"))
TWO_SORTED = "/detailed/expenses/?order-maistas=title&order-namai=3"
# (the address, the order of each table drawn)
ADDRESS_AND_ORDERS = """() => [location.pathname + location.search,
    Object.fromEntries([...document.querySelectorAll('th[aria-sort] > .sort-th')]
        .map(header => header.id.match(/^detailed-(.*)-table-sort-(.*)$/).slice(1)))]"""


@pytest.mark.webtest
class BookkeepingDetailedSorts(_Webtest):
    def _open_a_table_of_each_tab(self, tab: str) -> list[str]:
        """The Tab `tab` open; the errors the page throws from then on."""
        IncomeFactory(date=date(1999, 1, 1))
        buy(SavingTypeFactory(), 1, when=date(1999, 1, 1))
        for title in ("Maistas", "Namai"):
            _three_expenses_of(title)
        errors = self.watch_page_errors()
        self.open_at(f"/detailed/{tab}/", 1500)
        return errors

    @parameterized.expand(
        [
            (
                "one_table_refreshed",
                "incomes",
                (_sorts("income", "title"), _refreshes),
                ["/detailed/incomes/?order=title", {"income": "title"}],
            ),
            (
                "month_list_refreshed",
                "savings",
                (_lists("saving", "3"), _refreshes),
                ["/detailed/savings/?order=3", {"saving": "3"}],
            ),
            (
                "two_tables_refreshed",
                "expenses",
                (*TWO_SORTS, _refreshes),
                [TWO_SORTED, {"maistas": "title", "namai": "3"}],
            ),
            (
                "sorted_again",
                "expenses",
                (*TWO_SORTS, _sorts("maistas", "total_col"), _refreshes),
                [
                    "/detailed/expenses/?order-maistas=total_col&order-namai=3",
                    {"maistas": "total_col", "namai": "3"},
                ],
            ),
            (
                "back",
                "expenses",
                (*TWO_SORTS, _goes_back),
                [
                    "/detailed/expenses/?order-maistas=title",
                    {"maistas": "title", "namai": "total_col"},
                ],
            ),
            (
                "back_from_a_sort_pressed_twice",
                "expenses",
                (*[_sorts("maistas", "title")] * 2, _goes_back),
                [
                    "/detailed/expenses/",
                    {"maistas": "total_col", "namai": "total_col"},
                ],
            ),
            (
                "back_to_a_table_never_sorted",
                "incomes",
                (_sorts("income", "title"), _goes_back),
                ["/detailed/incomes/", {"income": "total_col"}],
            ),
            (
                "its_rows_deleted_then_added",
                "expenses",
                (*TWO_SORTS, _deletes_a_types_expenses_then_adds_one),
                [TWO_SORTED, {"maistas": "title", "namai": "3"}],
            ),
            (
                "another_tab_and_back",
                "expenses",
                (*TWO_SORTS, _opens_tab("incomes"), _opens_tab("expenses")),
                [TWO_SORTED, {"maistas": "title", "namai": "3"}],
            ),
            (
                "refreshed_then_another_tab_and_back",
                "incomes",
                (
                    _sorts("income", "title"),
                    _refreshes,
                    _opens_tab("savings"),
                    _opens_tab("incomes"),
                ),
                ["/detailed/incomes/?order=title", {"income": "title"}],
            ),
            (
                "another_tab_never_sorted",
                "incomes",
                (_sorts("income", "title"), _opens_tab("savings")),
                ["/detailed/savings/", {"saving": "total_col"}],
            ),
        ]
    )
    # March is never this month, so the list holds it
    @time_machine.travel("1999-06-15")
    def test_a_sort_stays_in_the_address(self, _, tab, acts, expected):
        errors = self._open_a_table_of_each_tab(tab)

        for act in acts:
            act(self)
            self.wait_until_idle()

        assert (self.page.evaluate(ADDRESS_AND_ORDERS), errors) == (expected, [])

    # `first`'s answer lands after `second`, whose own is drawn unless it waits for
    # `first`'s; a Tab's load that waited is still sent, so a type saved is drawn
    @parameterized.expand(
        [
            (
                "sort_during_a_saves_reload",
                "/detailed/expenses/?",
                _saves_an_expense_of("Vaikas"),
                _sorts("maistas", "title"),
                "[aria-sort] > #detailed-maistas-table-sort-title",
                [
                    "/detailed/expenses/?order-maistas=title",
                    {"maistas": "title", "namai": "total_col", "vaikas": "total_col"},
                ],
            ),
            (
                "saves_reload_during_a_sort",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                _saves_an_expense_of("Vaikas"),
                "#tab_content",
                [
                    "/detailed/expenses/?order-maistas=title",
                    {"maistas": "title", "namai": "total_col", "vaikas": "total_col"},
                ],
            ),
            (
                "second_sort_of_one_table",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                _sorts("maistas", "3"),
                "[aria-sort] > #detailed-maistas-table-sort-3",
                [
                    "/detailed/expenses/?order-maistas=3",
                    {"maistas": "3", "namai": "total_col"},
                ],
            ),
            (
                "sort_of_another_table",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                _sorts("namai", "3"),
                "[aria-sort] > #detailed-namai-table-sort-3",
                [
                    "/detailed/expenses/?order-namai=3&order-maistas=title",
                    {"maistas": "title", "namai": "3"},
                ],
            ),
            (
                "sort_during_the_open_tabs_own_load",
                "/detailed/expenses/",
                lambda test: test.page.locator("#tab-expenses").click(),
                _saves_an_expense_then(_sorts("maistas", "title")),
                "[aria-sort] > #detailed-maistas-table-sort-title",
                [
                    "/detailed/expenses/?order-maistas=title",
                    {"maistas": "title", "namai": "total_col", "vaikas": "total_col"},
                ],
            ),
            (
                "open_tab_during_a_sort",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                _saves_an_expense_then(
                    lambda test: test.page.locator("#tab-expenses").click()
                ),
                "#tab_content",
                [
                    "/detailed/expenses/?order-maistas=title",
                    {"maistas": "title", "namai": "total_col", "vaikas": "total_col"},
                ],
            ),
            (
                "open_tab_over_another_tabs_load_during_a_sort",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                _saves_an_expense_then(_opens_another_tab_slowly_then_the_open_one),
                "#tab_content",
                [
                    "/detailed/expenses/?order-maistas=title",
                    {"maistas": "title", "namai": "total_col", "vaikas": "total_col"},
                ],
            ),
            (
                "second_save_during_a_saves_reload",
                "/detailed/expenses/?",
                _saves_an_expense_of("Vaikas"),
                _saves_an_expense_of("Sportas"),
                "#detailed-sportas-table",
                [
                    "/detailed/expenses/",
                    dict.fromkeys(
                        ("maistas", "namai", "sportas", "vaikas"), "total_col"
                    ),
                ],
            ),
            # the save does not wait for the sort of a table no longer drawn
            (
                "save_during_a_sort_of_a_table_gone",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                _opens_another_tab_and_back_then_saves,
                "#detailed-vaikas-table",
                [
                    "/detailed/expenses/",
                    dict.fromkeys(("maistas", "namai", "vaikas"), "total_col"),
                ],
            ),
            (
                "another_tab_during_a_sort",
                "/detailed/expenses/maistas/",
                _sorts("maistas", "title"),
                lambda test: test.page.locator("#tab-incomes").click(),
                "#detailed-income-table-sort-title",
                ["/detailed/incomes/", {"income": "total_col"}],
            ),
            (
                "sort_during_another_tabs_load",
                "/detailed/incomes/",
                lambda test: test.page.locator("#tab-incomes").click(),
                _sorts("maistas", "title"),
                "[aria-sort] > #detailed-maistas-table-sort-title",
                ["/detailed/incomes/", {"income": "total_col"}],
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_a_late_answer_leaves_what_was_pressed_after_it(
        self, _, held, first, second, drawn, expected
    ):
        errors = self._open_a_table_of_each_tab("expenses")

        self.race(
            held,
            lambda: first(self),
            lambda: second(self),
            f"() => !!document.querySelector('{drawn}')",
        )

        assert (self.page.evaluate(ADDRESS_AND_ORDERS), errors) == (expected, [])

    # the open Tab, asked for before the sort was drawn, would answer with no order
    @time_machine.travel("1999-06-15")
    def test_the_open_tab_answered_after_a_sort_keeps_its_order(self):
        self._open_a_table_of_each_tab("expenses")
        answers = []
        self.page.route(
            "**/detailed/expenses/",
            lambda route: answers.append((route, route.fetch())),
        )
        sort = self.hold_request(
            "/detailed/expenses/maistas/*", lambda: _sorts("maistas", "title")(self)
        )

        self.page.locator("#tab-expenses").click()
        sort.continue_()
        self.page.locator("[aria-sort] > #detailed-maistas-table-sort-title").wait_for()
        for route, response in answers:
            route.fulfill(response=response)
        self.wait_until_idle()

        assert self.page.evaluate(ADDRESS_AND_ORDERS) == [
            "/detailed/expenses/?order-maistas=title",
            {"maistas": "title", "namai": "total_col"},
        ]

    # htmx keeps an old element's attributes on the new one of its id until it settles
    @time_machine.travel("1999-06-15")
    def test_a_sort_settling_as_another_tab_is_drawn_leaves_its_tabs_address(self):
        errors = self._open_a_table_of_each_tab("expenses")
        self.page.evaluate("htmx.config.defaultSettleDelay = 1000")
        sort = self.hold_request(
            "/detailed/expenses/maistas/*", lambda: _sorts("maistas", "title")(self)
        )
        other_tab = self.hold_request(
            "/detailed/incomes/", self.page.locator("#tab-incomes").click
        )
        sort.continue_()
        self.page.locator("[aria-sort] > #detailed-maistas-table-sort-title").wait_for()
        other_tab.continue_()
        self.page.locator("#detailed-income-table-sort-title").wait_for()
        self.wait_until_idle()

        self.click_tab("expenses")
        self.wait_until_idle()

        assert (self.page.evaluate(ADDRESS_AND_ORDERS), errors) == (
            [
                "/detailed/expenses/?order-maistas=title",
                {"maistas": "title", "namai": "total_col"},
            ],
            [],
        )

    # read while the Tab's answer is held, the sort's request ended
    @time_machine.travel("1999-06-15")
    def test_a_tab_stays_marked_as_a_sort_is_drawn_before_it(self):
        self._open_a_table_of_each_tab("expenses")
        marked = []

        def sort_then_read_the_mark():
            _sorts("maistas", "title")(self)
            self.page.locator(
                "[aria-sort] > #detailed-maistas-table-sort-title"
            ).wait_for()
            self.wait_two_frames()
            marked.extend(
                self.page.locator("[role=tab].active").evaluate_all(
                    "tabs => tabs.map(tab => tab.id)"
                )
            )

        self.race(
            "/detailed/incomes/",
            self.page.locator("#tab-incomes").click,
            sort_then_read_the_mark,
            "() => true",
        )

        assert marked == ["tab-incomes"]

    # held as a press during a sort is, it would be sent by the save's reload, which
    # shows no loader
    @time_machine.travel("1999-06-15")
    def test_the_open_tab_pressed_twice_shows_the_loader(self):
        self._open_a_table_of_each_tab("expenses")
        press = self.page.locator("#tab-expenses").click
        first = self.hold_request("/detailed/expenses/", press)

        second = self.hold_request("/detailed/expenses/*", press)
        self.wait_two_frames()
        loading = self.page.locator("#indicator.htmx-request").count()
        for route in (first, second):
            route.continue_()

        assert loading == 1

    @time_machine.travel("1999-06-15")
    def test_a_sort_pressed_once_logged_out_tells_the_login_the_address_left(self):
        self._open_a_table_of_each_tab("expenses")
        _sorts("namai", "3")(self)
        self.wait_until_idle()
        self.page.context.clear_cookies()

        _sorts("maistas", "title")(self)
        self.page.wait_for_url("**/login/**")

        assert self.page.locator("input[name=next]").input_value() == (
            "/detailed/expenses/?order-namai=3"
        )

    def _draw_a_page_without_a_tab(self) -> list[str]:
        """An answer that is no Tab, drawn in its place; the errors the page throws."""
        errors = self._open_a_table_of_each_tab("incomes")
        self.page.route(
            "**/detailed/savings/",
            lambda route: route.fulfill(content_type="text/html", body="<p>-YYY-</p>"),
            times=1,
        )
        self.click_tab("savings")
        return errors

    @time_machine.travel("1999-06-15")
    def test_a_page_without_a_tab_drawn_into_the_tab_throws_nothing(self):
        errors = self._draw_a_page_without_a_tab()

        assert (self.page.locator("#tab_content > p").is_visible(), errors) == (
            True,
            [],
        )

    @time_machine.travel("1999-06-15")
    def test_the_last_tab_pressed_on_a_page_without_one_is_drawn(self):
        errors = self._draw_a_page_without_a_tab()

        self.race(
            "/detailed/incomes/",
            self.page.locator("#tab-incomes").click,
            self.page.locator("#tab-expenses").click,
            "() => !!document.querySelector('#detailed-maistas-table')",
        )

        assert (self.page.evaluate(ADDRESS_AND_ORDERS), errors) == (
            [
                "/detailed/expenses/",
                {"maistas": "total_col", "namai": "total_col"},
            ],
            [],
        )


def _untick(test, items, title):
    test.page.locator(PICKER_BOX.format(items[title])).uncheck()
    test.wait_until_idle()


def _untick_every_box(test, items, title):
    for each in items:
        _untick(test, items, each)


def _untick_by_chip(test, items, title):
    test.page.locator("#expense-results .chip", has_text=title).click()
    test.wait_until_idle()


def _back(test, items, title):
    _untick(test, items, title)
    test.page.go_back()
    test.wait_until_idle()


def _reloaded(test, items, title):
    _untick(test, items, title)
    test.reload_the_tab()


def _resized_to(width: int):
    return lambda test: test.page.set_viewport_size({"width": width, "height": 900})


def _press_the_picker(test):
    test.page.locator(".picker__head").focus()
    test.page.keyboard.press("Enter")


def _drawn_and_url(test):
    """The table's columns, the titles of the boxes ticked, and the url."""
    return (
        test.page.evaluate(RESULT_COLUMNS),
        test.page.evaluate(TICKED),
        test.page.url.removeprefix(test.live_server_url),
    )


@pytest.mark.webtest
class BookkeepingSummaryExpenses(_Webtest):
    def _open(self):
        items = _picked_items()
        self.open(reverse("bookkeeping:summary"))
        self.click_tab("expenses")
        return items

    # A8: a tick, a chip's ×, Back, a save's reload and the last box unticked (nothing
    # ticked, not the six biggest) each draw the results of the selection the URL holds
    @parameterized.expand(
        [
            (
                "tick",
                _untick,
                ["Duona", "Žaislai"],
                "?types={Duona}&types={Žaislai}",
            ),
            (
                "chip",
                _untick_by_chip,
                ["Duona", "Žaislai"],
                "?types={Duona}&types={Žaislai}",
            ),
            ("back", _back, ["Duona", "Kava", "Žaislai"], ""),
            (
                "reload",
                _reloaded,
                ["Duona", "Žaislai"],
                "?types={Duona}&types={Žaislai}",
            ),
            ("every_box", _untick_every_box, [], "?types="),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_an_act_draws_the_results_of_the_selection_in_the_url(
        self, _, act, columns, query
    ):
        items = self._open()
        act(self, items, "Kava")

        assert _drawn_and_url(self) == (
            columns,
            columns,
            "/summary/expenses/5/" + query.format(**items),
        )

    # A8: the search box and its text stand outside what a tick swaps
    @time_machine.travel("1999-06-15")
    def test_a_tick_keeps_the_search_text(self):
        items = self._open()
        self.page.locator(SEARCH).fill("du")
        _untick(self, items, "Duona")

        assert (
            self.page.locator(SEARCH).input_value(),
            self.page.evaluate(RESULT_COLUMNS),
        ) == ("du", ["Kava", "Žaislai"])

    # A9: two ticks in a row draw the second's results, whichever answer lands last
    @time_machine.travel("1999-06-15")
    def test_the_last_tick_is_the_selection_drawn(self):
        items = self._open()
        self.race(
            f"types={items['Duona']}&",
            lambda: self.page.locator(PICKER_BOX.format(items["Kava"])).uncheck(),
            lambda: self.page.locator(PICKER_BOX.format(items["Duona"])).uncheck(),
            RESULTS_REDRAWN,
        )

        assert _drawn_and_url(self) == (
            ["Žaislai"],
            ["Žaislai"],
            f"/summary/expenses/5/?types={items['Žaislai']}",
        )

    # a tick cancels the save's reload and redraws the results alone
    @time_machine.travel("1999-06-15")
    def test_a_tick_over_a_saves_reload_leaves_the_saved_total(self):
        items = self._open()
        ExpenseFactory(
            date=date(1999, 1, 1),
            expense_type=ExpenseType.objects.get(pk=items["Duona"]),
            expense_name=ExpenseName.objects.get(title="Batonas"),
            price=5000,
        )

        self.race(
            "/summary/expenses/5/",
            self.send_reload,
            lambda: self.page.locator(PICKER_BOX.format(items["Kava"])).uncheck(),
            RESULTS_REDRAWN,
        )

        assert (
            self.page.locator("#expense-picker .picker__total").all_text_contents(),
            self.page.evaluate(TICKED),
        ) == (["350", "200", "100"], ["Duona", "Žaislai"])

    # a tick cancels a clicked Tab's load: Išlaidos stays the one marked open, and is
    # not asked for whole, which would empty its search box
    @time_machine.travel("1999-06-15")
    def test_a_tab_whose_load_a_tick_cancels_is_not_marked_open(self):
        items = self._open()
        self.page.evaluate(
            "() => document.querySelector('#expense-picker').dataset.kept = ''"
        )
        self.race(
            "/summary/funds/5/",
            lambda: self.page.locator("#tab-funds").click(),
            lambda: self.page.locator(PICKER_BOX.format(items["Duona"])).uncheck(),
            RESULTS_REDRAWN,
        )

        assert self.page.evaluate(
            "() => [[...document.querySelectorAll('[role=tab].active')]"
            ".map(tab => tab.id),"
            " document.querySelector('#tab_content').getAttribute('aria-labelledby'),"
            " document.querySelectorAll('#expense-picker[data-kept]').length]"
        ) == [["tab-expenses"], "tab-expenses", 1]

    # from 992 px the Picker stands open whatever is pressed; under it, it folds
    @parameterized.expand(
        [
            ("widened", 991, _resized_to(992), (False, True)),
            ("narrowed", 992, _resized_to(991), (True, False)),
            ("pressed_narrow", 991, _press_the_picker, (False, True)),
            ("pressed_wide", 992, _press_the_picker, (True, True)),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_the_picker_folds_on_a_narrow_window_alone(self, _, width, act, opened):
        self.page.set_viewport_size({"width": width, "height": 900})
        self._open()
        before = self.page.evaluate(PICKER_OPEN)
        act(self)
        self.wait_two_frames()

        assert (before, self.page.evaluate(PICKER_OPEN)) == opened

    # A10, Q22: the search folds case and accents; a name's match keeps its type's row,
    # a type's match keeps all its names
    @parameterized.expand(
        [
            ("folded", "zaislai", ["Žaislai", "Lėlės"]),
            ("a_name", "pupel", ["Kava", "Pupelės"]),
            ("a_type", "KAVA", ["Kava", "Malta", "Pupelės"]),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_the_search_shows_the_rows_it_matches(self, _, query, shown):
        self._open()
        self.page.locator(SEARCH).fill(query)
        self.wait_two_frames()

        assert self.page.evaluate(SHOWN_ROWS) == shown

    # A1: each tick redraws a Small chart per chosen item, once, keeps none it took out
    # (`live`), and a second swap throws nothing
    @parameterized.expand(
        [
            ("one_tick", ["Kava"], {"roots": 2, "live": 2, "draws": 2, "errors": []}),
            (
                "two_ticks",
                ["Kava", "Duona"],
                {"roots": 1, "live": 1, "draws": 3, "errors": []},
            ),
            # the last box unticked draws the notice, no data to draw from
            (
                "every_box",
                ["Kava", "Duona", "Žaislai"],
                {"roots": 0, "live": 0, "draws": 3, "errors": []},
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_each_tick_draws_a_small_chart_per_chosen_item(self, _, unticked, drawn):
        items = self._open()
        self.page.evaluate(
            "() => {" + CATCH_ERRORS + " window.draws = 0;"
            " Highcharts.addEvent(Highcharts.Chart, 'load', () => window.draws++); }"
        )
        for title in unticked:
            _untick(self, items, title)

        assert (
            self.page.evaluate(
                f"() => ({{roots: document.querySelectorAll('{SMALL_CHART_ROOTS}')"
                ".length, live: Highcharts.charts.filter(c => c).length,"
                " draws: window.draws, errors: window.errors})"
            )
            == drawn
        )

    # A3, Q36: totals and figures by `paperMoney`, tooltips by `paperEuros`, one y top
    # (2026: Duona 300,00, Kava 200,00, Žaislai 100,00; Arbata nothing, Q37's flat)
    @parameterized.expand(
        [
            ("totals", SMALL_CHART_TOTAL, ["0", "0,3k", "0,2k", "0,1k"]),
            ("figures", SMALL_CHART_FIGURES, [[], ["0,3k"], ["0,2k"], ["0,1k"]]),
            ("y_tops", "return c.yAxis[0].max;", [300] * 4),
            (
                "tooltips",
                tooltip_at(4) + " return tip;",
                [
                    ["2026", "0€"],
                    ["2026", "300€"],
                    ["2026", "200€"],
                    ["2026", "100€"],
                ],
            ),
        ]
    )
    @time_machine.travel("2026-06-15")
    def test_each_small_chart_prints_its_figures_on_one_y_top(self, _, read, expected):
        items = _picked_items() | {"Arbata": ExpenseTypeFactory(title="Arbata").pk}
        query = "&".join(f"types={pk}" for pk in items.values())
        self.open(f"/summary/expenses/5/?{query}")

        assert [
            self.read_chart(f"chart-small-{items[title]}-container", read)
            for title in ("Arbata", "Duona", "Kava", "Žaislai")
        ] == expected

    # A3, PH-4: years labelled as the plot allows, the running year always, figures
    # where a year has 30 px, again on a resize; A4: no third render drops figures
    @parameterized.expand(
        [
            ("years", 360, SMALL_CHART_YEARS, [*range(2018, 2027, 2)]),
            ("years_widened", 560, SMALL_CHART_YEARS, [*range(2017, 2027)]),
            ("figures", 360, SMALL_CHART_FIGURES, []),
            ("figures_widened", 560, SMALL_CHART_FIGURES, ["0,1k"] * 10),
            (
                "renders",
                360,
                "let renders = 0; const off = Highcharts.addEvent("
                "Highcharts.Chart, 'render', () => renders++);"
                " drawSummaryExpenses(); off(); return renders;",
                2,
            ),
        ]
    )
    @time_machine.travel("2026-06-15")
    def test_a_small_chart_makes_only_the_labels_that_fit(
        self, _, width, read, expected
    ):
        bread = ExpenseTypeFactory(title="Duona")
        for year in range(2017, 2027):
            ExpenseFactory(
                date=date(year, 1, 1),
                expense_type=bread,
                expense_name=ExpenseNameFactory(parent=bread),
                price=10000,
            )
        self.open_at(f"/summary/expenses/10/?types={bread.pk}", 360)
        self.page.set_viewport_size({"width": width, "height": 900})
        self.wait_for_charts_to_fit()

        assert self.read_chart(f"chart-small-{bread.pk}-container", read) == expected

    # A3b: an item whose one expense in the Span is 0 draws its zero line, no error
    @time_machine.travel("2026-06-15")
    def test_a_small_chart_of_nothing_spent_draws_its_zero_line(self):
        nothing = ExpenseTypeFactory(title="Arbata")
        ExpenseFactory(
            date=date(2026, 1, 1),
            expense_type=nothing,
            expense_name=ExpenseNameFactory(parent=nothing),
            price=0,
        )
        errors = self.watch_page_errors()
        self.open(f"/summary/expenses/5/?types={nothing.pk}")

        container = f"chart-small-{nothing.pk}-container"

        assert (
            self.y_axis_labels(container),
            self.read_chart(
                container,
                f"return !!{_zero_part('value')}?.svgElem?.element.getAttribute('d');",
            ),
            errors,
        ) == (["0"], True, [])
