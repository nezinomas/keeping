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

    # the help wraps to a row of its own
    def test_the_search_help_sits_under_the_box(self):
        self.open_the_search_help(reverse("incomes:tab_data"))
        gap = self.px_of("#search-form", "rowGap")

        assert self.rect_of(".search-help")["top"] == pytest.approx(
            self.rect_of("#id_search")["bottom"] + gap, abs=2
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
        padding = self.px_of(cell, "paddingLeft")
        # the text's own box: a button's padding lies inside its rect
        text = self.page.evaluate(
            "(selector) => { const range = document.createRange();"
            " range.selectNodeContents(document.querySelector(selector));"
            " return range.getBoundingClientRect().left; }",
            ".search-help__example",
        )

        assert text == pytest.approx(self.rect_of(cell)["left"] + padding, abs=2)

    def test_the_search_box_takes_the_rows_room(self):
        self.open_the_search_help(reverse("incomes:tab_data"))
        form = "#search-form"
        room = self.rect_of(form)["width"] - sum(
            self.px_of(form, side)
            for side in (
                "paddingLeft",
                "paddingRight",
                "borderLeftWidth",
                "borderRightWidth",
            )
        )
        buttons_width = sum(
            self.rect_of(f"{form} > button[type='{kind}']")["width"]
            for kind in ("submit", "button")
        )
        gap = self.px_of(form, "columnGap")

        assert self.rect_of("#id_search")["width"] == pytest.approx(
            room - buttons_width - 2 * gap, abs=2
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
            round(example.bounding_box()["height"])
            for example in self.page.locator(".search-help__example").all()
        ]
        assert others == [first] * 4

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

    # on a phone the type table scrolls inside its own box, which sits right under
    # its Sort control, the page itself no wider than the window
    def test_the_type_table_scrolls_in_its_box_under_its_control_on_a_phone(self):
        IncomeFactory()
        self.open_at(reverse("incomes:tab_types"), 360)

        assert self.page.evaluate(
            "() => { const box = document.querySelector('#tab_content .table-responsive');"
            " const control = document.querySelector('.sort-control');"
            " if (!box || !control) return null;"
            " const gap = box.getBoundingClientRect().top"
            "  - control.getBoundingClientRect().bottom;"
            " return [document.documentElement.scrollWidth"
            "  <= document.documentElement.clientWidth,"
            "  box.scrollWidth > box.clientWidth,"
            "  Math.abs(gap - parseFloat(getComputedStyle(control).marginBottom)) <= 1];"
            " }"
        ) == [True, True, True]
