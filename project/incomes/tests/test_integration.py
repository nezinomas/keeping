import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from ...core.tests.test_integration_browser import CHART_ARRIVALS, Browser
from .factories import IncomeFactory

pytestmark = pytest.mark.django_db

COLUMNS = ("date", "type", "account", "remark", "amount")


@pytest.mark.webtest
class Incomes(Browser):
    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert self.overview_chart_drawn(
            reverse("incomes:index"), "chart-months-container", tabs
        )

    @time_machine.travel("1999-1-1")
    def test_search(self):
        IncomeFactory(remark="xxxx")
        IncomeFactory(remark="yyyy")
        IncomeFactory(remark="zzzz")

        self.browser.get(f"{self.live_server_url}{reverse('incomes:tab_data')}")
        self.wait_until_idle()

        assert sorted(income["remark"] for income in self.listed_rows(COLUMNS)) == [
            "xxxx",
            "yyyy",
            "zzzz",
        ]

        search = self.browser.find_element(by=By.ID, value="id_search")
        search.send_keys("xxxx")
        search.send_keys(Keys.RETURN)
        self.wait_until_idle()

        assert [income["remark"] for income in self.listed_rows(COLUMNS)] == ["xxxx"]

    def test_the_search_help_is_folded_under_its_switch_on_load(self):
        assert self.search_help_on_load(reverse("incomes:tab_data")) == (
            "false",
            [False, False],
        )

    # only #data swaps, so the form and its unfolded help stay as the user left them
    @time_machine.travel("1999-1-1")
    def test_a_search_example_clicked_shows_its_search_under_the_open_help(self):
        IncomeFactory(remark="dovana")
        IncomeFactory(remark="kita")

        box, switch = self.click_a_search_example(
            reverse("incomes:tab_data"), "-r dovana"
        )

        assert (
            box,
            [income["remark"] for income in self.listed_rows(COLUMNS)],
            switch,
        ) == ("-r dovana", ["dovana"], "true")

    # Alpine rethrows a handler's error from a timer, where window's error event sees it
    def test_a_click_on_the_search_helps_note_does_nothing(self):
        self.open_the_search_help(reverse("incomes:tab_data"))
        self.browser.execute_script(
            "window.errors = [];"
            " addEventListener('error', (e) => window.errors.push(e.message));"
        )

        self.browser.find_element(By.CSS_SELECTOR, ".search-help__note").click()
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            self.browser.find_element(By.ID, "id_search").get_attribute("value"),
            self.browser.execute_script("return window.errors;"),
        ) == ("", [])

    # the help's look, read on Incomes, where a search leaves the form standing
    @parameterized.expand(
        [
            ("example_colour", ".search-help__example", "color", "data"),
            ("example_face", ".search-help__example", "fontFamily", "body"),
            ("note_colour", ".search-help__note", "color", "ink-muted"),
        ]
    )
    def test_the_search_help_wears_its_token(self, _, selector, prop, token):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert self.style_of(selector, prop) == self.skin(token, prop)

    # a value no theme sets, read as written
    @parameterized.expand(
        [
            ("pointer", "cursor", "pointer"),
            ("underline", "textDecorationLine", "underline"),
            ("no_frame", "borderTopStyle", "none"),
            ("no_fill", "backgroundColor", "rgba(0, 0, 0, 0)"),
        ]
    )
    def test_a_search_example_reads_as_a_link(self, _, prop, value):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert self.style_of(".search-help__example", prop) == value

    def test_the_search_help_sits_under_the_box(self):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert (
            self.rect_of(".search-help")["top"] >= self.rect_of("#id_search")["bottom"]
        )

    def test_the_search_help_table_is_narrower_than_its_fold(self):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert (
            self.rect_of(".search-help__table")["width"]
            < self.rect_of(".search-help__fold")["width"]
        )

    # the second column: a paper table reads its first from the left already
    @parameterized.expand([("head", "th"), ("cells", "td")])
    def test_the_search_help_table_reads_from_the_left(self, _, cell):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert (
            self.style_of(f".search-help__table {cell}:nth-child(2)", "textAlign")
            == "left"
        )

    def test_a_search_example_starts_at_its_cells_text(self):
        self.open_the_search_help(reverse("incomes:tab_data"))
        cell = ".search-help__table td"
        padding = float(self.style_of(cell, "paddingLeft").removesuffix("px"))
        # the text's own box: a button's padding lies inside its rect
        text = self.browser.execute_script(
            "const range = document.createRange();"
            " range.selectNodeContents(document.querySelector(arguments[0]));"
            " return range.getBoundingClientRect().left;",
            ".search-help__example",
        )

        assert abs(text - (self.rect_of(cell)["left"] + padding)) <= 2

    def test_the_search_box_takes_the_rows_room(self):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert (
            self.rect_of("#id_search")["width"]
            > self.rect_of("#search-form")["width"] / 2
        )

    # the table and the note under it stand off by the same half gap; read as
    # margins, since the table's collapses through the fold it opens
    def test_the_search_help_spaces_its_table_and_note_alike(self):
        self.open_the_search_help(reverse("incomes:tab_data"))

        assert (
            self.style_of(".search-help__table", "marginTop")
            == self.style_of(".search-help__note", "marginTop")
            != "0px"
        )

    def test_no_search_example_wraps_on_a_phone(self):
        self.open_the_search_help(reverse("incomes:tab_data"), 360)

        # the first, one word, cannot wrap: each other stands as tall
        first, *others = [
            round(example.rect["height"])
            for example in self.browser.find_elements(
                By.CSS_SELECTOR, ".search-help__example"
            )
        ]
        assert others == [first] * 4

    def test_reset_empties_the_search_box(self):
        # the reset swaps only #data, so the box outside it is emptied by its click
        self.browser.get(f"{self.live_server_url}{reverse('incomes:tab_data')}")
        self.wait_until_idle()
        search = self.browser.find_element(By.ID, "id_search")
        search.send_keys("xxxx")
        search.send_keys(Keys.RETURN)
        self.wait_until_idle()

        reset = f"#search-form button[hx-get='{reverse('incomes:list')}']"
        self.browser.find_element(By.CSS_SELECTOR, reset).click()
        self.wait_until_idle()

        assert search.get_attribute("value") == ""
