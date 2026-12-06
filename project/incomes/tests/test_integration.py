import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.browser import CHART_ARRIVALS, Browser
from .factories import IncomeFactory

pytestmark = pytest.mark.django_db

COLUMNS = ("date", "type", "account", "remark", "amount")


@pytest.mark.webtest
class Incomes(Browser):
    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert (
            self.overview_charts_drawn(
                reverse("incomes:index"), "chart-months-container", tabs
            )
            == 1
        )

    # the month chart's money axis reads from 100 in thousands (L15)
    def test_the_month_chart_axis_reads_thousands(self):
        IncomeFactory(price=300000)
        self.open(reverse("incomes:index"))

        assert self.y_axis_labels("chart-months-container") == [
            "0",
            "1,0k",
            "2,0k",
            "3,0k",
            "4,0k",
        ]

    def test_the_search_help_is_folded_under_its_switch_on_load(self):
        assert self.search_help_on_load(reverse("incomes:tab_data")) == (
            "false",
            [False, False],
        )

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
        IncomeFactory(remark="dovana")
        IncomeFactory(remark="kita")

        box, switch = self.click_a_search_example(
            reverse("incomes:tab_data"), "-r dovana"
        )
        rows = [income["remark"] for income in self.listed_rows(COLUMNS)]

        assert {"box": box, "rows": rows, "switch": switch}[part] == expected

    # Alpine rethrows a handler's error from a timer, where window's error event sees it
    def test_a_click_on_the_search_helps_note_does_nothing(self):
        self.open_the_search_help(reverse("incomes:tab_data"))
        self.page.evaluate(
            "() => { window.errors = [];"
            " addEventListener('error', (e) => window.errors.push(e.message)); }"
        )

        self.page.locator(".search-help__note").click()
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            self.page.locator("#id_search").input_value(),
            self.page.evaluate("() => window.errors"),
        ) == ("", [])

    def test_reset_empties_the_search_box(self):
        # the reset swaps only #data, so the box outside it is emptied by its click
        self.open(reverse("incomes:tab_data"))
        search = self.page.locator("#id_search")
        search.fill("xxxx")
        search.press("Enter")
        self.wait_until_idle()

        reset = f"#search-form button[hx-get='{reverse('incomes:list')}']"
        self.page.locator(reset).click()
        self.wait_until_idle()

        assert search.input_value() == ""
