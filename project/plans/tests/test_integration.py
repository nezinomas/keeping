import pytest
import time_machine
from django.urls import reverse

from ...core.tests.browser import Browser

pytestmark = pytest.mark.django_db


@pytest.mark.webtest
class Plans(Browser):
    def _press_add_day_plan(self):
        self.page.locator(
            f'.quick-add__pill[hx-get="{reverse("plans:day_new")}"]'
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
