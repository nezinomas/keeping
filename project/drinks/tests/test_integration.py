from datetime import date, datetime

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.browser import (
    FAILED_POSTS,
    TOOLTIP_ON_THE_FIRST,
    TOOLTIP_SPAN,
    Browser,
)
from ...core.tests.utils import NOT_OPENED, NOT_SAVED, UNSURE
from ...journals.models import Journal
from ...users.models import User
from ..models import Drink
from .factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db

HEAVY_DAY = "Rizikingo vartojimo diena: > 6 Std Av"
# a day's label: its date, its quantity in bottles (1 Std Av of beer) and the days
# since the drink before
DAY_LABEL = ["1999-01-01", "Kiekis: 0,4", "Tarpas: 0d."]
# the open tooltip's lines, none while it is hidden
TOOLTIP_LINES = (
    "(tip => tip.checkVisibility() ? tip.innerText.trim().split('\\n') : [])"
    f"({TOOLTIP_SPAN})"
)
# a chart read at its first category: its label, each series' name and figure in the
# legend's order, the axes' titles, the rules' labels, the shown series' tooltip lines
FIRST_READING = f"""
c.tooltip.refresh(c.series.filter(s => s.visible).map(s => s.points[0]));
return {{
  category: c.container.querySelector('.highcharts-xaxis-labels text').textContent,
  series: c.legend.allItems.map(s => [s.name, s.options.data[0]]),
  axes: c.yAxis.map(axis => axis.options.title.text),
  rules: [...c.container.querySelectorAll('.highcharts-plot-line-label span')]
    .map(s => s.textContent),
  tooltip: {TOOLTIP_LINES},
}};"""


# what `_rule_labels` reads where no chart is drawn, apart from a chart with no labels
NO_CHART_DRAWN = "no chart drawn"
UNIT_MENU = "#drink-type-menu"
# the Tab drawn, the page's address, how many drinks the Tab lists
OPEN_TAB_AND_ITS_DRINKS = """() => [
    document.querySelector('#tab-reload').getAttribute('hx-get'),
    location.pathname,
    new Set([...document.querySelectorAll('#tab_content [hx-get*="/drinks/update/"]')]
        .map(edit => edit.getAttribute('hx-get'))).size,
]"""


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
    @property
    def unit(self):
        return self.page.locator("#drink-type-control .dropdown__btn")

    @property
    def pill(self):
        return self.page.locator(".quick-add__pill")

    @property
    def quantity(self):
        return self.page.locator("[name=quantity].quick-add__qty")

    def test_more_button_opens_the_modal_without_replacing_it(self):
        # an "outer" swap would replace #mainModal and the Alpine scope
        # every modal reads
        self._open_the_sheet()

        self.more.click()
        self.wait_until_idle()

        assert self.page.evaluate(
            "() => [document.querySelectorAll('#mainModal').length,"
            " document.querySelectorAll('#mainModal .modal-form').length]"
        ) == [1, 1]

    # *More* sits in the sheet's form: its answer is no drink added
    def test_more_leaves_the_sheet_as_it_was(self):
        self._open_the_sheet()
        quantity = self.page.locator("[name=quantity].quick-add__qty")
        quantity.fill("3")

        self.more.click()
        self.page.wait_for_selector("#mainModal .modal-form")
        self.wait_until_idle()

        assert (quantity.is_visible(), quantity.input_value()) == (True, "3")

    def _escape(self):
        self.page.keyboard.press("Escape")

    # the key's repeat lands on the page, once the first press has closed the form
    def _hold_escape(self):
        self.page.keyboard.down("Escape")
        self.page.wait_for_selector("#mainModal .modal-form", state="detached")
        self.page.keyboard.down("Escape")

    def _press_the_forms_close(self):
        self.page.locator("#mainModal .modal-close").first.click()

    # it shuts its dialog before the page hears the press; the form's button shuts the
    # form after
    def _press_the_launchers_close(self):
        self.page.locator(".launcher__close").click()

    def _open_the_form(self):
        self.more.press("Enter")
        self.page.wait_for_selector("#mainModal .modal-form")
        self.wait_until_idle()

    def _open_the_launcher(self):
        # a phone's width, where its close button shows
        self.page.set_viewport_size({"width": 360, "height": 800})
        # the launcher shuts on a turn past its width
        self.wait_two_frames()
        self.more.press("Control+k")

    def _click_the_page(self):
        self.page.locator(".subnav").click(position={"x": 1, "y": 1})

    @parameterized.expand(
        [
            ("escape", _open_the_form, _escape),
            ("escape_held", _open_the_form, _hold_escape),
            ("close_button", _open_the_form, _press_the_forms_close),
            ("launchers_close_button", _open_the_launcher, _press_the_launchers_close),
        ]
    )
    def test_the_sheet_outlives_a_dialog_over_it(self, _, open_over, leave):
        self._open_the_sheet()
        open_over(self)

        leave(self)
        self.page.wait_for_selector("#mainModal .modal-form", state="detached")

        # the state, not the look: a closing sheet is in sight until it has faded
        assert self.more.evaluate(
            "b => [Alpine.$data(b).open, b === document.activeElement]"
        ) == [True, True]

    def test_a_refused_amount_says_why_until_one_is_taken(self):
        self._open_the_sheet()
        quantity = self.page.locator("[name=quantity].quick-add__qty")
        refusal = self.page.locator(".quick-add__refusal")

        quantity.fill("0")
        self.add.click()
        self.wait_until_idle()
        self.wait_two_frames()
        refused = (refusal.is_visible(), refusal.text_content(), quantity.input_value())

        quantity.fill("1")
        self.add.click()
        self.add.wait_for(state="hidden")
        self.wait_until_idle()
        self.page.locator(".quick-add__pill").click()
        self.more.wait_for()

        assert (refused, refusal.is_visible(), Drink.objects.count()) == (
            (True, "Kiekis turi būti didesnis už nulį.", "0"),
            False,
            1,
        )

    @parameterized.expand(
        [
            ("two_marks", "1.500,50"),
            ("a_minus", "-5"),
            ("a_dash", "\u20135"),
            ("a_fraction", "1/2"),
        ]
    )
    def test_an_amount_typed_is_refused_not_cut(self, _, typed):
        self._open_the_sheet()
        quantity = self.page.locator("[name=quantity].quick-add__qty")

        quantity.fill("")
        quantity.press_sequentially(typed)
        self.add.click()
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            self.page.locator(".quick-add__refusal").is_visible(),
            Drink.objects.count(),
        ) == (True, 0)

    @parameterized.expand(
        [
            ("unread", "1/2", "1/2"),
            # pasted, so no key has cleaned the box
            ("thousands_apart", "1 500,50", "1501.5"),
            ("emptied", "", "1"),
        ]
    )
    def test_an_arrow_steps_only_from_a_read_amount(self, _, typed, stepped):
        self._open_the_sheet()
        quantity = self.page.locator("[name=quantity].quick-add__qty")
        quantity.fill(typed)

        quantity.press("ArrowUp")

        assert quantity.input_value() == stepped

    def _save_the_form(self, button):
        with self.page.expect_response(
            lambda r: r.request.method == "POST" and "/drinks/new/" in r.url
        ):
            self.page.locator(f"#mainModal {button}").click()
        self.wait_until_idle()

    @parameterized.expand(
        [
            ("closing", "1", "#_close", False),
            ("adding_another", "1", "#_new", False),
            ("refused", "0", "#_close", True),
        ]
    )
    def test_the_sheet_after_a_save_through_more(self, _, stdav, button, is_open):
        self._open_the_sheet()
        self._open_the_form()
        self.page.locator("#mainModal [name=stdav]").fill(stdav)

        self._save_the_form(button)
        if button == "#_new" or is_open:
            self._press_the_forms_close()
        self.page.wait_for_selector("#mainModal .modal-form", state="detached")

        assert (
            self.more.evaluate("b => Alpine.$data(b).open"),
            Drink.objects.count(),
        ) == (is_open, 0 if is_open else 1)

    def test_a_second_enter_after_a_save_through_more_adds_no_drink(self):
        self._open_the_sheet()
        self._open_the_form()
        amount = self.page.locator("#mainModal [name=stdav]")
        amount.fill("2")

        for _ in range(2):
            with self.page.expect_response("**/drinks/new/"):
                amount.press("Enter")
            self.wait_until_idle()

        assert (amount.input_value(), Drink.objects.count()) == ("", 1)

    # left before its answer, so the sheet holds the next drink by then
    def test_a_late_save_through_more_leaves_the_sheet_as_it_was(self):
        self._open_the_sheet()
        self._open_the_form()
        self.page.locator("#mainModal [name=stdav]").fill("1")
        quantity = self.page.locator("[name=quantity].quick-add__qty")

        save = self.hold_request(
            "/drinks/new/", self.page.locator("#mainModal #_close").click
        )
        self._escape()
        self.page.wait_for_selector("#mainModal .modal-form", state="detached")
        quantity.fill("7")
        with self.page.expect_response("**/drinks/new/"):
            save.continue_()
        self.wait_until_idle()

        assert (
            self.more.evaluate("b => Alpine.$data(b).open"),
            quantity.input_value(),
            Drink.objects.count(),
        ) == (True, "7", 1)

    def test_a_refusal_goes_with_its_amount_as_the_drink_type_changes(self):
        self._open_the_sheet()
        refusal = self.page.locator(".quick-add__refusal")
        self.page.locator("[name=quantity].quick-add__qty").fill("0")
        self.add.click()
        refusal.wait_for()

        self.page.locator(".quick-add__type select").select_option("wine")
        self.wait_two_frames()

        assert refusal.is_visible() is False

    @parameterized.expand([("escape", _escape), ("click_outside", _click_the_page)])
    def test_the_sheet_closes_by(self, _, leave):
        self._open_the_sheet()

        leave(self)

        assert self.more.evaluate("b => Alpine.$data(b).open") is False

    def _has_the_focus(self, locator):
        # the sheet takes it once it is drawn, a dialog gives it back once it is shut
        self.wait_until_idle()
        self.wait_two_frames()
        return locator.evaluate("e => e === document.activeElement")

    @parameterized.expand(
        [
            ("enter", False, lambda pill: pill.press("Enter"), "3"),
            ("a_click", False, lambda pill: pill.click(), "3"),
            # the third lands while the second one's sheet fades out
            ("a_triple_click", False, lambda pill: pill.click(click_count=3), "3"),
            ("enter_on_a_phone", True, lambda pill: pill.press("Enter"), "3"),
            # the keyboard would open over the sheet
            ("a_tap_on_a_phone", True, lambda pill: pill.click(), "1"),
        ]
    )
    def test_a_figure_typed_as_the_sheet_opens_by(self, _, touch, press, amount):
        self.cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": touch})
        self.open("/drinks/")
        press(self.pill)
        self.quantity.wait_for()
        self.wait_two_frames()

        self.page.keyboard.type("3")

        assert self.quantity.input_value() == amount

    # pasted, so no key has cleaned the box before the one that opens the sheet again
    def test_a_figure_typed_replaces_a_pasted_one_as_the_sheet_opens_again(self):
        self._open_the_sheet()
        self.quantity.select_text()
        self.page.keyboard.insert_text("1 500")
        self._click_the_page()
        self.pill.press("Enter")
        self._has_the_focus(self.quantity)

        self.page.keyboard.type("3")

        assert self.quantity.input_value() == "3"

    def _at_second(self, second):
        # the page's clock alone: a loaded machine makes no press late
        self.page.clock.set_fixed_time(datetime(1999, 1, 1, 12, 0, second))

    def _enter_again(self):
        self.page.keyboard.press("Enter")

    def _enter_a_second_later(self):
        self._at_second(1)
        self.page.keyboard.press("Enter")

    def _enter_a_figure(self):
        self.page.keyboard.type("3")
        self.page.keyboard.press("Enter")

    @parameterized.expand(
        [
            ("a_double_press", _enter_again, 0),
            ("a_press_on_purpose", _enter_a_second_later, 1),
            ("a_figure_typed_fast", _enter_a_figure, 1),
        ]
    )
    def test_drinks_added_after_enter_on_the_button_by(self, _, act, drinks):
        self.open("/drinks/")
        self._at_second(0)
        self.pill.press("Enter")
        in_the_amount = self._has_the_focus(self.quantity)

        act(self)
        self.wait_until_idle()

        assert (in_the_amount, Drink.objects.count()) == (True, drinks)

    def test_enter_pressed_on_after_a_drink_opens_no_sheet(self):
        self._open_the_sheet()
        self._at_second(0)
        self.quantity.press("Enter")
        self.add.wait_for(state="hidden")
        self.wait_until_idle()

        self.page.keyboard.press("Enter")

        assert (
            self._has_the_focus(self.pill),
            self.pill.evaluate("b => Alpine.$data(b).open"),
        ) == (True, False)

    def test_enter_held_on_the_button_adds_no_drink(self):
        self.open("/drinks/")
        self._at_second(0)
        self.pill.focus()
        self.page.keyboard.down("Enter")
        self.quantity.wait_for()
        in_the_amount = self._has_the_focus(self.quantity)

        self._at_second(1)
        self.page.keyboard.down("Enter")
        self.wait_until_idle()

        assert (
            in_the_amount,
            self.pill.evaluate("b => Alpine.$data(b).open"),
            Drink.objects.count(),
        ) == (True, True, 0)

    def _escape_the_amount(self):
        self.quantity.press("Escape")

    def _enter_the_amount(self):
        self.quantity.press("Enter")

    # the key's repeat lands on the button, which would open the sheet again
    def _hold_enter_in_the_amount(self):
        self._at_second(0)
        self.quantity.focus()
        self.page.keyboard.down("Enter")
        self.add.wait_for(state="hidden")
        self.wait_until_idle()
        self._at_second(1)
        self.page.keyboard.down("Enter")

    def _add_through_more(self):
        self._open_the_form()
        self.page.locator("#mainModal [name=stdav]").fill("1")
        self._save_the_form("#_close")

    def _add_another_through_more(self):
        self._open_the_form()
        self.page.locator("#mainModal [name=stdav]").fill("1")
        self._save_the_form("#_new")
        self._press_the_forms_close()

    @parameterized.expand(
        [
            ("escape", _escape_the_amount, 0),
            ("a_drink", _enter_the_amount, 1),
            ("a_drink_by_enter_held", _hold_enter_in_the_amount, 1),
            ("a_drink_through_more", _add_through_more, 1),
            ("another_through_more", _add_another_through_more, 1),
        ]
    )
    def test_the_button_has_the_focus_back_after(self, _, leave, drinks):
        self._open_the_sheet()

        leave(self)
        self.more.wait_for(state="hidden")

        assert (self._has_the_focus(self.pill), Drink.objects.count()) == (True, drinks)

    def _click_another_tab(self):
        self.page.locator("#tab-data").click()

    def _escape_from_another_tab(self):
        self.page.locator("#tab-data").focus()
        self._escape()

    def _go_to_another_tab_before_the_answer(self):
        held = self.hold_request(reverse("drinks:quick_add"), self.add.click)
        self.page.locator("#tab-data").focus()
        held.continue_()

    @parameterized.expand(
        [
            ("a_click", _click_another_tab),
            ("escape", _escape_from_another_tab),
            ("a_late_drink", _go_to_another_tab_before_the_answer),
        ]
    )
    def test_the_focus_moved_off_the_sheet_stays_after(self, _, leave):
        self._open_the_sheet()

        leave(self)
        self.more.wait_for(state="hidden")

        assert self._has_the_focus(self.page.locator("#tab-data"))

    def test_the_button_keeps_the_focus_as_a_double_click_shuts_the_sheet(self):
        self.open("/drinks/")

        self.pill.dblclick()
        self.quantity.wait_for(state="hidden")

        assert self._has_the_focus(self.pill)

    def test_escape_over_a_shut_sheet_leaves_the_button_without_the_focus(self):
        self.open("/drinks/")

        self._escape()

        assert not self._has_the_focus(self.pill)

    # the drink form stops a post from a closing sheet, *More* is none
    def test_more_opens_the_modal_from_a_closing_sheet(self):
        self._open_the_sheet()

        # by script: the sheet is still in sight for a moment, too short to aim at
        self.page.locator(".quick-add__pill").evaluate("b => b.click()")
        self.more.evaluate("b => b.click()")
        self.wait_until_idle()

        assert self.page.locator("#mainModal .modal-form").count() == 1

    def _open_the_sheet(self, path="/drinks/"):
        self.open(path)
        self.page.locator(".quick-add__pill").click()
        self.add = self.page.locator(".quick-add__sheet button[type=submit]")
        self.more = self.page.locator(".quick-add__sheet form > button[type=button]")
        # a key pressed on it before it shows goes to the pill
        self.more.wait_for()

    def _keep_intercepting(self):
        # once the last route is used up, Playwright stops intercepting as its answer
        # goes out, and the reload a failed add sends just then hangs
        self.page.route("**/*", lambda route: route.fallback())

    def _click_twice_before_the_answer(self):
        self.add.evaluate("b => { b.click(); b.click(); }")

    def _click_again_after_the_answer(self):
        self.add.click()
        self.wait_until_idle()
        # by script: the sheet is still in sight for a moment, too short to aim at
        self.add.evaluate("b => b.click()")

    def _add_one_after_the_other(self):
        self.add.click()
        self.add.wait_for(state="hidden")
        self.wait_until_idle()
        self.page.locator(".quick-add__pill").click()
        self.add.click()

    @parameterized.expand(
        [
            ("a_double_click", _click_twice_before_the_answer, 1),
            ("a_click_after_the_answer", _click_again_after_the_answer, 1),
            ("two_on_purpose", _add_one_after_the_other, 2),
        ]
    )
    def test_drinks_added_by(self, _, act, drinks):
        self._open_the_sheet()

        act(self)
        self.wait_until_idle()

        assert Drink.objects.count() == drinks

    # the sheet stays open then, so only the dropped second post keeps a drink out
    @parameterized.expand(FAILED_POSTS)
    def test_a_drink_after_a_failed_double_click_is_added(self, _, fail):
        self._open_the_sheet()
        self._keep_intercepting()
        self.page.route(f"**{reverse('drinks:quick_add')}", fail, times=1)

        self._click_twice_before_the_answer()
        self.wait_until_idle()
        failed = Drink.objects.count()
        # by script: a sheet closed by a stored drink would be waited for, not told
        self.add.evaluate("b => b.click()")
        self.wait_until_idle()

        assert (failed, Drink.objects.count()) == (0, 1)

    @parameterized.expand(
        [
            *[(name, fail, UNSURE) for name, fail in FAILED_POSTS],
            ("gone", lambda route: route.fulfill(status=404, body="gone"), NOT_SAVED),
        ]
    )
    def test_a_failed_add_says_so_in_the_sheet(self, _, fail, line):
        self._open_the_sheet()
        self._keep_intercepting()
        self.page.route(f"**{reverse('drinks:quick_add')}", fail, times=1)

        self.add.click()
        self.wait_until_idle()
        self.wait_two_frames()

        refusal = self.page.locator(".quick-add__refusal")
        assert (refusal.is_visible(), refusal.text_content()) == (True, line)

    # the line sends the user to the list, which must hold what was stored
    @time_machine.travel("1999-06-15")
    def test_the_list_is_read_anew_after_an_unsure_add(self):
        self._open_the_sheet("/drinks/data/")
        self._keep_intercepting()

        def store_then_fail(route):
            route.fetch()
            route.fulfill(status=500, body="error")

        self.page.route(f"**{reverse('drinks:quick_add')}", store_then_fail, times=1)

        self.add.click()
        self.wait_until_idle()

        # the sheet still open: no stored drink's answer read the list anew
        assert (
            self.add.is_visible(),
            self.page.evaluate(OPEN_TAB_AND_ITS_DRINKS),
        ) == (True, ["/drinks/data/", "/drinks/data/", 1])

    # the first drink may be stored, whatever the next one's answer
    def test_a_refused_amount_leaves_the_line_of_an_unsure_add(self):
        self._open_the_sheet()
        self._keep_intercepting()
        self.page.route(
            f"**{reverse('drinks:quick_add')}",
            lambda route: route.fulfill(status=500, body="error"),
            times=1,
        )
        self.add.click()
        self.wait_until_idle()

        self.page.locator("[name=quantity].quick-add__qty").fill("0")
        self.add.click()
        self.wait_until_idle()

        assert (
            self.page.locator(".quick-add__refusal").text_content()
            == f"{UNSURE} · Kiekis turi būti didesnis už nulį."
        )

    # shut, the sheet shows no line of its own
    def test_an_add_left_before_it_fails_is_told_on_the_page(self):
        self._open_the_sheet()
        self._keep_intercepting()
        held = self.hold_request(reverse("drinks:quick_add"), self.add.click)
        self._escape()
        self.add.wait_for(state="hidden")

        held.fulfill(status=500, body="error")
        self.wait_until_idle()

        line = self.page.locator(".page-stale")
        assert (
            line.is_visible(),
            line.inner_text(),
            self.page.locator(".quick-add__refusal").text_content(),
        ) == (True, UNSURE, "")

    def _open_the_sheet_again_before_the_answer(self):
        """The held request of a drink of 1, its sheet shut and opened again."""
        self._at_second(0)
        held = self.hold_request(
            reverse("drinks:quick_add"), lambda: self.quantity.press("Enter")
        )
        self._escape()
        self.add.wait_for(state="hidden")
        self.pill.click()
        self.add.wait_for()
        self.wait_two_frames()
        return held

    def _answer(self, held):
        save = f"**{reverse('drinks:quick_add')}"
        # the next drink is not held
        self.page.route(save, lambda route: route.continue_())
        with self.page.expect_response(save):
            held.continue_()
        self.wait_until_idle()
        self.wait_two_frames()

    @parameterized.expand(
        [
            ("typed", False, lambda _: None),
            ("typed_on_a_phone", True, lambda _: None),
            # dropped while the first drink is out
            ("entered_too_soon", False, _enter_the_amount),
        ]
    )
    def test_a_late_drink_leaves_the_sheet_opened_again_with_the_amount(
        self, _, touch, act
    ):
        self.cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": touch})
        self._open_the_sheet()
        held = self._open_the_sheet_again_before_the_answer()
        self.quantity.fill("7")
        act(self)

        self._answer(held)

        assert (
            self.quantity.evaluate(
                "a => [Alpine.$data(a).open, a.value, a === document.activeElement]"
            ),
            Drink.objects.count(),
        ) == ([True, "7", True], 1)

    @parameterized.expand(
        [("refused", 422, "Per daug.", "Per daug."), ("unsure", 500, "error", UNSURE)]
    )
    def test_a_late_failure_is_told_in_the_sheet_opened_again(
        self, _, status, body, words
    ):
        self._open_the_sheet()
        held = self._open_the_sheet_again_before_the_answer()
        self.quantity.fill("7")

        held.fulfill(status=status, body=body)
        self.wait_until_idle()
        self.wait_two_frames()

        line = self.page.locator(".quick-add__refusal")
        assert (
            self.add.is_visible(),
            self.quantity.input_value(),
            line.is_visible(),
            line.text_content(),
            self.page.locator(".page-stale:not([hidden])").all_inner_texts(),
        ) == (True, "7", True, words, [])

    def test_enter_after_a_late_drink_adds_the_next_one(self):
        self._open_the_sheet()
        held = self._open_the_sheet_again_before_the_answer()
        self.quantity.fill("7")
        self._answer(held)

        self._enter_the_amount()
        self.wait_until_idle()

        # a bottle of beer is 2.5 Std Av
        assert sorted(Drink.objects.values_list("stdav", flat=True)) == [2.5, 17.5]

    def _add_a_zero(self):
        self.quantity.fill("0")
        self.add.click()

    def _add_one_unsure(self):
        self._keep_intercepting()
        _, fail = FAILED_POSTS[0]
        self.page.route(f"**{reverse('drinks:quick_add')}", fail, times=1)
        self.add.click()

    # the line named an add before the one stored
    @parameterized.expand([("refused", _add_a_zero), ("unsure", _add_one_unsure)])
    def test_a_late_drink_takes_the_line_from_the_sheet_opened_again(self, _, add):
        self._open_the_sheet()
        add(self)
        line = self.page.locator(".quick-add__refusal")
        line.wait_for()
        self.quantity.fill("1")
        held = self._open_the_sheet_again_before_the_answer()

        self._answer(held)

        assert (self.add.is_visible(), line.is_visible()) == (True, False)

    def _shut_the_sheet_opened_again(self):
        self._escape()
        self.add.wait_for(state="hidden")
        self.pill.click()
        self.add.wait_for()
        self._escape()

    @parameterized.expand(
        [
            ("left_open", lambda _: None),
            ("shut", _escape),
            ("opened_again_and_shut", _shut_the_sheet_opened_again),
        ]
    )
    def test_a_late_drink_leaves_the_default_in_the_sheet(self, _, leave):
        self._open_the_sheet()
        self.quantity.fill("3")
        held = self.hold_request(reverse("drinks:quick_add"), self.add.click)
        leave(self)

        self._answer(held)

        assert self.quantity.evaluate("a => [Alpine.$data(a).open, a.value]") == [
            False,
            "1",
        ]

    # *More* sits in the sheet's form: its failure is no drink's
    @parameterized.expand(FAILED_POSTS)
    def test_a_failed_more_is_told_on_the_page_alone(self, _, fail):
        self._open_the_sheet()
        self.page.route(f"**{reverse('drinks:new')}", fail, times=1)

        self.more.click()
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            self.page.locator(".page-stale:not([hidden])").all_inner_texts(),
            self.page.locator(".quick-add__refusal").is_visible(),
        ) == ([NOT_OPENED], False)

    # the Tab is answered before the drink is stored, and drawn after the save's reload
    @parameterized.expand([("shows_it", "data", 1), ("shows_none", "risk", 0)])
    @time_machine.travel("1999-06-15")
    def test_a_tab_pressed_during_a_save_opens_with_the_drink(self, _, tab, drinks):
        self._open_the_sheet()
        save = reverse("drinks:quick_add")
        route = self.hold_request(save, self.add.click)

        def store():
            with self.page.expect_response(f"**{save}"):
                route.continue_()

        self.race(
            f"/drinks/{tab}/",
            lambda: self.page.locator(f"#tab-{tab}").evaluate("b => b.click()"),
            store,
            "() => true",
        )

        assert self.page.evaluate(OPEN_TAB_AND_ITS_DRINKS) == [
            f"/drinks/{tab}/",
            f"/drinks/{tab}/",
            drinks,
        ]

    def _draw_the_tab(self, tab):
        """`tab` pressed and drawn, another request still held."""
        self.page.locator(f"#tab-{tab}").evaluate("tab => tab.click()")
        self.page.locator(f'#tab-reload[hx-get="/drinks/{tab}/"]').wait_for(
            state="attached"
        )

    @time_machine.travel("1999-06-15")
    def test_a_tab_drawn_during_a_save_shows_the_drink(self):
        self._open_the_sheet()
        route = self.hold_request(reverse("drinks:quick_add"), self.add.click)

        self._draw_the_tab("data")
        route.continue_()
        self.add.wait_for(state="hidden")
        self.wait_until_idle()

        assert self.page.evaluate(OPEN_TAB_AND_ITS_DRINKS) == [
            "/drinks/data/",
            "/drinks/data/",
            1,
        ]

    def test_a_tab_drawn_during_a_units_pick_shows_the_unit(self):
        self.open("/drinks/")
        pick = reverse("drinks:set_drink_type", args=["wine"])
        link = self.page.locator(f'[hx-get="{pick}"]')
        route = self.hold_request(pick, lambda: link.evaluate("a => a.click()"))

        self._draw_the_tab("trends")
        # the drawn Tab took the link's .htmx-request away: idle would not wait
        with self.page.expect_response(f"**{pick}"):
            route.continue_()
        self.wait_until_idle()

        assert self.unit.text_content() == "Vynas"

    def _pick_wine(self, pick):
        """Wine picked from the units by `pick`, over a Tab marked as the one before."""
        self.open("/drinks/")
        self.page.locator("#tab-reload").evaluate("tab => { tab.dataset.old = ''; }")
        self.unit.click()
        pick(self.page.locator(UNIT_MENU).get_by_text("Vynas", exact=True))
        self.wait_until_idle()

    def test_a_unit_picked_redraws_the_tab(self):
        self._pick_wine(lambda link: link.click())

        assert (
            self.unit.text_content(),
            self.page.locator("#tab-reload[data-old]").count(),
            self.page.locator(UNIT_MENU).is_visible(),
        ) == ("Vynas", 0, False)

    def test_the_units_open_again_after_a_pick(self):
        self._pick_wine(lambda link: link.click())

        self.unit.click()

        assert self.page.locator(UNIT_MENU).is_visible()

    def test_a_unit_picked_by_the_keyboard_gives_the_focus_to_the_button(self):
        self._pick_wine(lambda link: link.press("Enter"))

        assert self.unit.evaluate("button => button === document.activeElement")

    def _walk(self, *tabs):
        """The words of the unit control under each of `tabs`, opened in turn."""
        User.objects.update(drink_type="vodka")
        self.open("/drinks/")
        words = []
        for tab in tabs:
            self.click_tab(tab)
            words.append(
                self.page.locator("#drink-type-control").text_content().split()
            )
        return words

    # each Tab's control in the one before's place: Std Av fixed, none, the units again
    def test_the_unit_control_follows_the_open_tab(self):
        assert self._walk("habits", "data", "trends") == [
            ["Duomenys", "rodomi[", "Std", "Av", "]"],
            [],
            ["Degtinė", "Alus", "Vynas", "Degtinė", "Std", "Av"],
        ]

    def test_the_units_drawn_again_shut_on_a_pick(self):
        self._walk("data", "trends")

        self.unit.click()
        self.page.locator(UNIT_MENU).get_by_text("Vynas", exact=True).click()
        self.wait_until_idle()

        assert (
            self.unit.text_content(),
            self.page.locator(UNIT_MENU).is_visible(),
        ) == ("Vynas", False)

    # the press cancels the save's reload, then draws nothing itself
    @parameterized.expand(FAILED_POSTS)
    @time_machine.travel("1999-06-15")
    def test_a_failed_tab_press_leaves_the_open_tab_with_the_drink(self, _, fail):
        self._open_the_sheet("/drinks/data/")
        self.page.route("**/drinks/risk/", fail, times=1)

        self.race(
            "/drinks/data/",
            self.add.click,
            lambda: self.page.locator("#tab-risk").evaluate("tab => tab.click()"),
            "() => true",
        )

        assert self.page.evaluate(OPEN_TAB_AND_ITS_DRINKS) == [
            "/drinks/data/",
            "/drinks/data/",
            1,
        ]

    # the reload waits for Tendencijos, whose load the failed press then cancels
    @time_machine.travel("1999-06-15")
    def test_a_failed_tab_press_keeps_the_reload_that_waits(self):
        self.open("/drinks/data/")
        self.page.route("**/drinks/risk/", lambda route: route.abort(), times=1)
        DrinkFactory(date=date(1999, 1, 1))

        def reload_then_press():
            self.send_reload()
            self.page.locator("#tab-risk").evaluate("tab => tab.click()")

        self.race(
            "/drinks/trends/",
            self.page.locator("#tab-trends").click,
            reload_then_press,
            "() => true",
        )

        assert self.page.evaluate(OPEN_TAB_AND_ITS_DRINKS) == [
            "/drinks/data/",
            "/drinks/data/",
            1,
        ]


@pytest.mark.webtest
class DrinksChartRuleLabel(Browser):
    @parameterized.expand(
        [
            ("habits", "#tab_content", 1280, [HEAVY_DAY, HEAVY_DAY]),
            ("habits", "#tab_content", 360, ["> 6 Std Av", "> 6 Std Av"]),
            (
                "risk",
                "#chart-heavy-container",
                1280,
                ["Mažos rizikos riba: 3", "Aukštos rizikos riba: 6"],
            ),
            ("risk", "#chart-heavy-container", 360, ["3", "6"]),
        ]
    )
    def test_rule_labels_read_at_each_width(self, tab, scope, width, texts):
        DrinkFactory(stdav=1)
        self.open_at("/drinks/", width)
        self.click_tab(tab)

        labels = _rule_labels(self.page, scope, "s => s.textContent")
        assert labels == texts

    def test_each_risk_rule_is_labelled_in_its_state(self):
        DrinkFactory(stdav=1)
        self.open("/drinks/")
        self.click_tab("risk")

        # a rule's level, its label and the label's state
        rules = self.read_chart(
            "chart-weekly-container",
            "return c && c.yAxis[0].plotLinesAndBands.filter(line => line.label)"
            "  .map(line => {"
            "    const label = line.label.element.querySelector('.chart-rule-label');"
            "    return [line.options.value, label.textContent, [...label.classList]"
            "      .find(name => name.startsWith('chart-rule-label--'))];"
            "  });",
        )

        assert rules == [
            [11.2, "Mažos rizikos riba: 11,2", "chart-rule-label--muted"],
            [28, "Aukštos rizikos riba: 28,0", "chart-rule-label--harm"],
        ]

    # a week of 200 Std Av leaves a label room between Weekly's rules, one of 400 does
    # not; in 1998, 1999 is a Coming year: Weekly holds no week, Heavy days still draws
    @parameterized.expand(
        [
            ("midway", "2000-06-15", 200, "weekly", ["11,2", "28,0"]),
            ("over_both", "2000-06-15", 400, "weekly", ["11,2", "28,0"]),
            ("coming_year", "1998-06-15", 1, "heavy", ["3", "6"]),
        ]
    )
    def test_risk_rules_keep_their_labels(self, _, today, stdav, chart, levels):
        DrinkFactory(date=date(1998, 1, 1))
        DrinkFactory(date=date(1999, 1, 4), stdav=stdav)
        errors = self.watch_page_errors()
        with time_machine.travel(today):
            self.open("/drinks/")
            self.click_tab("risk")

        labels = _rule_labels(
            self.page, f"#chart-{chart}-container", "s => s.textContent"
        )
        low, high = levels
        texts = [f"Mažos rizikos riba: {low}", f"Aukštos rizikos riba: {high}"]
        assert (labels, errors) == (texts, [])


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
    @time_machine.travel("1999-06-15")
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
    @time_machine.travel("1999-06-15")
    def test_a_few_years_draw_whole(self, count, width):
        # History runs from the first drink's year to this one
        years_drunk = list(range(1999 - count + 1, 2000))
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


def _presses(url):
    return lambda page: page.locator(f"[hx-get='/drinks/{url}/']").click()


def _presses_twice(url):
    return lambda page: page.locator(f"[hx-get='/drinks/{url}/']").dblclick()


def _filters(form, years):
    def act(page):
        for field, year in years.items():
            page.locator(f"#{form} [name={field}]").fill(str(year))
        page.locator(f"#{form} [type=submit]").click()

    return act


def _opens(tab):
    return lambda page: page.locator(f"#tab-{tab}").click()


# what a race waits for: the last press' Tab drawn, or its chart or refused form
TAB_REDRAWN = "() => !!document.querySelector('#tab_content :not([data-old])')"
CHART_REDRAWN = (
    "() => !!document.querySelector('#{} .highcharts-container:not([data-old]),"
    " #tab_content .is-invalid')"
)
HISTORY = "chart-history-container"
TYPICAL_YEAR = "chart-typical-year-container"


@pytest.mark.webtest
class DrinksLastPress(Browser):
    def _press_in_turn(self, late, last, drawn):
        """Each (held url, act) of `late`, then `last`, whose answer is `drawn` before
        any of theirs lands."""
        if not late:
            last(self.page)
            return

        (held, act), *rest = late
        self.race(
            held,
            lambda: act(self.page),
            lambda: self._press_in_turn(rest, last, drawn),
            drawn,
        )

    def _reloads(self, _page):
        self.send_reload()

    def _seed_four_years(self):
        for year in (1996, 1997, 1998, 1999):
            DrinkFactory(date=date(year, 1, 1), stdav=5)

    # a chart's layers are read back to front
    @parameterized.expand(
        [
            (
                "history_button_over_button",
                HISTORY,
                "/drinks/history/",
                [("/compare/3/", _presses("compare/3"))],
                _presses("compare/7"),
                (["1996", "1997", "1998", "1999"], []),
            ),
            (
                "history_form_over_button",
                HISTORY,
                "/drinks/history/",
                [("/compare/3/", _presses("compare/3"))],
                _filters("compare-form", {"year1": 1996, "year2": 1999}),
                (["1996", "1999"], []),
            ),
            (
                "history_button_over_form",
                HISTORY,
                "/drinks/history/",
                [
                    (
                        "/compare/",
                        _filters("compare-form", {"year1": 1996, "year2": 1999}),
                    )
                ],
                _presses("compare/3"),
                (["1997", "1998", "1999"], []),
            ),
            (
                "history_button_over_load",
                HISTORY,
                "/drinks/",
                [("/compare/2/", _opens("history"))],
                _presses("compare/3"),
                (["1997", "1998", "1999"], []),
            ),
            # htmx forgets the second once the first has ended
            (
                "history_third_over_two",
                HISTORY,
                "/drinks/history/",
                [
                    ("/compare/3/", _presses("compare/3")),
                    ("/compare/7/", _presses("compare/7")),
                ],
                _filters("compare-form", {"year1": 1996, "year2": 1999}),
                (["1996", "1999"], []),
            ),
            # a button's second press waits in no queue of its own
            (
                "history_button_over_a_double_press",
                HISTORY,
                "/drinks/history/",
                [("/compare/7/", _presses_twice("compare/7"))],
                _presses("compare/3"),
                (["1997", "1998", "1999"], []),
            ),
            # the refused form leaves the chart it found, its error in sight
            (
                "history_refused_form_over_button",
                HISTORY,
                "/drinks/history/",
                [("/compare/3/", _presses("compare/3"))],
                _filters("compare-form", {"year1": 1980, "year2": 1999}),
                (["1998", "1999"], ["1980 metais įrašų nėra."]),
            ),
            (
                "typical_year_button_over_button",
                TYPICAL_YEAR,
                "/drinks/habits/",
                [("/typical_year/3/", _presses("typical_year/3"))],
                _presses("typical_year/2"),
                (["Apjungti 1998–1999 m.", "1999"], []),
            ),
            (
                "typical_year_clear_over_button",
                TYPICAL_YEAR,
                "/drinks/habits/",
                [("/typical_year/3/", _presses("typical_year/3"))],
                lambda page: page.get_by_role("button", name="Išvalyti").click(),
                (["1999"], []),
            ),
            (
                "typical_year_form_over_button",
                TYPICAL_YEAR,
                "/drinks/habits/",
                [("/typical_year/3/", _presses("typical_year/3"))],
                _filters("typical-year-form", {"year_from": 1996, "year_to": 1998}),
                (["Apjungti 1996–1998 m.", "1999"], []),
            ),
            (
                "typical_year_button_over_form",
                TYPICAL_YEAR,
                "/drinks/habits/",
                [
                    (
                        "/typical_year/",
                        _filters(
                            "typical-year-form", {"year_from": 1996, "year_to": 1998}
                        ),
                    )
                ],
                _presses("typical_year/2"),
                (["Apjungti 1998–1999 m.", "1999"], []),
            ),
            (
                "typical_year_button_over_load",
                TYPICAL_YEAR,
                "/drinks/",
                [("/typical_year/", _opens("habits"))],
                _presses("typical_year/2"),
                (["Apjungti 1998–1999 m.", "1999"], []),
            ),
            (
                "typical_year_refused_form_over_button",
                TYPICAL_YEAR,
                "/drinks/habits/",
                [("/typical_year/3/", _presses("typical_year/3"))],
                _filters("typical-year-form", {"year_from": 1980, "year_to": 1999}),
                (["1999"], ["1980 metais įrašų nėra."]),
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_the_last_press_decides_the_chart(
        self, _, container, page, late, last, expected
    ):
        self._seed_four_years()
        self.open(page)

        self._press_in_turn(
            late,
            last,
            CHART_REDRAWN.format(container),
        )

        drawn = self.read_chart(
            container,
            "return [...new Set(c.series.map("
            "s => String(s.name).split(' · ').pop()))];",
        )
        errors = [
            error.inner_text()
            for error in self.page.locator("#tab_content .invalid-feedback").all()
            if error.is_visible()
        ]
        assert (drawn, errors) == expected

    # the first's end must not let the second go unwatched; the Tab reload carries its
    # hx-sync itself, a Tab takes it from the row
    @parameterized.expand(
        [
            ("tabs", ("/drinks/trends/", "trends"), ("/drinks/risk/", "risk")),
            ("reloads", ("/drinks/index/", "reload"), ("/drinks/index/", "reload")),
        ]
    )
    def test_the_last_tab_pressed_opens_over_two_late_ones(self, _, *late):
        self.open("/drinks/")

        self._press_in_turn(
            [
                (url, self._reloads if tab == "reload" else _opens(tab))
                for url, tab in late
            ],
            _opens("data"),
            TAB_REDRAWN,
        )

        assert (
            self.page.evaluate(
                "() => document.querySelector('#tab-reload').getAttribute('hx-get')"
            )
            == "/drinks/data/"
        )

    # a 500 page carries a title of its own
    def test_a_refused_tab_press_leaves_the_title(self):
        self.open("/drinks/data/")
        self.click_tab("trends")
        self.page.route(
            "**/drinks/risk/",
            lambda route: route.fulfill(
                status=500,
                content_type="text/html",
                body="<title>-YYY-</title><p>-XXX-</p>",
            ),
            times=1,
        )

        self.click_tab("risk")

        assert self.page.title() == "Gėrimai | Tendencijos"

    # sent after the save's reload, the pressed Tab's load has read the saved row
    def test_a_tab_pressed_over_a_reload_is_loaded_once(self):
        self.open("/drinks/")
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self._press_in_turn(
            [("/drinks/index/", self._reloads)],
            _opens("risk"),
            TAB_REDRAWN,
        )

        assert asked == [
            f"{self.live_server_url}/drinks/{tab}/" for tab in ("index", "risk")
        ]

    # the chart's end is no end of the Tab's own load
    @time_machine.travel("1999-06-15")
    def test_a_chart_drawn_as_a_tab_loads_leaves_the_tab_loaded_once(self):
        self._seed_four_years()
        self.open("/drinks/history/")
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))
        chart = self.hold_request(
            "/drinks/compare/3/", lambda: _presses("compare/3")(self.page)
        )
        self.hold_request("/drinks/history/", self.send_reload)

        self.race(
            "/drinks/risk/",
            lambda: _opens("risk")(self.page),
            chart.continue_,
            CHART_REDRAWN.format(HISTORY),
        )

        assert asked.count(f"{self.live_server_url}/drinks/risk/") == 1

    # this page's reload sends no fields for the chart to change
    @time_machine.travel("1999-06-15")
    def test_a_chart_pressed_during_a_saves_reload_leaves_it_running(self):
        self._seed_four_years()
        self.open("/drinks/history/")
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self.race(
            "/drinks/history/",
            self.send_reload,
            lambda: _presses("compare/3")(self.page),
            CHART_REDRAWN.format(HISTORY),
        )

        assert asked.count(f"{self.live_server_url}/drinks/history/") == 1

    # an answer that is no Tab, drawn in its place: nothing is left to mark
    def test_a_page_without_a_tab_drawn_into_the_tab_throws_nothing(self):
        errors = self.watch_page_errors()
        self.open("/drinks/data/")
        self.page.route(
            "**/drinks/risk/",
            lambda route: route.fulfill(content_type="text/html", body="<p>-YYY-</p>"),
            times=1,
        )

        self.click_tab("risk")

        assert (self.page.locator("#tab_content > p").is_visible(), errors) == (
            True,
            [],
        )

    @parameterized.expand(FAILED_POSTS)
    def test_a_failed_tab_press_leaves_the_address_and_the_open_mark(self, _, fail):
        self.open("/drinks/data/")
        self.page.route("**/drinks/risk/", fail, times=1)

        self.click_tab("risk")
        self.wait_two_frames()

        assert self.page.evaluate(
            "() => [location.pathname,"
            " [...document.querySelectorAll('[role=tab].active')].map(tab => tab.id),"
            " document.querySelector('#tab_content').getAttribute('aria-labelledby')]"
        ) == ["/drinks/data/", ["tab-data"], "tab-data"]

    # an overtaken load still out would hold the scrim over the open Tab
    def test_the_loader_goes_with_the_last_tab_drawn(self):
        self.open("/drinks/")
        held = []
        for tab in ("trends", "risk"):
            self.page.route(f"**/drinks/{tab}/", lambda route: held.append(route))

        for tab in ("trends", "risk", "data"):
            self.page.locator(f"#tab-{tab}").evaluate("tab => tab.click()")
            self.wait_two_frames()
        self.page.locator('#tab-reload[hx-get="/drinks/data/"]').wait_for(
            state="attached"
        )
        self.wait_two_frames()
        loading = self.page.locator("#indicator.htmx-request").count()
        for route in held:
            route.continue_()

        assert loading == 0

    # a chart's queue is not the Tab's: its press leaves the Tab's load running
    @time_machine.travel("1999-06-15")
    def test_a_tab_opens_over_a_chart_pressed_after_it(self):
        self._seed_four_years()
        self.open("/drinks/history/")

        self.race(
            "/drinks/data/",
            lambda: _opens("data")(self.page),
            lambda: _presses("compare/3")(self.page),
            f"() => !!document.querySelector('#{HISTORY}"
            " .highcharts-container:not([data-old])')",
        )

        assert self.page.locator(f"#{HISTORY}").count() == 0

    # the old answer's form is swapped in by id, so it would land in the new Tab
    @time_machine.travel("1999-06-15")
    def test_a_reloaded_tab_keeps_its_own_years(self):
        self._seed_four_years()
        self.open("/drinks/habits/")

        self.race(
            "/typical_year/3/",
            lambda: _presses("typical_year/3")(self.page),
            lambda: _opens("habits")(self.page),
            f"() => !!document.querySelector('#{TYPICAL_YEAR}"
            " .highcharts-container:not([data-old])')",
        )

        assert [
            self.page.locator(f"#typical-year-form [name={field}]").input_value()
            for field in ("year_from", "year_to")
        ] == ["1996", "1999"]

    # a swap redraws the form, the focused button in it
    @parameterized.expand(
        [
            ("history", "/drinks/history/", "compare-form", "compare-filter"),
            (
                "typical_year",
                "/drinks/habits/",
                "typical-year-form",
                "typical-year-filter",
            ),
        ]
    )
    @time_machine.travel("1999-06-15")
    def test_a_filter_keeps_the_focus(self, _, page, form, button):
        DrinkFactory(date=date(1998, 1, 1))
        self.open(page)

        self.page.locator(f"#{form} [type=submit]").press("Enter")
        self.wait_until_idle()

        assert self.page.evaluate("() => document.activeElement.id") == button


@pytest.mark.webtest
class DrinksLimitRule(Browser):
    # 365 Std Av of beer (200 ml) on 1 January: January's 73 000 ml over 31 days lift
    # the Overview's axis over the Limit of 150; over 1999's 365 days the average is 200
    @parameterized.expand(
        [
            ("lt", "trends", "chart-trend-container", "beer", 1, False, []),
            (
                "lt",
                "trends",
                "chart-trend-container",
                "beer",
                1,
                True,
                [[0, 150, "Riba: 150"]],
            ),
            (
                "lt",
                "index",
                "chart-overview-container",
                "beer",
                365,
                False,
                [[0, 200, "Vidurkis: 200"]],
            ),
            (
                "lt",
                "index",
                "chart-overview-container",
                "beer",
                365,
                True,
                [[0, 150, "Riba: 150"], [0, 200, "Vidurkis: 200"]],
            ),
            (
                "lt",
                "index",
                "chart-overview-container",
                "beer",
                1825,
                False,
                [[0, 1000, "Vidurkis: 1.000"]],
            ),
            # Std Av keeps its decimal: 150 ml of beer is 0.75, 365 over 365 days 1
            (
                "lt",
                "index",
                "chart-overview-container",
                "stdav",
                365,
                True,
                [[0, 0.75, "Riba: 0,8"], [0, 1, "Vidurkis: 1,0"]],
            ),
            (
                "en",
                "index",
                "chart-overview-container",
                "stdav",
                365,
                True,
                [[0, 0.75, "Limit: 0.8"], [0, 1, "Average: 1.0"]],
            ),
            (
                "en",
                "index",
                "chart-overview-container",
                "beer",
                1825,
                False,
                [[0, 1000, "Average: 1,000"]],
            ),
        ]
    )
    def test_a_chart_draws_its_rules_the_limit_only_with_a_drink_target(
        self, lang, tab, container, drink_type, stdav, has_target, expected
    ):
        DrinkFactory(date=date(1999, 1, 1), option="beer", stdav=stdav)
        if has_target:
            DrinkTargetFactory(year=1999, quantity=150)
        # after the factories, which write the journal's language
        Journal.objects.update(lang=lang)
        self.open(f"/drinks/drink_type/{drink_type}/")
        self.click_tab(tab)

        # a rule's axis, level and label; a chart its script never drew reads
        # undefined, not a chart with no rules
        drawn = self.read_chart(
            container,
            "return c && c.yAxis.flatMap((axis, i) => axis.plotLinesAndBands"
            "  .filter(line => line.label)"
            "  .map(line => [i, line.options.value, line.label.element.textContent]));",
        )
        assert drawn == expected


@pytest.mark.webtest
class DrinksRuleRoom(Browser):
    # a chart's rows: figures under its rule, where the axis ended below the rule or on
    # it, then one past it, where the axis ends as the figure asks
    @parameterized.expand(
        [
            ("habits", "chart-weekday-container", 1, 1, 3, 8),
            ("habits", "chart-weekday-container", 1, 1, 5, 8),
            ("habits", "chart-weekday-container", 1, 1, 8, 10),
            ("trends", "chart-trend-container", 0, 1, 1, 165),
            # 8000 ml over 30 days, 267, and the axis' 2 % of padding over it
            ("trends", "chart-trend-container", 0, 1, 40, 272.3),
            ("risk", "chart-weekly-container", 0, 1, 5, 30),
            ("risk", "chart-weekly-container", 0, 1, 45, 50),
            ("risk", "chart-heavy-container", 0, 1, 5, 8),
            ("risk", "chart-heavy-container", 0, 5, 7, 8),
            ("risk", "chart-heavy-container", 0, 10, 7, 12),
        ]
    )
    def test_an_axis_ends_over_its_rule(self, tab, container, axis, days, stdav, end):
        for day in range(4, 4 + days):
            DrinkFactory(date=date(1999, 1, day), option="beer", stdav=stdav)
        DrinkTargetFactory(year=1999, quantity=150)
        self.open("/drinks/")
        self.click_tab(tab)

        drawn = self.read_chart(container, "return c.yAxis[args[0]].max;", axis)
        assert round(drawn, 1) == end


@pytest.mark.webtest
class DrinksChartTooltip(Browser):
    # Monday 4 January 1999: 4 Std Av; 5 and 6 January 1998: 7 each. 1 of 1999's 52
    # Mondays, 1 of January's 31 days; pooled, 3 of 62 days, 18 Std Av over those 3
    @parameterized.expand(
        [
            (
                "one_layer",
                "chart-weekday-container",
                {
                    "category": "Pirmadienis",
                    "series": [
                        ["Vartojimo dienų dalis", 1.9],
                        ["Vienai vartojimo dienai", 4],
                    ],
                    "axes": ["%", "Std Av"],
                    "rules": [HEAVY_DAY],
                    "tooltip": [
                        "Pirmadienis",
                        "● Vartojimo dienų dalis: 1,9 %",
                        "● Vienai vartojimo dienai: 4 Std Av",
                    ],
                },
            ),
            (
                "two_layers",
                "chart-typical-year-container",
                {
                    "category": "Sausis",
                    "series": [
                        ["Vartojimo dienų dalis · 1999", 3.2],
                        ["Vartojimo dienų dalis · Apjungti 1998–1999 m.", 4.8],
                        ["Vienai vartojimo dienai · 1999", 4],
                        ["Vienai vartojimo dienai · Apjungti 1998–1999 m.", 6],
                    ],
                    "axes": ["%", "Std Av"],
                    "rules": [HEAVY_DAY],
                    "tooltip": [
                        "Sausis",
                        "1999",
                        "● Vartojimo dienų dalis: 3,2 %",
                        "● Vienai vartojimo dienai: 4 Std Av",
                        "Apjungti 1998–1999 m.",
                        "● Vartojimo dienų dalis: 4,8 %",
                        "● Vienai vartojimo dienai: 6 Std Av",
                    ],
                },
            ),
        ]
    )
    def test_a_profile_reads_each_layer(self, _, container, expected):
        for day, stdav in (
            (date(1999, 1, 4), 4),
            (date(1998, 1, 5), 7),
            (date(1998, 1, 6), 7),
        ):
            DrinkFactory(date=day, stdav=stdav)
        self.open("/drinks/")
        self.click_tab("habits")
        self.page.locator("[hx-get='/drinks/typical_year/all/']").click()
        self.wait_until_idle()

        assert self.read_chart(container, FIRST_READING) == expected

    # the same Monday, 1 of 1999's 52
    def test_a_profile_reads_the_decimal_mark_of_the_journals_language(self):
        DrinkFactory(date=date(1999, 1, 4), stdav=4)
        Journal.objects.update(lang="en")
        self.open("/drinks/")
        self.click_tab("habits")

        tooltip = self.read_chart("chart-weekday-container", FIRST_READING)["tooltip"]

        assert tooltip == [
            "Monday",
            "● Drinking-day rate: 1.9 %",
            "● Per drinking day: 4 Std Av",
        ]

    # over January's 31 days: 186 Std Av of beer is 37 200 ml, 1200 a day and 74.4
    # bottles of 500 ml; 46.5 Std Av is 1.5 a day
    @parameterized.expand(
        [
            (
                "beer",
                186,
                ["Alkoholio kiekis per dieną, ml: 1.200 ml", "Kiekis: 74,4"],
            ),
            (
                "stdav",
                46.5,
                ["Alkoholio kiekis per dieną, Std Av: 1,5 Std Av", "Kiekis: 46,5"],
            ),
        ]
    )
    def test_the_overview_reads_its_month(self, drink_type, stdav, figures):
        DrinkFactory(date=date(1999, 1, 1), option="beer", stdav=stdav)
        self.open(f"/drinks/drink_type/{drink_type}/")

        tooltip = self.read_chart(
            "chart-overview-container",
            f"{TOOLTIP_ON_THE_FIRST} return {TOOLTIP_LINES};",
        )

        assert tooltip == ["Sausis", *figures]

    # 6 Std Av on the first day, 1200 ml of beer, a 30th and a 7th of it its averages; a
    # Limit of 0,8 Std Av. The 7-day average starts hidden, so the tooltip leaves it out
    @parameterized.expand(
        [
            (
                "beer",
                {
                    "category": "01-01",
                    "series": [
                        ["30 dienų vidurkis", 40],
                        ["7 dienų vidurkis", 171],
                        ["Per dieną", 1200],
                    ],
                    "axes": ["ml", "Per dieną, ml"],
                    "rules": ["Riba: 160"],
                    "tooltip": [
                        "1999-01-01",
                        "Per dieną: 1.200 ml",
                        "30 dienų vidurkis: 40 ml",
                    ],
                },
            ),
            (
                "stdav",
                {
                    "category": "01-01",
                    "series": [
                        ["30 dienų vidurkis", 0.2],
                        ["7 dienų vidurkis", 0.9],
                        ["Per dieną", 6],
                    ],
                    "axes": ["Std Av", "Per dieną, Std Av"],
                    "rules": ["Riba: 0,8"],
                    "tooltip": [
                        "1999-01-01",
                        "Per dieną: 6,0 Std Av",
                        "30 dienų vidurkis: 0,2 Std Av",
                    ],
                },
            ),
        ]
    )
    def test_trend_reads_each_series(self, drink_type, expected):
        DrinkFactory(date=date(1999, 1, 1), option="beer", stdav=6)
        DrinkTargetFactory(year=1999, quantity=160, drink_type="beer")
        self.open(f"/drinks/drink_type/{drink_type}/")
        self.click_tab("trends")

        assert self.read_chart("chart-trend-container", FIRST_READING) == expected

    @parameterized.expand(
        [
            # the weeks of 4 January, 1 February and 1 March
            (
                "chart-weekly-container",
                [1, 5, 9],
                [
                    [
                        "1999-01-04 – 1999-01-10",
                        "Savaitės vartojimas: 7,0 Std Av",
                        "chart-tip--data",
                    ],
                    [
                        "1999-02-01 – 1999-02-07",
                        "Savaitės vartojimas: 14,0 Std Av",
                        "",
                    ],
                    [
                        "1999-03-01 – 1999-03-07",
                        "Savaitės vartojimas: 49,0 Std Av",
                        "chart-tip--harm",
                    ],
                ],
            ),
            # January, February and March
            (
                "chart-heavy-container",
                [0, 1, 2],
                [
                    ["Sausis", "Rizikingo vartojimo dienos: 3", "chart-tip--data"],
                    ["Vasaris", "Rizikingo vartojimo dienos: 4", ""],
                    ["Kovas", "Rizikingo vartojimo dienos: 7", "chart-tip--harm"],
                ],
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
            # the open tooltip's lines, and the band's class around its figure
            "return c && args[0].map(i => {"
            "  c.tooltip.refresh(c.series[0].points[i]);"
            f" const figure = {TOOLTIP_SPAN}.querySelector('b');"
            "  const classes = [...figure.parentElement.classList];"
            f" return [...{TOOLTIP_LINES},"
            "    classes.find(name => name.startsWith('chart-tip--')) || ''];"
            "});",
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
