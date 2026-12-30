import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import CHART_ARRIVALS, Browser
from ...core.tests.utils import NOT_A_NUMBER, TWO_DECIMALS, at_least
from ..models import Income
from .factories import IncomeFactory, IncomeTypeFactory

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

    # only #data swaps, so the form stands and the example's click closes the card
    @parameterized.expand(
        [
            ("box", "-r dovana"),
            ("rows", ["dovana"]),
            ("card", False),
            ("focus", True),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_a_search_example_clicked_shows_its_search_under_a_closed_help(
        self, part, expected
    ):
        IncomeFactory(remark="dovana")
        IncomeFactory(remark="kita")

        box, card, focus = self.click_a_search_example(
            reverse("incomes:tab_data"), "-r dovana"
        )
        rows = [income["remark"] for income in self.listed_rows(COLUMNS)]

        assert {"box": box, "rows": rows, "card": card, "focus": focus}[
            part
        ] == expected

    @parameterized.expand(
        [
            ("click", ["click"], (True, "true", True)),
            ("enter", ["focus", "Enter"], (True, "true", True)),
            ("escape", ["click", "Escape"], (False, "false", True)),
            (
                "escape_from_an_example",
                ["click", "Tab", "Escape"],
                (False, "false", True),
            ),
            (
                "escape_after_a_click_on_its_words",
                ["click", "foot", "Escape"],
                (False, "false", True),
            ),
            ("escape_when_closed", ["box", "Escape"], (False, "false", False)),
            ("enter_in_the_box", ["click", "box", "Enter"], (False, "false", False)),
            ("click_outside", ["click", "outside"], (False, "false", False)),
            ("click_again", ["click", "click"], (False, "false", True)),
        ]
    )
    def test_the_search_help_opens_and_closes_as_a_disclosure(self, _, acts, expected):
        self.open(reverse("incomes:tab_data"))
        button = self.search_help_button()
        keyboard = self.page.keyboard
        do = {
            "click": button.click,
            "focus": button.focus,
            "box": self.page.locator("#id_search").click,
            "foot": self.page.locator(".search-help__foot").click,
            "outside": lambda: self.page.mouse.click(5, 5),
            "Enter": lambda: keyboard.press("Enter"),
            "Tab": lambda: keyboard.press("Tab"),
            "Escape": lambda: keyboard.press("Escape"),
        }

        for act in acts:
            do[act]()
            self.wait_until_idle()
            self.wait_two_frames()

        assert self.search_help_state() == expected

    # Chrome's own Esc empties a search box
    def test_escape_closes_the_search_help_and_keeps_the_typed_text(self):
        self.open(reverse("incomes:tab_data"))
        box = self.page.locator("#id_search")
        box.fill("kuras")
        self.search_help_button().click()
        box.click()
        self.wait_two_frames()

        self.page.keyboard.press("Escape")
        self.wait_two_frames()

        assert (box.input_value(), self.search_help_state()[0]) == ("kuras", False)

    # Alpine rethrows a handler's error from a timer, where window's error event sees it
    def test_a_click_on_the_search_helps_foot_does_nothing(self):
        self.open_the_search_help(reverse("incomes:tab_data"))
        self.page.evaluate(
            "() => { window.errors = [];"
            " addEventListener('error', (e) => window.errors.push(e.message)); }"
        )

        self.page.locator(".search-help__foot").click()
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            self.page.locator("#id_search").input_value(),
            self.page.evaluate("() => window.errors"),
            self.search_help_state()[0],
        ) == ("", [], True)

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

    # a mark the field cut would store another amount: 5,00 or 12,00
    @parameterized.expand(
        [
            ("a_minus", "-5", [], [at_least("0.01")]),
            ("a_fraction", "1/2", [], [NOT_A_NUMBER]),
            ("thousands_apart", "€ 1 500,50", [150050], []),
            ("third_decimal", "1,500", [], [TWO_DECIMALS]),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_an_amount_is_stored_as_typed_or_refused(self, _, typed, stored, errors):
        AccountFactory()
        IncomeTypeFactory()
        self.open(reverse("incomes:index"))
        self.page.locator(f'[hx-get="{reverse("incomes:new")}"]').first.click()
        self.wait_until_idle()
        self.page.locator("#id_income_type").select_option(index=1)
        self.page.locator("#id_price").press_sequentially(typed)

        self.page.locator("#_new").click()
        self.wait_until_idle()
        shown = self.page.locator("#mainModal .invalid-feedback").all()

        assert (
            list(Income.objects.values_list("price", flat=True)),
            [error.inner_text() for error in shown if error.is_visible()],
        ) == (stored, errors)
