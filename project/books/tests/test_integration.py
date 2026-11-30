from datetime import date

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized
from selenium.webdriver.common.by import By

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
