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
# the Goal's figure, a series of its own, and its rule, the bullet's target
GOAL_FIGURE = "return c.series[1].visible;"
GOAL_RULE = "return !!c.series[0].points[0].targetGraphic;"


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

    @parameterized.expand([("phone", 360), ("wide", 1500)])
    @time_machine.travel("1999-1-1")
    def test_a_search_lists_the_titles_it_finds(self, _, width):
        self._shelve_two_books()
        self.open_at(reverse("books:tab_data", kwargs={"scope": "year"}), width)
        search = self.page.locator("#id_search")
        search.fill("Karas")
        search.press("Enter")
        self.wait_until_idle()

        assert [book["title"] for book in self.listed_rows(COLUMNS)] == [
            "„Karas ir taika”"
        ]

    def _shelve_two_books(self):
        BookFactory(title="Karas ir taika", started=date(1998, 3, 14))
        # long, and one word wider than a phone: the column holds it, not the word
        BookFactory(
            title="Žemjūrės burtininkas: Žemjūrėsburtininkasirkitipasakojimaiapiežemjūrę",
            started=date(1999, 11, 2),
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
