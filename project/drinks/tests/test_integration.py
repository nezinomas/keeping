from datetime import date

import pytest
from parameterized import parameterized

from ...core.tests.browser import TOOLTIP_ON_THE_FIRST, TOOLTIP_SPAN, Browser
from .factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db

HEAVY_DAY = "Rizikingo vartojimo diena: > 6 Std Av"
# a day's label: its date, its quantity in bottles (1 Std Av of beer) and the days
# since the drink before
DAY_LABEL = ["1999-01-01", "Kiekis: 0.4", "Tarpas: 0d."]
# a `read_chart` script's start: the tooltip opened on the first day, its text `t`
TOOLTIP_HEAD = f"{TOOLTIP_ON_THE_FIRST} const t = {TOOLTIP_SPAN};"


# what `_rule_labels` reads where no chart is drawn, apart from a chart with no labels
NO_CHART_DRAWN = "no chart drawn"


def _rule_labels(page, scope, read):
    """`read`, a JS function of a label's span, for each chart rule label in scope;
    NO_CHART_DRAWN when scope holds no drawn chart."""
    return page.evaluate(
        "(scope) => document.querySelector(scope + ' .highcharts-container')"
        "  ? [...document.querySelectorAll("
        f"    scope + ' .highcharts-plot-line-label span')].map({read})"
        f"  : '{NO_CHART_DRAWN}'",
        scope,
    )


@pytest.mark.webtest
class DrinksQuickAdd(Browser):
    def test_more_button_opens_the_modal_without_replacing_it(self):
        # htmx.ajax() has no source element, so it reads its swap off the target:
        # an "outer" swap replaces #mainModal and the Alpine scope every modal reads
        self.open("/drinks/")

        self.page.locator(".quick-add__pill").click()
        self.page.locator(".quick-add__sheet form > button[type=button]").click()
        self.wait_until_idle()

        assert self.page.evaluate(
            "() => [document.querySelectorAll('#mainModal').length,"
            " document.querySelectorAll('#mainModal .modal-form').length]"
        ) == [1, 1]


@pytest.mark.webtest
class DrinksChartRuleLabel(Browser):
    @parameterized.expand(
        [
            ("habits", "#tab_content", 1280, [HEAVY_DAY, HEAVY_DAY]),
            ("habits", "#tab_content", 360, ["> 6 Std Av", "> 6 Std Av"]),
            ("risk", "#chart-heavy-container", 1280, ["Mažos rizikos riba: 3"]),
            ("risk", "#chart-heavy-container", 360, ["3"]),
        ]
    )
    def test_heavy_day_label_reads_at_each_width(self, tab, scope, width, texts):
        # three heavy days in a month, or the Risk chart's axis stops below its rule
        for day in (1, 2, 3):
            DrinkFactory(date=date(1999, 1, day), stdav=8)
        self.open_at("/drinks/", width)
        self.click_tab(tab)

        labels = _rule_labels(self.page, scope, "s => s.textContent")
        assert labels == texts

    def test_each_risk_rule_is_labelled_in_its_state(self):
        # a week past the high-risk threshold, or Highcharts drops both rules off
        # the axis
        DrinkFactory(stdav=30)
        self.open("/drinks/")
        self.click_tab("risk")

        labels = _rule_labels(
            self.page,
            "#chart-weekly-container",
            "s => [s.textContent.split(':')[0],"
            " [...s.classList].find(c => c.startsWith('chart-rule-label--'))]",
        )

        assert labels == [
            ["Mažos rizikos riba", "chart-rule-label--muted"],
            ["Aukštos rizikos riba", "chart-rule-label--harm"],
        ]


def _as_opened(test):
    """No redraw: History's chart as its tab drew it."""


def _reflowed_to(width: int):
    """The page resized to `width`, once History's chart has redrawn at it."""
    return lambda test: test.reflow_to(width, "chart-summary-container")


@pytest.mark.webtest
class DrinksHistoryDataLabels(Browser):
    # the forecast's hollow bar prints no figure at any width; a resize checks again
    @parameterized.expand(
        [
            (1280, _as_opened, [True, True, False], True),
            (360, _as_opened, [False] * 3, False),
            (1280, _reflowed_to(360), [False] * 3, False),
            (360, _reflowed_to(1280), [True, True, False], True),
        ]
    )
    def test_data_labels_drop_where_a_year_is_too_narrow_for_them(
        self, width, redraw, enabled, drawn
    ):
        # ten years: about 23 px a year at 360, five times that at 1280
        for year in range(1990, 2000):
            DrinkFactory(date=date(year, 1, 1))
        self.open_at("/drinks/", width)
        self.click_tab("history")
        redraw(self)

        shown = self.read_chart(
            "chart-summary-container",
            # a chart its script never drew reads undefined, not a crash
            "return c && [c.series.map(s => s.options.dataLabels.enabled),"
            "  !!c.container.querySelector('.highcharts-data-label')];",
        )
        assert shown == [enabled, drawn]


@pytest.mark.webtest
class DrinksHistoryFewYears(Browser):
    # whole: no page error, every year drawn, the highest figure inside the value axis.
    # Under seven years the edges never settled; at two the last year fell off the axis
    @parameterized.expand([(5, 1500), (5, 360), (2, 1500)])
    def test_a_few_years_draw_whole(self, count, width):
        # History runs from the first drink's year to this one
        years_drunk = list(range(date.today().year - count + 1, date.today().year + 1))
        # the last year drinks the most
        for step, year in enumerate(years_drunk, start=1):
            DrinkFactory(date=date(year, 1, 1), stdav=10 * step)
        errors = self.watch_page_errors()
        self.open_at("/drinks/", width)
        self.click_tab("history")

        drawn = self.read_chart(
            "chart-summary-container",
            "return c && [c.xAxis[0].categories,"
            "  c.yAxis[0].max >= Math.max(...c.series[0].points.map(p => p.y))];",
        )
        assert (errors, drawn) == ([], [years_drunk, True])


@pytest.mark.webtest
class DrinksLimitRule(Browser):
    # 365 Std Av of beer (200 ml) on 1 January: January's 73 000 ml over 31 days lift
    # the Overview's axis over the Limit of 150, and over 1999's 365 days its Avg is 200
    @parameterized.expand(
        [
            ("trends", "#chart-trend-container", 1, False, []),
            ("trends", "#chart-trend-container", 1, True, ["Riba: 150"]),
            ("index", "#chart-overview-container", 365, False, ["Avg: 200"]),
            (
                "index",
                "#chart-overview-container",
                365,
                True,
                ["Riba: 150", "Avg: 200"],
            ),
        ]
    )
    def test_a_chart_draws_its_rules_the_limit_only_with_a_drink_target(
        self, tab, container, stdav, has_target, expected
    ):
        DrinkFactory(date=date(1999, 1, 1), option="beer", stdav=stdav)
        if has_target:
            DrinkTargetFactory(year=1999, quantity=150)
        self.open("/drinks/")
        self.click_tab(tab)

        labels = _rule_labels(self.page, container, "s => s.textContent")
        assert labels == expected


@pytest.mark.webtest
class DrinksRuleRoom(Browser):
    # figures under the rule: the axis ended below it, no rule drawn (Intensity 3),
    # or on it, its label cut (5; a Limit of 150); past it (8; 40), the figure's own end
    @parameterized.expand(
        [
            ("habits", "chart-weekday-container", 1, 3, 8),
            ("habits", "chart-weekday-container", 1, 5, 8),
            ("habits", "chart-weekday-container", 1, 8, 10),
            ("trends", "chart-trend-container", 0, 1, 165),
            # 8000 ml over 30 days, 267, and the axis' 2 % of padding over it
            ("trends", "chart-trend-container", 0, 40, 272.3),
        ]
    )
    def test_an_axis_ends_over_its_rule(self, tab, container, axis, stdav, end):
        DrinkFactory(date=date(1999, 1, 4), option="beer", stdav=stdav)
        DrinkTargetFactory(year=1999, quantity=150)
        self.open("/drinks/")
        self.click_tab(tab)

        drawn = self.read_chart(container, "return c.yAxis[args[0]].max;", axis)
        assert round(drawn, 1) == end


@pytest.mark.webtest
class DrinksChartTooltip(Browser):
    def test_profile_tooltip_heads_with_the_day(self):
        DrinkFactory()
        self.open("/drinks/")
        self.click_tab("habits")

        head = self.read_chart(
            "chart-weekday-container",
            TOOLTIP_HEAD + "return t.innerHTML.split('<br>')[0];",
        )

        assert head == "Pirmadienis"

    @parameterized.expand(
        [
            # the weeks of 4 January, 1 February and 1 March
            (
                "chart-weekly-container",
                [1, 5, 9],
                [[7, "chart-tip--data"], [14, ""], [49, "chart-tip--harm"]],
            ),
            # January, February and March
            (
                "chart-heavy-container",
                [0, 1, 2],
                [[3, "chart-tip--data"], [4, ""], [7, "chart-tip--harm"]],
            ),
        ]
    )
    def test_each_risk_bar_takes_its_bands_tooltip_class(self, chart, bars, expected):
        # 3, 4 and 7 heavy days a month; a week holds one, then two, then seven
        heavy_days = {1: (4, 11, 18), 2: (1, 2, 8, 9), 3: range(1, 8)}
        for month, days in heavy_days.items():
            for day in days:
                DrinkFactory(date=date(1999, month, day), stdav=7)
        self.open("/drinks/")
        self.click_tab("risk")

        drawn = self.read_chart(
            chart,
            "return args[0].map(i => c.series[0].points[i])"
            "  .map(p => [p.y, p.options.tipClass]);",
            bars,
        )
        assert drawn == expected


@pytest.mark.webtest
class DrinksCalendarTooltip(Browser):
    # what holds a day, and what lets it go
    FOCUS = "day.focus();"
    BLUR = " day.blur();"
    HOVER = "day.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));"
    OFF_EVERY_DAY = (
        " label.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));"
        " label.dispatchEvent(new MouseEvent('mousemove', {bubbles: true}));"
    )

    @parameterized.expand(
        [
            ("untouched", "", (False, [])),
            ("focused", FOCUS, (True, DAY_LABEL)),
            ("blurred", FOCUS + BLUR, (False, [])),
            ("hovered", HOVER, (True, DAY_LABEL)),
            # off every day: the month label has no data-label, so a mouseover hides
            # the tooltip and a move over the label keeps it hidden
            ("hovered_off", HOVER + OFF_EVERY_DAY, (False, [])),
        ]
    )
    def test_tooltip_reads_its_day_only_while_the_day_holds_it(self, _, act, expected):
        DrinkFactory(date=date(1999, 1, 1), stdav=1, option="beer")
        self.open("/drinks/")
        day = self.page.locator(".mini i[data-label]:not(.l0)").first

        seen = day.evaluate(
            """day => {
            const tooltip = document.getElementById('heat-tooltip');
            const label = document.querySelector('.heat-card .mlabel');
            // a handler that throws reports to window, not to dispatchEvent
            const errors = [];
            window.addEventListener('error', e => errors.push(e.message));
            """
            + act
            + """
            const visible = tooltip.checkVisibility();
            const lines = [...tooltip.children].map(line => line.textContent);
            return [visible, visible ? lines : [], errors];
            }"""
        )

        assert seen == [*expected, []]

    def test_tooltip_shows_a_label_as_text_not_markup(self):
        DrinkFactory()
        self.open("/drinks/")
        day = self.page.locator(".mini i[data-label]").first

        lines, tags = day.evaluate(
            """day => {
            const tooltip = document.getElementById('heat-tooltip');
            day.dataset.label = '<b>1999-01-05</b>\\n<img src=x>';
            day.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
            return [
                [...tooltip.children].map(line => line.textContent),
                tooltip.querySelectorAll('b, img').length,
            ];
            }"""
        )

        assert (lines, tags) == (["<b>1999-01-05</b>", "<img src=x>"], 0)

    def test_tooltip_follows_its_day_when_the_calendar_scrolls_under_the_mouse(self):
        DrinkFactory(date=date(1999, 1, 1), stdav=1, option="beer")
        # a phone width, so the heat body scrolls sideways; the events are
        # dispatched, so the scroll lands between the mouse's arrival and its move
        self.open_at("/drinks/", 360)
        day = self.page.locator(".mini i[data-label]:not(.l0)").first

        # the move places the tooltip anew: its `left`, which the script sets
        followed = day.evaluate(
            """day => {
            const body = document.querySelector('.heat-body');
            const tooltip = document.getElementById('heat-tooltip');
            day.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
            const before = tooltip.style.left;
            body.scrollLeft = 60;
            day.dispatchEvent(new MouseEvent('mousemove', {bubbles: true}));
            return [
                tooltip.checkVisibility(),
                [...tooltip.children].map(line => line.textContent),
                tooltip.style.left !== before,
            ];
            }"""
        )

        assert followed == [True, DAY_LABEL, True]
