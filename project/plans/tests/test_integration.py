from datetime import datetime

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.browser import TOP_IS_SEEN, Browser
from .factories import DayPlanFactory

pytestmark = pytest.mark.django_db


@pytest.mark.webtest
class Plans(Browser):
    def _press_add_day_plan(self):
        self.page.locator(
            f'.quick-add__bar .quick-add__pill[hx-get="{reverse("plans:day_new")}"]'
        ).click()
        self.wait_until_idle()

    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_year_picker_opens_inside_the_modal(self):
        self.open(reverse("plans:index"))
        self._press_add_day_plan()
        # opened twice: the first form's picker is not left behind
        self.page.keyboard.press("Escape")
        self._press_add_day_plan()
        year = self.page.locator("#id_year")
        year.fill("1999")

        year.click()
        dialogs = [
            picker.evaluate("picker => picker.closest('dialog')?.id")
            for picker in self.page.locator(".year-picker-dropdown").all()
        ]
        self.page.locator(".year-item").get_by_text("2001", exact=True).click()

        assert (dialogs, year.input_value()) == (["mainModalContainer"], "2001")

    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_year_picker_wears_the_fields_words(self):
        self.open(reverse("plans:index"))
        self._press_add_day_plan()
        year = self.page.locator("#id_year")
        year.fill("1999")

        year.click()

        clear = self.page.locator(".year-picker-clear")
        named = [
            clear,
            self.page.locator(".year-picker-nav.prev"),
            self.page.locator(".year-picker-nav.next"),
            self.page.locator(".year-item.selected"),
        ]
        assert (
            clear.is_visible(),
            clear.inner_text(),
            [control.get_attribute("aria-label") for control in named],
        ) == (
            True,
            "Išvalyti (1999)",
            [
                "Išvalyti pasirinkimą",
                "Ankstesni metai",
                "Vėlesni metai",
                "1999 metai",
            ],
        )

    # the line stands over the fields, above what a short screen shows of the form's end
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_refused_plan_shows_the_line_about_the_whole_form(self):
        self.page.set_viewport_size({"width": 1280, "height": 400})
        self.open(reverse("plans:index"))
        self._press_add_day_plan()
        self.page.locator("#id_year").fill("1999")
        self.page.locator("#mainModalContainer").evaluate(
            "dialog => dialog.scrollTo(0, dialog.scrollHeight)"
        )

        self.page.locator("#_close").click()
        self.wait_until_idle()
        self.wait_two_frames()

        line = self.page.locator("#mainModal .alert:not(.modal-stale)")
        assert (
            line.inner_text(),
            line.is_visible(),
            line.evaluate(TOP_IS_SEEN),
        ) == ("Reikia įvesti bent vieno mėnesio sumą.", True, True)

    def _tap(self, locator):
        # a mouse press on a locked field reaches no listener, a finger's does
        self.cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True})
        box = locator.bounding_box()
        at = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
        for act, points in (("touchStart", [at]), ("touchEnd", [])):
            self.cdp.send(
                "Input.dispatchTouchEvent", {"type": act, "touchPoints": points}
            )
        self.wait_two_frames()

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_plans_locked_year_opens_no_picker_under_a_finger(self):
        DayPlanFactory(year=1999)
        self.open(reverse("plans:index"))
        self.page.locator(".lead-cell__link").first.click()
        self.wait_until_idle()

        self._tap(self.page.locator("#id_year"))

        assert self.page.locator(".year-picker-dropdown:visible").count() == 0

    def _open_a_year_picker(self, year):
        self.open(reverse("plans:index"))
        self._press_add_day_plan()
        field = self.page.locator("#id_year")
        field.fill(year)
        field.click()
        return field

    # after the years, *Clear* where there is a year to clear, else the next field,
    # which has no `aria-label`
    @parameterized.expand(
        [
            ("filled", "1998", ["1998 metai", "Išvalyti pasirinkimą"]),
            ("empty", "", ["1999 metai", "id_january"]),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_years_are_one_tab_stop_after_the_field(self, _, year, expected):
        self.page.clock.set_fixed_time(datetime(1999, 6, 1))
        self._open_a_year_picker(year)

        reached = []
        for _ in range(4):
            self.page.keyboard.press("Tab")
            reached.append(
                self.page.evaluate(
                    "() => document.activeElement.ariaLabel ?? document.activeElement.id"
                )
            )

        assert reached == ["Ankstesni metai", "Vėlesni metai", *expected]

    # twelve years a page, four a row: 1992 to 2003, then on to 2004
    @parameterized.expand(
        [
            (
                "across_pages",
                "1999",
                ["Right", "Right", "Down", "Down", "Left", "Up"],
                "2004",
            ),
            ("past_the_last_year", "2049", ["Right", "Right"], "2050"),
            # a year half typed
            ("before_the_first_year", "19", ["Left", "Right"], "1975"),
            # a digit too many
            ("after_the_last_year", "20261", ["Left"], "2039"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_year_is_picked_by_the_keyboard(self, _, year, arrows, expected):
        field = self._open_a_year_picker(year)
        self.page.locator(".year-item[tabindex='0']").focus()

        for arrow in arrows:
            self.page.keyboard.press(f"Arrow{arrow}")
        self.page.keyboard.press("Enter")

        assert (
            field.input_value(),
            field.evaluate("field => field === document.activeElement"),
            self.page.locator(".year-picker-dropdown").is_visible(),
        ) == (expected, True, False)

    # on a phone the focus would open its keyboard
    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_year_picked_by_a_press_gives_the_field_no_focus(self):
        field = self._open_a_year_picker("1999")

        self.page.locator(".year-item").get_by_text("2001", exact=True).click()

        assert (field.input_value(), self.page.locator("#id_year:focus").count()) == (
            "2001",
            0,
        )

    @parameterized.expand(
        [("filled", "1998", "1998 metai"), ("empty", "", "1999 metai")]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_down_arrow_opens_the_year_picker_on_its_year(self, _, year, expected):
        self.page.clock.set_fixed_time(datetime(1999, 6, 1))
        self.open(reverse("plans:index"))
        self._press_add_day_plan()
        self.page.locator("#id_year").fill(year)

        self.page.locator("#id_year").press("ArrowDown")

        assert self.page.evaluate("() => document.activeElement.ariaLabel") == expected

    # the second keydown is the key's own repeat, on the field the pick gave the focus
    @parameterized.expand(
        [
            ("a_year", ".year-item.selected", "1998"),
            ("clear", ".year-picker-clear", ""),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_enter_held_in_the_year_picker_saves_no_form(self, _, pressed, expected):
        field = self._open_a_year_picker("1998")
        methods = []
        self.page.on("request", lambda request: methods.append(request.method))
        self.page.locator(pressed).focus()

        for _ in range(2):
            self.page.keyboard.down("Enter")
        self.wait_until_idle()

        assert (methods, field.input_value()) == ([], expected)

    @time_machine.travel("1999-1-1 10:11:12")
    def test_escape_held_closes_the_year_picker_and_leaves_its_form(self):
        field = self._open_a_year_picker("1998")
        self.page.locator(".year-item.selected").focus()

        for _ in range(2):
            self.page.keyboard.down("Escape")
        self.wait_two_frames()

        assert (
            self.page.locator(".year-picker-dropdown").is_visible(),
            field.is_visible(),
            self.page.evaluate("() => document.activeElement.id"),
        ) == (False, True, "id_year")

    # the step there is drawn disabled, and a disabled button holds no focus; the held
    # key goes on to the year that takes it
    @parameterized.expand(
        [
            ("last", "2030", "next", "2040 metai"),
            ("first", "1985", "prev", "1974 metai"),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_enter_held_on_a_step_stops_at_the_end_years_and_picks_none(
        self, _, year, step, focused
    ):
        field = self._open_a_year_picker(year)
        self.page.locator(f".year-picker-nav.{step}").focus()

        for _ in range(2):
            self.page.keyboard.down("Enter")

        assert (
            self.page.evaluate("() => document.activeElement.ariaLabel"),
            field.input_value(),
            self.page.locator(".year-picker-dropdown").is_visible(),
        ) == (focused, year, True)

    @time_machine.travel("1999-1-1 10:11:12")
    def test_a_year_typed_over_its_open_picker_is_the_one_chosen(self):
        field = self._open_a_year_picker("2001")

        # on another page
        field.fill("2010")

        chosen = self.page.locator(".year-item[aria-selected=true]")
        assert (chosen.is_visible(), chosen.inner_text()) == (True, "2010")

    def _step_away_and_back(self):
        self.page.locator(".year-picker-nav.next").click()
        self.page.locator(".year-picker-nav.prev").click()

    @parameterized.expand(
        [
            ("empty", "", lambda self: None, []),
            ("no_year", "abc", lambda self: None, []),
            ("filled", "2001", lambda self: None, ["2001"]),
            ("stepped_away_and_back", "", _step_away_and_back, []),
        ]
    )
    @time_machine.travel("1999-1-1 10:11:12")
    def test_the_year_picker_tells_this_year_from_the_chosen(
        self, _, year, act, chosen
    ):
        self.page.clock.set_fixed_time(datetime(1999, 6, 1))
        self._open_a_year_picker(year)

        act(self)

        years = self.page.locator(".year-item")
        assert (
            self.page.locator(".year-picker-dropdown").is_visible(),
            years.and_(self.page.locator("[aria-current=date]")).all_inner_texts(),
            years.and_(self.page.locator("[aria-selected=true]")).all_inner_texts(),
        ) == (True, ["1999"], chosen)
