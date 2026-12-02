from datetime import date

import pytest
from parameterized import parameterized

from ...core.tests.browser import Browser
from .factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db

OVERVIEW_CHART = "#chart-overview-container"
BAR_FIGURE = ".highcharts-data-labels.highcharts-column-series text"
HEAVY_DAY = "Rizikingo vartojimo diena: > 6 Std Av"
# a day's label: its date, its quantity in bottles (1 Std Av of beer) and the days
# since the drink before
DAY_LABEL = ["1999-01-01", "Kiekis: 0.4", "Tarpas: 0d."]
# a `read_chart` script's start: the tooltip opened on the first day, its text `t`
TOOLTIP_HEAD = (
    "c.tooltip.refresh(c.series.map(s => s.points[0]));"
    "const t = c.tooltip.container.querySelector('.highcharts-tooltip span');"
)


def _rule_labels(page, scope, read):
    """`read`, a JS function of a label's span, for each chart rule label in scope."""
    return page.evaluate(
        "(scope) => [...document.querySelectorAll("
        f"  scope + ' .highcharts-plot-line-label span')].map({read})",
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
class DrinksChartAxisTitle(Browser):
    @parameterized.expand(
        [
            (f"{role}_{width}", width, read, expected)
            for width in (1280, 360)
            for role, read, expected in (
                ("untracked", "s.letterSpacing", "normal"),
                ("in_sentence_case", "s.textTransform", "none"),
                ("inside_the_chart", "r.top >= c.top && r.right <= c.right", True),
            )
        ]
    )
    def test_axis_title_is_written_as_in_a_sentence_inside_the_chart(
        self, _, width, read, expected
    ):
        chart = f"{OVERVIEW_CHART} .highcharts-root"
        title = f"{OVERVIEW_CHART} .highcharts-yaxis .highcharts-axis-title"
        self.open_at("/drinks/", width)

        found = self.page.evaluate(
            "([title, chart]) => {"
            "const t = document.querySelector(title);"
            "const s = getComputedStyle(t);"
            "const r = t.getBoundingClientRect();"
            "const c = document.querySelector(chart)"
            "  .getBoundingClientRect();"
            f"return {read};}}",
            [title, chart],
        )

        assert found == expected

    def test_axis_title_is_set_at_the_tooltip_s_size(self):
        DrinkFactory()
        self.open("/drinks/")

        title, tooltip = self.read_chart(
            "chart-overview-container",
            TOOLTIP_HEAD + "return [getComputedStyle(c.yAxis[0].axisTitle.element)"
            "  .fontSize, getComputedStyle(t).fontSize];",
        )

        assert title == tooltip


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
    def test_heavy_day_label_fits_inside_its_chart_at_each_width(
        self, tab, scope, width, texts
    ):
        # three heavy days in a month, or the Risk chart's axis stops below its rule
        for day in (1, 2, 3):
            DrinkFactory(date=date(1999, 1, day), stdav=8)
        self.open_at("/drinks/", width)
        self.click_tab(tab)

        labels = _rule_labels(
            self.page,
            scope,
            "s => {"
            "  const r = s.getBoundingClientRect();"
            "  const c = s.closest('.highcharts-container').getBoundingClientRect();"
            "  return [s.textContent, r.left >= c.left && r.right <= c.right];"
            "}",
        )
        assert labels == [[text, True] for text in texts]

    def test_rule_label_wears_its_rule_state(self):
        # a week past the high-risk threshold, or Highcharts drops both rules off the axis
        DrinkFactory(stdav=30)
        self.open("/drinks/")
        self.click_tab("risk")

        labels = _rule_labels(
            self.page,
            "#chart-weekly-container",
            "s => [s.textContent.split(':')[0], getComputedStyle(s).color]",
        )

        assert labels == [
            ["Mažos rizikos riba", self.skin("ink-muted")],
            ["Aukštos rizikos riba", self.skin("harm")],
        ]


@pytest.mark.webtest
class DrinksHistoryDataLabels(Browser):
    # the forecast's hollow bar prints no figure at any width
    @parameterized.expand(
        [(1280, [True, True, False], True), (360, [False] * 3, False)]
    )
    def test_data_labels_drop_where_a_year_is_too_narrow_for_them(
        self, width, enabled, drawn
    ):
        # ten years: about 23 px a year at 360, five times that at 1280
        for year in range(1990, 2000):
            DrinkFactory(date=date(year, 1, 1))
        self.open_at("/drinks/", width)
        self.click_tab("history")

        shown = self.read_chart(
            "chart-summary-container",
            "return [c.series.map(s => s.options.dataLabels.enabled),"
            "  !!c.container.querySelector('.highcharts-data-label')];",
        )
        assert shown == [enabled, drawn]


@pytest.mark.webtest
class DrinksTrendLimitRule(Browser):
    @parameterized.expand(
        [(lambda: None, []), (lambda: DrinkTargetFactory(quantity=150), ["Riba: 150"])]
    )
    def test_limit_rule_is_drawn_only_with_a_drink_target(self, target, expected):
        DrinkFactory()
        target()
        self.open("/drinks/")
        self.click_tab("trends")

        labels = _rule_labels(self.page, "#chart-trend-container", "s => s.textContent")
        assert labels == expected


@pytest.mark.webtest
class DrinksCumulativeWeights(Browser):
    # this year, last year, the Drink Target: each drawn lighter than the one before
    def test_each_cumulative_line_is_lighter_than_the_one_before(self):
        DrinkFactory()
        self.open("/drinks/")
        self.click_tab("trends")

        widths = self.read_chart(
            "chart-cumulative-container",
            "return c.series.map("
            " s => parseFloat(getComputedStyle(s.graph.element).strokeWidth));",
        )

        assert [a > b for a, b in zip(widths, widths[1:])] == [True, True]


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


@pytest.mark.webtest
class DrinksChartTokens(Browser):
    @parameterized.expand(
        [
            ("bar_figure", BAR_FIGURE, "fill", "ink-muted"),
            # with no Limit set, its one zone is the whole area
            ("area_with_no_limit", ".highcharts-zone-area-0", "fill", "data-wash"),
            # the alcohol axis' rule at 0, chart_paper.js' paperZeroRule
            ("rule_at_0", ".highcharts-plot-line", "stroke", "ink"),
        ]
    )
    def test_an_overview_chart_part_wears_its_token(self, _, part, prop, token):
        DrinkFactory()
        self.open("/drinks/")

        painted = self.style_of(f"{OVERVIEW_CHART} {part}", prop)

        assert painted == self.skin(token)

    def _open_the_typical_year_with_a_pooled_range(self):
        """Typical year, two Profile layers: the Pooled range behind, the year in front."""
        DrinkFactory(date=date(1998, 1, 1))
        DrinkFactory()
        self.open("/drinks/")
        self.click_tab("habits")
        # the quick-add bar, fixed at the foot, covers the presets in the test's window
        self.page.evaluate(
            "(selector) => document.querySelector(selector).click()",
            'button[hx-get="/drinks/typical_year/all/"]',
        )
        self.wait_until_idle()

    @parameterized.expand([("fill", "data-faint"), ("stroke", "data-edge")])
    def test_a_back_layer_column_wears_its_data_tokens(self, prop, token):
        self._open_the_typical_year_with_a_pooled_range()

        # the back Profile layer, the Pooled range's, is the chart's first series
        paint = self.read_chart(
            "chart-typical-year-container",
            "return getComputedStyle("
            " c.series[0].points.find(p => p.graphic).graphic.element)[args[0]];",
            prop,
        )

        assert paint == self.skin(token)

    # layers draw back to front, so the selected year's Intensity line is the last
    def test_the_front_intensity_line_is_heavier_than_the_back_one(self):
        self._open_the_typical_year_with_a_pooled_range()

        back, front = self.read_chart(
            "chart-typical-year-container",
            "return c.series.filter(s => s.type === 'line')"
            " .map(s => parseFloat(getComputedStyle(s.graph.element).strokeWidth));",
        )

        assert back < front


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

    def test_tooltip_wears_the_display_face(self):
        DrinkFactory()
        self.open("/drinks/")
        day = self.page.locator(".mini i[data-label]").first

        face = day.evaluate(
            """day => {
            const tooltip = document.getElementById('heat-tooltip');
            day.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
            return getComputedStyle(tooltip).fontFamily;
            }"""
        )

        assert face == self.skin("display", "fontFamily")

    def test_tooltip_follows_its_day_when_the_calendar_scrolls_under_the_mouse(self):
        DrinkFactory()
        # a phone width, so the heat body scrolls sideways; the events are
        # dispatched, so the scroll lands between the mouse's arrival and its move
        self.open_at("/drinks/", 360)
        day = self.page.locator(".mini i[data-label]").first

        placed = day.evaluate(
            """day => {
            const body = document.querySelector('.heat-body');
            const tooltip = document.getElementById('heat-tooltip');
            const centre = el => {
                const rect = el.getBoundingClientRect();
                return rect.left + rect.width / 2;
            };
            day.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
            body.scrollLeft = 60;
            day.dispatchEvent(new MouseEvent('mousemove', {bubbles: true}));
            return {
                scrolled: body.scrollLeft,
                centred: Math.abs(centre(tooltip) - centre(day)) <= 2,
                above_its_day: tooltip.getBoundingClientRect().bottom
                    < day.getBoundingClientRect().top,
            };
            }"""
        )

        assert placed == {"scrolled": 60, "centred": True, "above_its_day": True}


@pytest.mark.webtest
class DrinksOverviewOnAPhone(Browser):
    # the scrolling box around a table or the calendar's day columns
    BOX = "document.querySelector(inside).parentElement"

    def test_breakdown_scrolls_inside_its_panel_not_the_page(self):
        # five-figure totals make the breakdown wider than a 360 panel
        DrinkFactory(stdav=50_000)
        self.open_at("/drinks/", 360)

        overflow = self.page.evaluate(
            f"(inside) => {{const box = {self.BOX};"
            " const page = document.documentElement;"
            " return {page_overflow: page.scrollWidth - page.clientWidth,"
            "  box_scrolls: getComputedStyle(box).overflowX,"
            "  table_wider: box.scrollWidth > box.clientWidth};}",
            "#breakdown table",
        )

        assert overflow == {
            "page_overflow": 0,
            "box_scrolls": "auto",
            "table_wider": True,
        }

    @parameterized.expand(
        [
            ("#breakdown table", 360, False, True),
            ("#breakdown table", 360, True, False),
            ("#breakdown table", 1500, False, False),
            (".heat-daycol", 360, False, True),
        ]
    )
    def test_box_fades_its_edge_only_while_more_lies_past_it(
        self, inside, width, scroll_to_end, fade
    ):
        DrinkFactory(stdav=50_000)
        self.open_at("/drinks/", width)
        self.page.evaluate(
            f"([inside, scrollToEnd]) => {{const box = {self.BOX};"
            " if (scrollToEnd) box.scrollLeft = box.scrollWidth;}",
            [inside, scroll_to_end],
        )
        self.wait_two_frames()

        faded = self.page.evaluate(
            f"(inside) => getComputedStyle({self.BOX}).maskImage !== 'none'",
            inside,
        )
        assert faded is fade


@pytest.mark.webtest
class DrinksDataOnAPhone(Browser):
    def test_quantity_keeps_its_unit_on_its_line(self):
        DrinkFactory(stdav=1, option="beer")
        self.open_at("/drinks/", 360)
        self.click_tab("data")

        lines = self.page.evaluate(
            "() => {const range = document.createRange();"
            " range.selectNodeContents("
            "  document.querySelector('.main tbody td.main__figure'));"
            " const tops = [...range.getClientRects()].map(r => Math.round(r.top));"
            " return new Set(tops).size;}"
        )

        assert lines == 1
