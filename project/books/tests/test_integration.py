from datetime import date

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.browser import CHART_ARRIVALS, Browser
from .factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


# book_list.html's cells, up to the edit and delete links
COLUMNS = ("nr", "author", "title", "remark", "started", "ended")
SPINE = ".reading-shelf__spine"
COUNT = ".reading-shelf .panel__aside"
# where each Type role the shelf takes is set on the page, a row naming one by its key
ROLE = {
    "title": ".reading-shelf .panel__title",
    "th": ".book-table th",
    "td": ".book-table td",
}
# the Goal's figure, a series of its own, and its rule, the bullet's target
GOAL_FIGURE = "return c.series[1].visible;"
GOAL_RULE = "return !!c.series[0].points[0].targetGraphic;"


# a shelf row's expected look: a skin token, a Type role's own, or a value no theme sets
def _token(name):
    return lambda test, prop: test.skin(name, prop)


def _role(key):
    return lambda test, prop: test.style_of(ROLE[key], prop)


def _value(value):
    return lambda test, prop: value


@pytest.mark.webtest
class Books(Browser):
    def test_the_search_help_is_folded_under_its_switch_on_load(self):
        path = reverse("books:tab_data", kwargs={"scope": "year"})

        assert self.search_help_on_load(path) == ("false", [False, False])

    # only #data swaps, so the form and its unfolded help stay as the user left them
    @parameterized.expand(
        [
            ("box", "-r dovana"),
            ("rows", ["dovana"]),
            ("switch", "true"),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_a_search_example_clicked_shows_its_search_under_the_open_help(
        self, part, expected
    ):
        BookFactory(remark="dovana")
        BookFactory(remark="kita")
        path = reverse("books:tab_data", kwargs={"scope": "year"})

        box, switch = self.click_a_search_example(path, "-r dovana")
        rows = [book["remark"] for book in self.listed_rows(COLUMNS)]

        assert {"box": box, "rows": rows, "switch": switch}[part] == expected

    # every spine inside the page; one row's dates line up whatever its titles'
    # lengths (Q264), each row of the shelf as (its spines, its date lines)
    @parameterized.expand(
        [
            ("phone_inside_the_page", 360, "inside", [True, True]),
            ("wide_inside_the_page", 1500, "inside", [True, True]),
            ("phone_date_lines", 360, "rows", [(1, 1), (1, 1)]),
            ("wide_date_lines", 1500, "rows", [(2, 1)]),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_the_reading_shelf_lays_out_its_spines_on_the_page(
        self, _, width, part, expected
    ):
        self._shelve_two_books()
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), width)
        spines = self._shelf_spines()
        # the page's width less its scrollbar, not the window's
        page_width = self.page.evaluate("() => document.documentElement.clientWidth")

        dates = {}
        for spine in spines:
            dates.setdefault(spine["top"], []).append(spine["date"])
        inside = [
            0 <= spine["left"] and spine["right"] <= page_width for spine in spines
        ]
        rows = [(len(row), len(set(row))) for row in dates.values()]

        assert {"inside": inside, "rows": rows}[part] == expected

    # the shelf sits above the search form, outside the #data a Search swaps; the
    # listed titles show the Search ran
    @parameterized.expand([("phone", 360), ("wide", 1500)])
    @time_machine.travel("1999-1-1")
    def test_a_search_leaves_the_reading_shelf_in_place(self, _, width):
        self._shelve_two_books()
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), width)
        places = self._shelf_places()
        search = self.page.locator("#id_search")
        search.fill("Karas")
        search.press("Enter")
        self.wait_until_idle()

        assert (
            [book["title"] for book in self.listed_rows(COLUMNS)],
            self._shelf_places(),
        ) == (["„Karas ir taika”"], places)

    def _shelve_two_books(self):
        BookFactory(title="Karas ir taika", started=date(1998, 3, 14))
        # long, and one word wider than a phone: the column holds it, not the word
        BookFactory(
            title="Žemjūrės burtininkas: Žemjūrėsburtininkasirkitipasakojimaiapiežemjūrę",
            started=date(1999, 11, 2),
        )

    # the right edge left out: the Search's page may gain a scrollbar
    def _shelf_places(self):
        return [
            [spine[key] for key in ("left", "top", "date")]
            for spine in self._shelf_spines()
        ]

    # on the page, not the window: typing a Search scrolls a phone to its box
    def _shelf_spines(self):
        return self.page.evaluate(
            f"() => [...document.querySelectorAll('{SPINE}')]"
            "  .map(s => [s.getBoundingClientRect(),"
            "    s.querySelector('.reading-shelf__date').getBoundingClientRect()])"
            "  .map(([r, d]) => ({left: Math.round(r.left), right: Math.round(r.right),"
            "    top: Math.round(r.top + scrollY), date: Math.round(d.top + scrollY)}))"
        )

    # the shelf's skin tokens (the spine's ink and frame, the Open book's end cell, the
    # faces, the muted lines), sass.md's Type roles (Q272, Q273), a spine's button look
    @parameterized.expand(
        [
            ("end_cell_muted", ".book-table .open-book", "color", _token("ink-muted")),
            ("spine_on_paper", SPINE, "backgroundColor", _token("paper")),
            ("spine_in_ink", SPINE, "color", _token("ink")),
            ("spine_hair_frame", SPINE, "borderTopColor", _token("hair")),
            ("spine_ink_edge", SPINE, "borderLeftColor", _token("ink")),
            ("book_in_body", ".reading-shelf__book", "fontFamily", _token("body")),
            ("author_muted", ".reading-shelf__author", "color", _token("ink-muted")),
            (
                "since_in_display",
                ".reading-shelf__since",
                "fontFamily",
                _token("display"),
            ),
            ("since_muted", ".reading-shelf__since", "color", _token("ink-muted")),
            ("date_in_body", ".reading-shelf__date", "fontFamily", _token("body")),
            ("count_muted", COUNT, "color", _token("ink-muted")),
            ("book_as_title", ".reading-shelf__book", "fontWeight", _role("title")),
            ("author_as_header", ".reading-shelf__author", "fontSize", _role("th")),
            ("count_in_title_face", COUNT, "fontFamily", _role("title")),
            ("count_at_title_size", COUNT, "fontSize", _role("title")),
            ("count_as_a_cell", COUNT, "fontWeight", _role("td")),
            # a button's text is centred by default
            ("spine_from_the_left", SPINE, "textAlign", _value("left")),
            ("spine_by_a_pointer", SPINE, "cursor", _value("pointer")),
            ("spine_hair_frame_solid", SPINE, "borderTopStyle", _value("solid")),
            ("spine_ink_edge_solid", SPINE, "borderLeftStyle", _value("solid")),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_the_reading_shelf_wears_its_look(self, _, part, prop, expected):
        self._open_the_shelf()

        assert self.style_of(part, prop) == expected(self, prop)

    def _open_the_shelf(self):
        BookFactory(started=date(1998, 3, 14))
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), 1500)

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
                "px(css('.reading-shelf__spines').rowGap)"
                " < px(css('.reading-shelf').marginBottom) / 1.5",
            ),
            (
                "a_phones_gap_open",
                360,
                "px(css('.reading-shelf__spines').rowGap) > 0",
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
                " > px(css('.reading-shelf__spine').paddingRight)",
            ),
            (
                "room_above_the_title",
                1500,
                "px(css('.reading-shelf__spine').paddingTop) > 0",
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

        assert self.page.evaluate(
            "() => { const css = s => getComputedStyle(document.querySelector(s));"
            " const box = s => document.querySelector(s).getBoundingClientRect();"
            " const px = v => parseFloat(v);"
            " const near = (a, b) => Math.abs(a - b) < 0.5;"
            f" return {relation}; }}"
        )

    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert (
            self.overview_charts_drawn(
                reverse("books:index"), "chart-finished-container", tabs
            )
            == 1
        )

    # the Goal's figure printed only on a wide chart, its rule, the bullet's own, at
    # every width
    @parameterized.expand(
        [
            ("figure_wide", 1280, GOAL_FIGURE, True),
            ("figure_phone", 360, GOAL_FIGURE, False),
            ("rule_wide", 1280, GOAL_RULE, True),
            ("rule_phone", 360, GOAL_RULE, True),
        ]
    )
    def test_the_goal_draws_at_each_width(self, _, width, read, expected):
        self._open_a_year_against_its_goal(width)

        assert self.read_chart("chart-finished-container", read) == expected

    def _open_a_year_against_its_goal(self, width):
        BookFactory(ended=date(1999, 1, 31))
        BookTargetFactory(year=1999, quantity=1)
        self.open_at(reverse("books:index"), width)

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
        BookTargetFactory(year=1999, quantity=5)
        self.open_at(reverse("books:index"), width)
        bar = (
            self.page.locator(
                "#chart-finished-container .highcharts-bullet-series .highcharts-point"
            )
            .nth(year - 1998)
            .element_handle()
        )
        tip = self.read_chart(
            "chart-finished-container",
            "const r = args[0].getBoundingClientRect();"
            "const at = {bubbles: true, clientX: r.x + r.width / 2,"
            "  clientY: r.y + r.height / 2};"
            "args[0].dispatchEvent(new MouseEvent('mouseover', at));"
            "args[0].dispatchEvent(new MouseEvent('mousemove', at));"
            "return c.tooltip.isHidden === false"
            "  ? c.tooltip.container.querySelector('.highcharts-tooltip span')"
            "    .textContent : '';",
            bar,
        )

        assert tip == expected
