from datetime import date

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from ...core.tests.test_integration_browser import CHART_ARRIVALS, Browser
from .factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


# book_list.html's cells, up to the edit and delete links
COLUMNS = ("nr", "author", "title", "remark", "started", "ended")


@pytest.mark.webtest
class Books(Browser):
    def test_the_search_help_is_folded_under_its_switch_on_load(self):
        path = reverse("books:tab_data", kwargs={"scope": "year"})

        assert self.search_help_on_load(path) == ("false", [False, False])

    # only #data swaps, so the form and its unfolded help stay as the user left them
    @time_machine.travel("1999-1-1")
    def test_a_search_example_clicked_shows_its_search_under_the_open_help(self):
        BookFactory(remark="dovana")
        BookFactory(remark="kita")
        path = reverse("books:tab_data", kwargs={"scope": "year"})

        box, switch = self.click_a_search_example(path, "-r dovana")

        assert (
            box,
            [book["remark"] for book in self.listed_rows(COLUMNS)],
            switch,
        ) == ("-r dovana", ["dovana"], "true")

    # the shelf sits above the search form, outside the #data a Search swaps; one
    # row's dates line up whatever its titles' lengths (Q264)
    @parameterized.expand([("phone", 360, 1), ("wide", 1500, 2)])
    @time_machine.travel("1999-1-1")
    def test_the_reading_shelf_lays_out_its_spines_on_the_page(self, _, width, columns):
        BookFactory(title="Karas ir taika", started=date(1998, 3, 14))
        # long, and one word wider than a phone: the column holds it, not the word
        BookFactory(
            title="Žemjūrės burtininkas: Žemjūrėsburtininkasirkitipasakojimaiapiežemjūrę",
            started=date(1999, 11, 2),
        )
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), width)
        spines = self._shelf_spines()
        self.browser.find_element(By.ID, "id_search").send_keys("Karas", Keys.ENTER)
        self.wait_until_idle()

        rows = {}
        for spine in spines:
            rows.setdefault(spine["top"], set()).add(spine["date"])
        # the right edge left out: the Search's page may gain a scrollbar
        place = ("left", "top", "date")
        assert (
            len({spine["left"] for spine in spines}),
            [0 <= spine["left"] and spine["right"] <= width for spine in spines],
            [len(dates) for dates in rows.values()],
            [book["title"] for book in self.listed_rows(COLUMNS)],
            [[spine[key] for key in place] for spine in self._shelf_spines()],
        ) == (
            columns,
            [True, True],
            [1] * len(rows),
            ["„Karas ir taika”"],
            [[spine[key] for key in place] for spine in spines],
        )

    # on the page, not the window: typing a Search scrolls a phone to its box
    def _shelf_spines(self):
        return self.browser.execute_script(
            "return [...document.querySelectorAll('.reading-shelf__spine')]"
            "  .map(s => [s.getBoundingClientRect(),"
            "    s.querySelector('.reading-shelf__date').getBoundingClientRect()])"
            "  .map(([r, d]) => ({left: Math.round(r.left), right: Math.round(r.right),"
            "    top: Math.round(r.top + scrollY), date: Math.round(d.top + scrollY)}));"
        )

    # sass.md's Type roles, one a row (Q272); the count is the Panel title's aside (Q273);
    # the spine's ink and frame, and the Open book's end cell
    @parameterized.expand(
        [
            ("end_cell_muted", ".book-table .open-book", "color", "skin", "ink-muted"),
            ("spine_on_paper", "spine", "backgroundColor", "skin", "paper"),
            ("spine_in_ink", "spine", "color", "skin", "ink"),
            ("spine_hair_frame", "spine", "borderTopColor", "skin", "hair"),
            ("spine_ink_edge", "spine", "borderLeftColor", "skin", "ink"),
            ("book_in_body", ".reading-shelf__book", "fontFamily", "skin", "body"),
            ("book_as_title", ".reading-shelf__book", "fontWeight", "like", "title"),
            ("author_muted", ".reading-shelf__author", "color", "skin", "ink-muted"),
            ("author_as_header", ".reading-shelf__author", "fontSize", "like", "th"),
            (
                "since_in_display",
                ".reading-shelf__since",
                "fontFamily",
                "skin",
                "display",
            ),
            ("since_muted", ".reading-shelf__since", "color", "skin", "ink-muted"),
            ("date_in_body", ".reading-shelf__date", "fontFamily", "skin", "body"),
            ("count_in_title_face", "aside", "fontFamily", "like", "title"),
            ("count_at_title_size", "aside", "fontSize", "like", "title"),
            ("count_as_a_cell", "aside", "fontWeight", "like", "td"),
            ("count_muted", "aside", "color", "skin", "ink-muted"),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_the_reading_shelf_wears_the_skin(self, _, part, prop, kind, other):
        roles = {
            "spine": ".reading-shelf__spine",
            "title": ".reading-shelf .panel__title",
            "aside": ".reading-shelf .panel__aside",
            "th": ".book-table th",
            "td": ".book-table td",
        }
        BookFactory(started=date(1998, 3, 14))
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), 1500)

        expected = (
            self.skin(other, prop)
            if kind == "skin"
            else self.style_of(roles[other], prop)
        )
        assert self.style_of(roles.get(part, part), prop) == expected

    # each size of the shelf against another of its own, one a row: a relation in JS,
    # `css` and `box` reading the first element a selector finds
    @parameterized.expand(
        [
            (
                "apart_from_the_search_by_one_and_a_half_gaps",
                1500,
                "near(px(css('.reading-shelf').marginBottom),"
                " 1.5 * px(css('.reading-shelf__spines').columnGap))",
            ),
            (
                "a_phones_gap_narrower_than_the_wide_one",
                360,
                "px(css('.reading-shelf__spines').rowGap) > 0"
                " && px(css('.reading-shelf__spines').rowGap)"
                "   < px(css('.reading-shelf').marginBottom) / 1.5",
            ),
            (
                "the_author_under_the_title",
                1500,
                "box('.reading-shelf__author').top >= box('.reading-shelf__book').bottom",
            ),
            (
                "each_line_as_wide_as_its_text",
                1500,
                "box('.reading-shelf__author').width"
                " < box('.reading-shelf__spine').width / 2",
            ),
            (
                "more_room_on_the_ink_edge",
                1500,
                "px(css('.reading-shelf__spine').paddingLeft)"
                " > px(css('.reading-shelf__spine').paddingRight)"
                " && px(css('.reading-shelf__spine').paddingTop) > 0",
            ),
            (
                "read_from_the_left_by_a_pointer",
                1500,
                "css('.reading-shelf__spine').textAlign == 'left'"
                " && css('.reading-shelf__spine').cursor == 'pointer'",
            ),
            (
                "a_title_set_close",
                1500,
                "near(px(css('.reading-shelf__book').lineHeight),"
                " 1.25 * px(css('.reading-shelf__book').fontSize))",
            ),
            (
                "the_author_apart_from_the_title",
                1500,
                "px(css('.reading-shelf__author').marginTop) > 0",
            ),
            (
                "the_since_line_apart_from_the_author",
                1500,
                "px(css('.reading-shelf__since').paddingTop) > 0",
            ),
            (
                "the_since_line_smaller_than_the_author",
                1500,
                "px(css('.reading-shelf__since').fontSize)"
                " < px(css('.reading-shelf__author').fontSize)",
            ),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_the_reading_shelf_keeps_its_proportions(self, _, width, relation):
        BookFactory(title="Karas ir taika", started=date(1998, 3, 14))
        BookFactory(started=date(1999, 11, 2))
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), width)

        assert self.browser.execute_script(
            "const css = s => getComputedStyle(document.querySelector(s));"
            " const box = s => document.querySelector(s).getBoundingClientRect();"
            " const px = v => parseFloat(v);"
            " const near = (a, b) => Math.abs(a - b) < 0.5;"
            f" return {relation};"
        )

    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert self.overview_chart_drawn(
            reverse("books:index"), "chart-finished-container", tabs
        )

    # the Goal's rule is the bullet's own, drawn at every width
    @parameterized.expand([("wide", 1280, True), ("phone", 360, False)])
    def test_goal_figure_is_printed_only_on_a_wide_chart(self, _, width, figure):
        BookFactory(ended=date(1999, 1, 31))
        BookTargetFactory(quantity=1)
        self.open_at(reverse("books:index"), width)
        drawn = self.read_chart(
            "chart-finished-container",
            "return [c.series[1].visible, !!c.series[0].points[0].targetGraphic];",
        )

        assert drawn == [figure, True]

    # a year with no Goal names none
    @parameterized.expand(
        [
            ("wide", 1280, 1999, ""),
            ("phone_no_goal", 360, 1998, "1998Perskaitytos: 1"),
            ("phone_goal", 360, 1999, "1999Perskaitytos: 1Tikslas: 5"),
        ]
    )
    def test_tooltip_names_the_goal_only_on_a_phone(self, _, width, year, expected):
        BookFactory(ended=date(1998, 1, 31))
        BookFactory(ended=date(1999, 1, 31))
        BookTargetFactory(quantity=5)
        self.open_at(reverse("books:index"), width)
        bar = self.browser.find_elements(
            By.CSS_SELECTOR,
            "#chart-finished-container .highcharts-bullet-series .highcharts-point",
        )[year - 1998]
        tip = self.read_chart(
            "chart-finished-container",
            "const r = arguments[1].getBoundingClientRect();"
            "const at = {bubbles: true, clientX: r.x + r.width / 2,"
            "  clientY: r.y + r.height / 2};"
            "arguments[1].dispatchEvent(new MouseEvent('mouseover', at));"
            "arguments[1].dispatchEvent(new MouseEvent('mousemove', at));"
            "return c.tooltip.isHidden === false"
            "  ? c.tooltip.container.querySelector('.highcharts-tooltip span')"
            "    .textContent : '';",
            bar,
        )

        assert tip == expected
