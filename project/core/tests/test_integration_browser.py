import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlparse

import pytest
from django.conf import settings
from django.urls import reverse, reverse_lazy
from parameterized import parameterized
from playwright.sync_api import BrowserContext, expect
from playwright.sync_api._generated import Tracing  # no public import

from ...bookkeeping.tabs import INDEX_TABS
from ...expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ...incomes.models import IncomeType
from ...incomes.tests.factories import IncomeTypeFactory
from ...users.models import User
from . import browser
from .utils import LOG_OUT, NOT_OPENED, NOT_SAVED, STALE, UNSURE

TWO_TABLES = "<table></table><table></table>"


@pytest.mark.webtest
class ChartElement(browser.Browser):
    def test_a_read_that_returns_no_element_raises(self):
        self.open_at(INDEX_TABS["charts"].url, 1500)

        with pytest.raises(ValueError, match="returns no element"):
            self.chart_element("chart-balance-container", "return 0;")


@pytest.mark.webtest
class OneTable(browser.Browser):
    # a pinned head's scripts are strict as a locator: a selector matching no table
    # or two raises, so a wrong one never reads as "not pinned"
    @parameterized.expand(
        [
            (f"{script_name}_{name}", script, tables, f"table matches {count}")
            for script_name, script in (
                ("pinned", browser.PINNED),
                ("scroll", browser.SCROLL_PAST_THE_TOP_OF),
            )
            for name, tables, count in (("none", "", 0), ("two", TWO_TABLES, 2))
        ]
    )
    def test_a_selector_matching_no_table_or_two_raises(self, _, script, tables, error):
        self.page.set_content(tables)

        with pytest.raises(browser.PlaywrightError, match=error):
            self.page.evaluate(script, "table")


@pytest.mark.webtest
class LogOut(browser.Browser):
    @parameterized.expand(
        [
            ("user_menu", 1500, 900, "#main-nav", lambda: User.objects.get().username),
            ("phone_menu", 360, 900, "#phone-menu", lambda: "Meniu"),
            # the sheet is taller than the screen, so its foot is scrolled to
            ("phone_on_its_side", 640, 360, "#phone-menu", lambda: "Meniu"),
        ]
    )
    def test_a_menus_log_out_lands_on_the_login_page(
        self, _, width, height, menu, opener
    ):
        self.open("/")
        self.page.set_viewport_size({"width": width, "height": height})
        self.page.get_by_role("button", name=opener(), exact=True).click()
        self.page.locator(menu).get_by_role("button", name=LOG_OUT).click()
        # a wait for the post's redirect: an AssertionError when nothing posts
        expect(self.page).not_to_have_url(f"{self.live_server_url}/")

        assert urlparse(self.page.url).path == reverse("users:login")


@pytest.mark.webtest
class BackToAPage(browser.Browser):
    def _press_a_tab_logged_out(self):
        # answered 204, the login page never opens, and the page stays as Back finds it
        self.page.route("**/login/**", lambda route: route.fulfill(status=204))
        self.page.context.clear_cookies()
        with self.page.expect_request("**/login/**"):
            self.page.locator("#tab-funds").click()

    def _press_a_tab(self):
        self.click_tab("funds")

    @parameterized.expand(
        [
            ("left_loading", _press_a_tab_logged_out, True, 1),
            ("left_idle", _press_a_tab, True, 0),
            ("shown_first", _press_a_tab_logged_out, False, 0),
        ]
    )
    def test_back_to_a_page_reloads_one_left_loading(
        self, _, press, persisted, reloads
    ):
        self.open("/")
        press(self)
        loads = []
        self.page.route(
            self.page.url,
            lambda route: (loads.append(route.request.url), route.fulfill(status=204)),
        )

        # the webtests' Chrome keeps no page for Back
        self.page.evaluate(
            "(persisted) =>"
            " dispatchEvent(new PageTransitionEvent('pageshow', { persisted }))",
            persisted,
        )
        self.wait_two_frames()

        assert len(loads) == reloads


@pytest.mark.webtest
class StaleToken(browser.Browser):
    def _set_the_csrf_cookie(self, value):
        self.page.context.add_cookies(
            [
                {
                    "name": settings.CSRF_COOKIE_NAME,
                    "value": value,
                    "url": self.live_server_url,
                }
            ]
        )

    def _make_the_token_stale(self):
        self._set_the_csrf_cookie("a" * 32)

    def _fail_each_post(self):
        fail = dict(browser.FAILED_POSTS)["server_error"]
        self.page.route(
            "**/*",
            lambda route: (
                fail(route) if route.request.method == "POST" else route.fallback()
            ),
        )

    def _type_a_journal_title(self):
        self.open("/settings/journal/")
        self.page.locator("#id_title").fill("Typed")

    def _type_an_income_type(self):
        self.open("/incomes/types/")
        self._open_the_type_form()

    def _open_the_type_form(self):
        self.page.locator(
            f'.quick-add__bar [hx-get="{reverse("incomes:type_new")}"]'
        ).click()
        self.wait_until_idle()
        self.page.locator("#id_title").fill("Typed")

    def _save_the_settings(self):
        self.page.locator("#settings-save").click()
        self.wait_until_idle()

    def _save_the_type(self):
        self.page.locator("#_new").click()
        self.wait_until_idle()

    def _leave_the_type_before_its_answer(self):
        save = self.hold_request(
            reverse("incomes:type_new"), self.page.locator("#_new").click
        )
        self.page.keyboard.press("Escape")
        expect(self.page.locator("#mainModal form")).to_have_count(0)
        save.continue_()
        self.wait_until_idle()
        # the form's next load has the same address, and would be held too
        self.page.unroute(f"**{reverse('incomes:type_new')}")

    def _shown(self, selector):
        return [
            line.inner_text()
            for line in self.page.locator(selector).all()
            if line.is_visible()
        ]

    def _journal_title(self):
        return User.objects.get().journal.title

    def _typed(self):
        return [field.input_value() for field in self.page.locator("#id_title").all()]

    @parameterized.expand(
        [
            (
                "outside_the_modal",
                _type_a_journal_title,
                _make_the_token_stale,
                (_save_the_settings, _save_the_settings),
                ([STALE], [], ["Typed"]),
            ),
            (
                "a_server_error",
                _type_a_journal_title,
                _fail_each_post,
                (_save_the_settings,),
                ([], [], ["Typed"]),
            ),
            (
                "in_the_modal",
                _type_an_income_type,
                _make_the_token_stale,
                (_save_the_type,),
                ([], [STALE], ["Typed"]),
            ),
            (
                "a_modal_left_before_its_answer",
                _type_an_income_type,
                _make_the_token_stale,
                (_leave_the_type_before_its_answer,),
                ([STALE], [], []),
            ),
        ]
    )
    def test_a_refused_token_is_named_where_its_form_is(
        self, _, fill, refuse, saves, expected
    ):
        journal_title = self._journal_title()
        fill(self)
        refuse(self)

        for save in saves:
            save(self)

        assert (
            (
                self._shown(".page-stale"),
                self._shown("#mainModal .modal-stale"),
                self._typed(),
            ),
            self._journal_title(),
        ) == (expected, journal_title)

    def _add_a_drink(self):
        self.page.locator(".quick-add__sheet button[type=submit]").click()
        self.wait_until_idle()

    def _open_another_tab(self):
        self.page.locator("#tab-history").evaluate("tab => tab.click()")
        self.wait_until_idle()

    # a load carries no token, so it does not tell the page's is taken again
    @parameterized.expand(
        [
            ("a_save", _add_a_drink, []),
            ("a_load", _open_another_tab, [STALE]),
        ]
    )
    def test_the_strip_goes_once_a_save_is_not_refused(self, _, act, strips):
        # a save that loads the page anew would draw it with no strip
        self.open("/drinks/")
        self.page.locator(".quick-add__pill").click()
        token = next(
            cookie["value"]
            for cookie in self.page.context.cookies()
            if cookie["name"] == settings.CSRF_COOKIE_NAME
        )
        self._make_the_token_stale()
        self._add_a_drink()
        refused = self._shown(".page-stale")
        self._set_the_csrf_cookie(token)

        act(self)

        assert (refused, self._shown(".page-stale")) == ([STALE], strips)

    # a page may hold no form outside the modal, whose save would hide it
    def test_the_strip_goes_once_a_modal_save_is_stored(self):
        self._type_an_income_type()
        self._make_the_token_stale()
        self._leave_the_type_before_its_answer()
        refused = self._shown(".page-stale")

        self._open_the_type_form()
        self._save_the_type()

        assert (
            refused,
            self._shown(".page-stale"),
            self._shown("#mainModal .invalid-feedback"),
            self._typed(),
        ) == ([STALE], [], [], [""])


FAILED_SAVES = [
    *[(name, fail, UNSURE) for name, fail in browser.FAILED_POSTS],
    ("gone", lambda route: route.fulfill(status=404, body="gone"), NOT_SAVED),
]


def _store_then_fail(route):
    route.fetch()
    route.fulfill(status=500, body="error")


@pytest.mark.webtest
class FailedRequest(browser.Browser):
    NEW = reverse_lazy("incomes:type_new")

    def _opener(self, url):
        return self.page.locator(f'#tab_content .lead-cell__link[hx-get="{url}"]')

    def _press_the_pill(self):
        # by script: a line over the page moves the bar as it comes and goes
        self._press_an_opener(self.NEW)

    def _press_an_opener(self, url):
        self.page.locator(f'button[hx-get="{url}"]').first.evaluate(
            "opener => opener.click()"
        )

    def _open_the_form(self, path="/incomes/types/"):
        self.open(path)
        self._press_the_pill()
        self.wait_until_idle()

    def _save(self, title):
        self.page.locator("#id_title").fill(title)
        self.page.locator("#_new").click()
        self.wait_until_idle()

    def _lines(self):
        """The lines in sight: the page's, then the dialog's."""
        return [
            [
                line.inner_text()
                for line in self.page.locator(selector).all()
                if line.is_visible()
            ]
            for selector in (".page-stale", "#mainModal .modal-stale")
        ]

    def _titles(self):
        return list(IncomeType.objects.values_list("title", flat=True))

    @parameterized.expand(FAILED_SAVES)
    def test_a_failed_save_says_so_until_one_is_stored(self, _, fail, line):
        self._open_the_form()
        self.page.route(f"**{self.NEW}", fail, times=1)

        self._save("Typed")
        failed = (
            self._lines(),
            self.page.locator("#id_title").input_value(),
            self._titles(),
        )
        self._save("Typed")

        assert (failed, self._lines(), self._titles()) == (
            ([[], [line]], "Typed", []),
            [[], []],
            ["Typed"],
        )

    def test_a_refused_form_shows_its_own_errors_alone(self):
        self._open_the_form()

        self._save("")

        assert (
            self._lines(),
            self.page.locator("#mainModal .invalid-feedback").count(),
        ) == ([[], []], 1)

    def _leave_a_save(self):
        self.page.locator("#id_title").fill("Typed")
        return self._leave_as_it_saves(self.NEW, "#_new")

    def _leave_as_it_saves(self, url, button):
        """The held request of the open form's save; the next to `url`, its next load,
        is let through."""
        held = []
        # with no route left, a request sent just then hangs
        self.page.route("**/*", lambda route: route.fallback())
        self.page.route(f"**{url}", lambda route: held.append(route), times=1)
        self.page.locator(button).click()
        self._wait_for_route(url, held)
        self.page.keyboard.press("Escape")
        expect(self.page.locator("#mainModal form")).to_have_count(0)
        return held[0]

    def _leave_a_save_that(self, fail, path="/incomes/types/"):
        self._open_the_form(path)
        fail(self._leave_a_save())
        self.wait_until_idle()

    @parameterized.expand(FAILED_SAVES)
    def test_a_save_left_before_it_fails_is_told_on_the_page(self, _, fail, line):
        self._leave_a_save_that(fail)

        assert self._lines() == [[line], []]

    def _save_a_refused_form(self):
        self._press_the_pill()
        self.wait_until_idle()
        self._save("")

    def _store_one(self):
        self._press_the_pill()
        self.wait_until_idle()
        self._save("Typed")

    def _open_one(self):
        self._press_the_pill()
        self.wait_until_idle()

    def _fail_an_opening(self):
        self.page.route("**/*", lambda route: route.fallback())
        self.page.route(f"**{self.NEW}", lambda route: route.abort(), times=1)
        self._open_one()

    def _fail_an_opening_then_open(self):
        self._fail_an_opening()
        self._open_one()

    def _leave_a_gone_one(self):
        self._open_one()
        self._leave_a_save().fulfill(status=404, body="gone")
        self.wait_until_idle()

    def _leave_a_stale_one(self):
        self._open_one()
        self._leave_a_save().fulfill(status=403, body="refused")
        self.wait_until_idle()

    @parameterized.expand(
        [
            ("a_refused_form", _save_a_refused_form, [UNSURE]),
            ("an_opening", _open_one, [UNSURE]),
            ("a_failed_opening", _fail_an_opening, [f"{UNSURE} · {NOT_OPENED}"]),
            ("an_opening_after_it", _fail_an_opening_then_open, [UNSURE]),
            ("another_gone", _leave_a_gone_one, [f"{UNSURE} · {NOT_SAVED}"]),
            ("another_stale", _leave_a_stale_one, [f"{UNSURE} · {STALE}"]),
            ("a_stored_save", _store_one, []),
        ]
    )
    def test_the_pages_line_after(self, _, act, lines):
        self._leave_a_save_that(dict(browser.FAILED_POSTS)["server_error"])

        act(self)

        assert self._lines()[0] == lines

    # it answers as a stored save does, and stores no row of the user's
    def test_the_pages_line_outlives_a_balance_refresh(self):
        fail = dict(browser.FAILED_POSTS)["server_error"]
        self._leave_a_save_that(fail, path="/")

        with self.page.expect_response(
            f"**{reverse('bookkeeping:regenerate_balances')}"
        ):
            self.page.locator("#refresh-accounts").click()
        self.wait_until_idle()

        assert self._lines()[0] == [UNSURE]

    # it answers with a page, as a refused form does
    def test_a_sent_invitation_ends_the_pages_line(self):
        invite = reverse("users:invite")
        self.open("/settings/journal/")
        self._press_an_opener(invite)
        self.wait_until_idle()
        self.page.locator("#id_email").fill("typed@example.com")
        held = self._leave_as_it_saves(invite, "#submit")
        held.fulfill(status=500, body="error")
        self.wait_until_idle()
        failed = self._lines()[0]

        self._press_an_opener(invite)
        self.wait_until_idle()
        self.page.locator("#id_email").fill("typed@example.com")
        self.page.locator("#submit").click()
        self.wait_until_idle()

        assert (failed, self._lines()[0]) == ([UNSURE], [])

    def test_a_late_answer_leaves_the_line_of_a_save_sent_after_it(self):
        self._open_the_form()
        early = self._leave_a_save()
        self._open_one()
        self._leave_a_save().fulfill(status=500, body="error")
        self.wait_two_frames()

        with self.page.expect_response(f"**{self.NEW}"):
            early.continue_()
        self.wait_until_idle()

        assert (self._lines()[0], self._titles()) == ([UNSURE], ["Typed"])

    def _answer_the_next(self, status):
        self.page.route(
            f"**{self.NEW}",
            lambda route: route.fulfill(status=status, body="error"),
            times=1,
        )
        self._save("Typed")

    # the first save may be stored, whatever the next one's answer
    @parameterized.expand(
        [
            (
                "a_gone_one",
                lambda self: self._answer_the_next(404),
                [f"{UNSURE} · {NOT_SAVED}"],
            ),
            (
                "a_stale_one",
                lambda self: self._answer_the_next(403),
                [f"{UNSURE} · {STALE}"],
            ),
            ("a_refused_form", lambda self: self._save(""), [UNSURE]),
            ("another_unsure", lambda self: self._answer_the_next(500), [UNSURE]),
            ("a_stored_one", lambda self: self._save("Typed"), []),
        ]
    )
    def test_the_dialogs_line_after_an_unsure_save_and(self, _, act, line):
        self._open_the_form()
        self._answer_the_next(500)

        act(self)

        assert self._lines() == [[], line]

    def test_an_answer_cut_off_may_be_a_stored_save(self):
        self._open_the_form()
        # a route answers whole or not at all
        self.page.evaluate(
            "() => { window.fetch = async () => new Response(new ReadableStream("
            "{ start: body => body.error(new Error('cut off')) })); }"
        )

        self._save("Typed")

        assert self._lines() == [[], [UNSURE]]

    @staticmethod
    def _hold_enter(page):
        page.keyboard.down("Enter")
        page.locator("#mainModal .modal-stale").wait_for()
        for _ in range(3):
            page.keyboard.down("Enter")

    # the second click after the first one's answer, as a slow hand's lands
    @staticmethod
    def _double_click_the_save(page):
        box = page.locator("#_new").bounding_box()
        page.mouse.click(box["x"] + 5, box["y"] + 5)
        page.locator("#mainModal .modal-stale").wait_for()
        # the line may have moved the button
        box = page.locator("#_new").bounding_box()
        page.mouse.move(box["x"] + 5, box["y"] + 5)
        page.mouse.down(click_count=2)
        page.mouse.up(click_count=2)

    # the row may be stored by the first answer, and again by each press after it
    @parameterized.expand(
        [
            ("held_enter", _hold_enter),
            ("double_click", _double_click_the_save),
        ]
    )
    def test_one_press_sends_a_failing_save_once(self, _, press):
        self._open_the_form()
        self.page.locator("#id_title").fill("Typed")
        posts = []

        def fail(route):
            posts.append(route.request.method)
            route.fulfill(status=500, body="error")

        self.page.route(f"**{self.NEW}", fail)

        press(self.page)
        self.wait_until_idle()

        assert posts == ["POST"]

    def _press_close_with(self, title):
        self.page.locator("#id_title").fill(title)
        self.page.locator("#_close").click()
        self.wait_until_idle()

    def _refuse_the_next(self):
        self._press_close_with("")

    # the line sends the user to the list, which must hold what was stored
    @parameterized.expand(
        [("at_once", lambda self: None), ("after_a_refused_one", _refuse_the_next)]
    )
    def test_the_list_is_read_anew_once_an_unsure_edit_is_left(self, _, act):
        url = reverse("incomes:type_update", args=[IncomeTypeFactory(title="Old").pk])
        self.open("/incomes/types/")
        self._opener(url).click()
        self.wait_until_idle()
        self.page.route(f"**{url}", _store_then_fail, times=1)
        self._press_close_with("Newer")
        act(self)

        self.page.keyboard.press("Escape")
        self.wait_until_idle()

        row = self._opener(url)
        assert (row.is_visible(), row.inner_text()) == (True, "Newer")

    def test_the_list_is_read_once_when_an_unsure_edit_is_then_stored(self):
        url = reverse("incomes:type_update", args=[IncomeTypeFactory(title="Old").pk])
        self.open("/incomes/types/")
        self._opener(url).click()
        self.wait_until_idle()
        self.page.route(f"**{url}", _store_then_fail, times=1)
        self._press_close_with("Newer")
        reads = []
        self.page.on(
            "request",
            lambda r: reads.append(r.url) if "/incomes/types/" in r.url else None,
        )

        self._press_close_with("Newer")

        assert len(reads) == 1

    def test_the_list_waits_for_the_network_to_be_read_anew(self):
        self._open_the_form()
        self.page.context.set_offline(True)
        self._save("Typed")
        self.page.keyboard.press("Escape")
        self.wait_until_idle()
        # as if its answer alone was lost
        stored = IncomeTypeFactory(title="Typed")

        self.page.context.set_offline(False)
        self.wait_until_idle()

        url = reverse("incomes:type_update", args=[stored.pk])
        assert self._opener(url).count() == 1

    @parameterized.expand(browser.FAILED_POSTS)
    def test_a_failed_opening_says_so_until_one_opens(self, _, fail):
        self.open("/incomes/types/")
        self.page.route(f"**{self.NEW}", fail, times=1)

        self._press_the_pill()
        self.wait_until_idle()
        failed = (self._lines(), self.page.locator("#mainModal form").count())
        self._press_the_pill()
        self.wait_until_idle()

        assert (
            failed,
            self._lines(),
            self.page.locator("#mainModal form").count(),
        ) == (([[NOT_OPENED], []], 0), [[], []], 1)

    @parameterized.expand(browser.FAILED_POSTS)
    def test_a_failed_opening_a_newer_press_overtook_says_nothing(self, _, fail):
        url = reverse("incomes:type_update", args=[IncomeTypeFactory(title="Old").pk])
        self.open("/incomes/types/")
        held = self.hold_request(url, self._opener(url).click)
        self._press_the_pill()
        self.page.locator("#mainModal form").wait_for()

        fail(held)
        self.wait_until_idle()

        assert self._lines() == [[], []]

    # a form opened tells nothing of the token
    def test_a_stale_line_outlives_an_opening(self):
        self._open_the_form()
        self.page.locator("#id_title").fill("Typed")
        held = self.hold_request(str(self.NEW), self.page.locator("#_new").click)
        self.page.keyboard.press("Escape")
        held.fulfill(status=403, body="refused")
        self.wait_until_idle()
        self.page.unroute(f"**{self.NEW}")

        self._press_the_pill()
        self.page.locator("#mainModal form").wait_for()
        self.wait_until_idle()

        assert self._lines() == [[STALE], []]


# the pills of the bar at the page's foot, in sight alone
BAR_PILLS = """() => [...document.querySelectorAll(
        '.quick-add__bar :is(.quick-add__pill, .quick-add__phone-pill)')]
    .filter(pill => pill.checkVisibility())
    .map(pill => pill.textContent.trim())"""


@pytest.mark.webtest
class QuickAddBar(browser.Browser):
    @parameterized.expand(
        [
            ("a_phone", "/books/", 767, ["Išlaidas", "Gėrimą"]),
            ("a_wide_screen", "/books/", 768, ["Pridėti knygą"]),
            (
                "a_phone_with_a_quick_pill",
                "/drinks/",
                767,
                ["Išlaidas", "Įrašyti gėrimą"],
            ),
            (
                "a_wide_screen_with_a_quick_pill",
                "/drinks/",
                768,
                ["Įrašyti gėrimą"],
            ),
        ]
    )
    def test_the_bar_shows_the_pills_of_its_width(self, _, path, width, pills):
        self.open_at(path, width)

        assert self.page.evaluate(BAR_PILLS) == pills


# what the + sheet draws of the page's own adds, in sight alone
OWN_ADDS = """() => {
    const shown = selector => [...document.querySelectorAll(`.launcher__own ${selector}`)]
        .filter(element => element.checkVisibility())
        .map(element => element.textContent.trim());
    return [shown('.launcher__heading'), shown('.quick-add__pill')];
}"""
NO_OWN_ADDS = [[], []]


@pytest.mark.webtest
class PlusSheet(browser.Browser):
    def _open_the_sheet(self, path, *tabs):
        self.open_at(path, 360)
        for tab in tabs:
            self.click_tab(tab)
        self.page.locator(".quick-add__launch").click()
        self.wait_two_frames()

    @parameterized.expand(
        [
            ("listed_alone_on_its_tab", "/savings/", (), NO_OWN_ADDS),
            (
                "the_open_tabs",
                "/savings/",
                ("pensions",),
                [["Šiame puslapyje"], ["Pridėti įmoką"]],
            ),
            ("back_on_a_listed_tab", "/savings/", ("pensions", "savings"), NO_OWN_ADDS),
            ("listed_alone", "/incomes/", (), NO_OWN_ADDS),
            ("no_pill", "/detailed/", (), NO_OWN_ADDS),
            (
                "beside_a_listed_one",
                "/expenses/",
                (),
                [["Šiame puslapyje"], ["Importuoti čekį"]],
            ),
            ("a_pill", "/books/", (), [["Šiame puslapyje"], ["Pridėti knygą"]]),
        ]
    )
    def test_the_sheet_shows_the_open_tabs_own_adds(self, _, path, tabs, expected):
        self._open_the_sheet(path, *tabs)

        assert self.page.evaluate(OWN_ADDS) == expected

    # shut as it is pressed, not as its form comes, or Back brings the sheet up open
    def test_an_own_add_gives_way_to_its_form(self):
        self._open_the_sheet("/savings/", "pensions")
        url = reverse("pensions:new")

        answer = self.hold_request(
            url, self.page.locator(f".launcher__own [hx-get='{url}']").click
        )
        open_as_it_waits = self.page.locator("#launcher").is_visible()
        answer.continue_()
        self.wait_until_idle()

        assert (
            open_as_it_waits,
            self.page.locator("#mainModal form").get_attribute("hx-post"),
        ) == (False, url)

    # the sheet fills the screen under the menu's bar, past its last row
    @parameterized.expand(
        [
            ("close_button", lambda test: test._close_button().click(), False),
            ("its_blank_foot", lambda test: test._press_at(browser.HEIGHT - 5), True),
            ("the_bar_over_it", lambda test: test._press_at(5), False),
            ("a_turn_past_a_phones_width", lambda test: test._widen(), False),
        ]
    )
    def test_an_act_leaves_the_sheet_open_or_shut(self, _, act, is_open):
        self._open_the_sheet("/detailed/")

        act(self)

        assert self.page.locator("#launcher").is_visible() == is_open

    # the key's own repeat goes to what the opening sheet focuses, its close button
    def test_enter_held_on_the_plus_leaves_the_sheet_open(self):
        self.open_at("/detailed/", 360)
        self.page.locator(".quick-add__launch").focus()
        self.page.keyboard.down("Enter")
        self.page.keyboard.down("Enter")
        self.page.keyboard.up("Enter")

        assert self.page.locator("#launcher").is_visible()

    # the second press would land on the page under the shut sheet
    @parameterized.expand(
        [
            ("close_button", "/books/", lambda test: test._close_button()),
            ("own_add", "/books/", lambda test: test._own_add("Pridėti knygą")),
            ("a_link", "/expenses/", lambda test: test._own_add("Importuoti čekį")),
        ]
    )
    def test_a_double_click_ends_where_it_began(self, _, path, button):
        self._open_the_sheet(path)
        # the link stays on the page, whose count would go with it
        self.page.evaluate(
            "() => { window.seconds = 0; document.addEventListener("
            "'click', event => { window.seconds += event.detail === 2;"
            " if (event.target.closest('a')) event.preventDefault(); }); }"
        )

        button(self).dblclick()
        self.wait_until_idle()

        assert self.page.evaluate("() => window.seconds") == 0

    def _close_button(self):
        return self.page.locator("#launcher").get_by_label("Uždaryti")

    def _own_add(self, name):
        return self.page.locator(".launcher__own").get_by_text(name)

    def _press_at(self, y):
        self.page.mouse.click(180, y)

    def _widen(self):
        self.page.set_viewport_size({"width": 900, "height": browser.HEIGHT})
        self.wait_two_frames()


@pytest.mark.webtest
class PhoneMenu(browser.Browser):
    def _open_the_menu(self):
        self.open_at("/detailed/", 360)
        self.page.get_by_role("button", name="Meniu", exact=True).click()

    def test_a_turn_past_a_phones_width_shuts_the_menu(self):
        self._open_the_menu()

        for width in (900, 360):
            self.page.set_viewport_size({"width": width, "height": browser.HEIGHT})
            self.wait_two_frames()

        assert not self.page.locator("#phone-menu").is_visible()

    # the list opens over the menu, whose link then has no focus to take back
    def test_the_launcher_shut_over_the_menu_gives_the_focus_to_its_button(self):
        self._open_the_menu()
        for key in ("Tab", "Control+k"):
            self.page.keyboard.press(key)
        opened = self.page.locator("#launcher").is_visible()
        self.page.keyboard.press("Escape")

        assert (
            opened,
            self.page.evaluate(
                "() => document.activeElement.getAttribute('popovertarget')"
            ),
        ) == (True, "phone-menu")


PHONE_MENU = ("/detailed/", 360, "phone-menu")
CHEVRON = ("/detailed/", browser.WIDTH, "menu-bookkeeping")
UNIT_MENU = ("/drinks/", browser.WIDTH, "drink-type-menu")


# each yields once a press is done
def _hold_enter(button):
    button.focus()
    for _ in range(2):
        button.page.keyboard.down("Enter")
        yield


def _press_enter_twice(button):
    button.focus()
    for _ in range(2):
        button.page.keyboard.press("Enter")
        yield


def _double_click(button):
    button.dblclick()
    yield


def _click_twice(button):
    for _ in range(2):
        button.click()
        yield


@pytest.mark.webtest
class MenuButton(browser.Browser):
    @parameterized.expand(
        [
            ("enter_held_on_the_phones", PHONE_MENU, _hold_enter, [True, True]),
            ("enter_held_on_a_chevron", CHEVRON, _hold_enter, [True, True]),
            ("enter_held_on_the_unit", UNIT_MENU, _hold_enter, [True, True]),
            ("enter_twice", CHEVRON, _press_enter_twice, [True, False]),
            ("double_click_on_the_phones", PHONE_MENU, _double_click, [True]),
            ("double_click_on_a_chevron", CHEVRON, _double_click, [True]),
            ("double_click_on_the_unit", UNIT_MENU, _double_click, [True]),
            ("two_clicks_apart", CHEVRON, _click_twice, [True, False]),
        ]
    )
    def test_a_press_opens_or_shuts_its_menu_once(self, _, place, presses, is_open):
        path, width, menu = place
        self.open_at(path, width)
        button = self.page.locator(f'[popovertarget="{menu}"]')

        assert [self._is_open(menu) for _press in presses(button)] == is_open

    def _is_open(self, menu):
        self.wait_two_frames()
        return self.page.locator(f"#{menu}").is_visible()


@pytest.mark.webtest
class SecondPress(browser.Browser):
    @parameterized.expand(
        [
            ("a_tab", "/", "#tab-funds"),
            ("a_sort", "/expenses/types/", "#types-sort-this_year"),
        ]
    )
    def test_one_back_leaves_what_was_pressed_twice(self, _, path, button):
        ExpenseFactory()
        self.open(path)
        before = self.page.evaluate("() => history.length")

        for _press in range(2):
            self.page.locator(button).click()
            self.wait_until_idle()
        added = self.page.evaluate("() => history.length") - before
        with self.page.expect_event("load"):
            self.page.go_back(wait_until="commit")

        address = self.page.url.removeprefix(self.live_server_url)
        assert (added, address) == (1, path)

    def test_a_tab_pressed_again_draws_a_row_stored_meanwhile(self):
        self.open("/expenses/")
        self.click_tab("types")
        ExpenseFactory(expense_type=ExpenseTypeFactory(title="Vaistai"))

        self.click_tab("types")

        assert self.page.locator("#tab_content").get_by_text("Vaistai").is_visible()


# *Rugpjūtis* takes the room of a section *Liepa* leaves
MONTH_WIDTH = 912

OFTEN = ["Išlaidos", "Pajamos", "Pervedimai", "Gėrimai", "Kiek", "Knygos"]
SELDOM = ["Detali", "Taupymas", "Skolos", "Planai", "Grafikai"]
SELDOM_KEYS = ["detailed", "savings", "debts", "plans", "charts"]

# what shows of the menu's tier that ends in *Daugiau*: its sections, those *Daugiau*
# lists once opened, and the items that hold the open section
MAIN_MENU = """() => {
    const more = document.querySelector('[popovertarget="menu-more"]').parentElement;
    const items = [...more.parentElement.children].filter(item => item.checkVisibility());
    const name = item => item.firstElementChild.textContent.trim();
    const isMarked = item =>
        item.matches('.active, :has(.nav-more > :not([hidden]) > .active)');
    const listed = more.checkVisibility()
        ? [...more.querySelectorAll('.nav-more > :not([hidden])')] : [];
    return {
        bar: items.filter(item => item !== more).map(name),
        more: listed.map(name),
        marked: items.filter(isMarked).map(name),
    };
}"""

# the sections that show in the menu's second tier
FIRST_GROUP = """() => [...document.querySelectorAll('.nav-tier')[1].children]
    .filter(item => item.checkVisibility())
    .map(item => item.firstElementChild.textContent.trim())"""

# an observer's loop reaches `window` alone, not Playwright's `pageerror`
WINDOW_ERRORS = """
window.errors = [];
addEventListener('error', event => window.errors.push(event.message));
"""


@pytest.mark.webtest
class MainMenu(browser.Browser):
    def _menu_at(self, path: str, *widths: int) -> dict[str, list[str]]:
        self.open(path)
        for width in widths:
            self.page.set_viewport_size({"width": width, "height": browser.HEIGHT})
            self.wait_two_frames()
        return self.page.evaluate(MAIN_MENU)

    @parameterized.expand(
        [
            ("all_fit", [1920], False, ["Grafikai"]),
            ("some_fit", [900], True, ["Daugiau"]),
            ("made_wide_again", [900, 1920], False, ["Grafikai"]),
        ]
    )
    def test_daugiau_holds_the_sections_the_bar_has_no_room_for(
        self, _, widths, some_left, marked
    ):
        menu = self._menu_at("/summary/", *widths)

        assert (
            menu["bar"] + menu["more"],
            menu["bar"] != [],
            menu["more"] != [],
            menu["marked"],
        ) == (SELDOM, True, some_left, marked)

    # the second group empty, *Daugiau* ends the first
    @parameterized.expand(
        [
            ("all_fit", "/expenses/", [1920], False, ["Išlaidos"]),
            ("some_fit", "/summary/", [900], True, ["Daugiau"]),
        ]
    )
    def test_a_first_group_too_wide_for_the_window_goes_into_daugiau(
        self, _, path, widths, some_left, marked
    ):
        User.objects.update(menu_sometimes=[])
        self.page.add_init_script(WINDOW_ERRORS)

        menu = self._menu_at(path, *widths)

        assert (
            menu["bar"] + menu["more"],
            menu["bar"] != [],
            menu["more"] != [],
            menu["marked"],
            self.page.evaluate("window.errors"),
        ) == (OFTEN + SELDOM, True, some_left, marked, [])

    def test_the_first_group_follows_the_second_into_daugiau(self):
        User.objects.update(menu_sometimes=["charts"])

        menu = self._menu_at("/", 900)

        often = self.page.evaluate(FIRST_GROUP)
        # the second group's tier holds *Daugiau* alone
        assert (
            menu["bar"],
            often + menu["more"],
            often != [],
            len(menu["more"]) > 1,
        ) == (
            [],
            OFTEN + SELDOM,
            True,
            True,
        )

    # a menu in the page before its script could be painted with every section in it
    def test_the_menu_is_not_in_the_page_before_its_script(self):
        held = []
        self.page.route("**/js/main_menu.js", lambda route: held.append(route))
        self.page.goto(f"{self.live_server_url}/", wait_until="commit")
        # the page is read down to the held script
        self.page.locator('script[src$="/main_menu.js"]').wait_for(state="attached")
        menus = self.page.locator("#main-nav").count()
        held[0].continue_()
        self.wait_until_idle()

        assert (menus, self.page.locator("#main-nav").count()) == (0, 1)

    @parameterized.expand(
        [
            ("the_apps_groups", SELDOM_KEYS),
            ("all_in_the_first", []),
        ]
    )
    def test_a_longer_month_leaves_the_bar_less_room(self, _, sometimes):
        User.objects.update(menu_sometimes=sometimes)
        self.page.add_init_script(WINDOW_ERRORS)
        shown = self._menu_at("/month/days/7/", MONTH_WIDTH)["bar"]

        self.page.locator("#month-step-after").click()
        self.wait_until_idle()
        self.wait_two_frames()

        assert (
            shown != [],
            self.page.evaluate(MAIN_MENU)["bar"],
            self.page.evaluate("window.errors"),
        ) == (True, shown[:-1], [])

    # as a webfont that arrives late does
    def test_a_wider_section_opened_often_leaves_the_bar_less_room(self):
        shown = self._menu_at("/", 900)["bar"]

        self.page.evaluate(
            "() => document.querySelector('#main-nav a[href=\"/books/\"]')"
            ".append(' '.padEnd(12, 'x'))"
        )
        self.wait_two_frames()

        assert (
            shown != [],
            len(self.page.evaluate(MAIN_MENU)["bar"]) < len(shown),
        ) == (
            True,
            True,
        )

    def test_a_section_that_leaves_an_open_daugiau_hands_its_focus_to_the_next(self):
        self._menu_at("/", 800)
        self.page.locator('[popovertarget="menu-more"]').click()
        first, second, *_ = self.page.evaluate(MAIN_MENU)["more"]
        self.page.locator(".nav-more").get_by_role("link", name=first).first.focus()

        self.page.set_viewport_size({"width": 880, "height": browser.HEIGHT})
        self.wait_two_frames()

        assert (
            self.page.evaluate(MAIN_MENU)["more"][0],
            self.page.evaluate("() => document.activeElement.textContent.trim()"),
            self.page.locator(":popover-open").count(),
        ) == (second, second, 1)

    @parameterized.expand(
        [
            # *Grafikai*, whose button is its chevron
            ("a_section", SELDOM_KEYS, 1920, "charts", 900, 0, "Daugiau"),
            ("one_opened_often", ["charts"], 1920, "debts", 900, 0, "Daugiau"),
            ("daugiau", SELDOM_KEYS, 900, "more", 1920, 0, "Grafikai"),
            # its chevron, which has no text
            ("none_when_it_stays", SELDOM_KEYS, 900, "savings", 880, 1, ""),
        ]
    )
    def test_an_item_that_leaves_the_bar_hands_on_its_menus_focus(
        self, _, sometimes, before, menu, after, still_open, focused
    ):
        User.objects.update(menu_sometimes=sometimes)
        self._menu_at("/", before)
        self.page.locator(f'[popovertarget="menu-{menu}"]').click()
        opened = self.page.locator(":popover-open").count()

        self.page.set_viewport_size({"width": after, "height": browser.HEIGHT})
        self.wait_two_frames()

        assert (
            opened,
            self.page.locator(":popover-open").count(),
            self.page.evaluate("() => document.activeElement.textContent.trim()"),
        ) == (1, still_open, focused)


# each launch of a process fails, the second being the next class's: a missing
# headless shell skips its class naming the install, any other failure raises
LAUNCH_TWICE = """
import django
django.setup()
from project.core.tests.browser import Browser
for _ in range(2):
    try:
        Browser.setUpClass()
    except Exception as error:
        print(f"{type(error).__name__}: {str(error).splitlines()[0]}")
"""
SKIPPED = (
    "SkipTest: no Playwright browser: run `uv run playwright install chromium "
    "--only-shell`"
)
CRASH = """
from unittest import mock
from playwright.sync_api import Error
from playwright.sync_api._generated import BrowserType
mock.patch.object(BrowserType, "launch", side_effect=Error("Browser crashed")).start()
"""


@pytest.mark.webtest
class IdleWait(browser.Browser):
    # a request that starts 60 ms after the page went quiet, as a swap's follow-up
    # load does; the wait reads the page only once it has ended
    FOLLOW_UP = """() => setTimeout(() => {
        const request = document.createElement('i');
        request.className = 'htmx-request';
        document.body.append(request);
        setTimeout(() => { request.remove(); window.followUpDone = true; }, 100);
    }, 60)"""

    def test_the_wait_outlasts_a_60_ms_pause_before_a_follow_up_request(self):
        # quiet first: a blank page's first wait polls late, inside the follow-up,
        # hiding the gap
        self.wait_until_idle()
        self.page.evaluate(self.FOLLOW_UP)
        self.wait_until_idle()

        assert self.page.evaluate("() => window.followUpDone === true")


@pytest.mark.webtest
@pytest.mark.parametrize(
    "crash, no_browser, expected",
    [
        pytest.param("", True, [SKIPPED, SKIPPED], id="missing_browser_skips"),
        pytest.param(
            CRASH,
            False,
            ["Error: Browser crashed", "Error: Browser crashed"],
            id="another_error_raises",
        ),
    ],
)
def test_a_failed_launch_reports_on_every_call(tmp_path, crash, no_browser, expected):
    env = {**os.environ}
    if no_browser:
        env["PLAYWRIGHT_BROWSERS_PATH"] = str(tmp_path)
    run = subprocess.run(
        [sys.executable, "-c", crash + LAUNCH_TWICE],
        cwd=browser.TRACES.parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert run.stdout.splitlines() == expected, run.stderr


# pytest collects neither: only BrowserCleanup's tests run their methods, each alone
class RedOrGreen(browser.Browser):
    __test__ = False

    def red(self):
        raise AssertionError("red")

    def green(self):
        pass


class RaisesInSetUp(browser.Browser):
    __test__ = False
    # the call that raises, after the context is made: only a cleanup added at once
    # closes it
    RAISES: tuple[type, str]

    def setUp(self):
        error = RuntimeError("setUp raises once its context is open")
        with mock.patch.object(*self.RAISES, side_effect=error):
            super().setUp()

    def nothing(self):
        pass


class RaisesInNewPage(RaisesInSetUp):
    __test__ = False
    RAISES = (BrowserContext, "new_page")


class RaisesInTracingStart(RaisesInSetUp):
    __test__ = False
    RAISES = (Tracing, "start")


def run_alone(test: unittest.TestCase) -> tuple[int, list[str], list[str]]:
    """(tests run, each failure's and each error's last traceback line), so a class
    that never set up reads as such."""
    result = unittest.TestResult()
    unittest.TestSuite([test]).run(result)
    return (
        result.testsRun,
        [trace.splitlines()[-1] for _, trace in result.failures],
        [trace.splitlines()[-1] for _, trace in result.errors],
    )


@pytest.mark.webtest
class BrowserCleanup(browser.Browser):
    # each inner test flushes the database at its end; these read none after it
    @parameterized.expand(
        [
            ("red", "red", (1, ["AssertionError: red"], []), True),
            ("green", "green", (1, [], []), False),
        ]
    )
    def test_a_trace_is_saved_only_for_a_red(self, _, method, outcome, saved):
        test = RedOrGreen(method)
        trace = self._no_trace_yet(test)

        assert (run_alone(test), trace.exists()) == (outcome, saved)

    @parameterized.expand(
        [("new_page", RaisesInNewPage), ("tracing_start", RaisesInTracingStart)]
    )
    def test_a_raise_in_setup_leaves_no_context_open(self, _, helper):
        test = helper("nothing")
        self._no_trace_yet(test)

        assert (run_alone(test), len(self.playwright_browser.contexts)) == (
            (1, [], ["RuntimeError: setUp raises once its context is open"]),
            # this test's own
            1,
        )

    def _no_trace_yet(self, test: unittest.TestCase) -> Path:
        trace = browser.TRACES / f"{test.id()}.zip"
        trace.unlink(missing_ok=True)
        self.addCleanup(trace.unlink, missing_ok=True)
        return trace


@pytest.mark.webtest
class WatchPageErrors(browser.Browser):
    def test_only_a_throw_after_the_watch_began_is_read(self):
        self.page.set_content("<script>throw new Error('before')</script>")
        errors = self.watch_page_errors()

        self.page.set_content("<script>throw new Error('after')</script>")

        assert errors == ["after"]


@pytest.mark.webtest
class ReflowTo(browser.Browser):
    # a chart drawn before the scrollbar showed is narrowed by it as the page resizes,
    # and takes its box's own width only 200 ms later, as Highcharts' reflow does
    LATE_CHART = """<div id="box"></div><script>
        const chart = { renderTo: document.getElementById("box"), chartWidth: 1264 };
        window.Highcharts = { charts: [chart] };
        addEventListener("resize", () => {
            chart.chartWidth -= 15;
            setTimeout(() => { chart.chartWidth = chart.renderTo.clientWidth; }, 200);
        });
    </script>"""

    def test_the_wait_outlasts_a_redraw_at_another_width(self):
        self.page.set_viewport_size({"width": 1280, "height": 900})
        self.page.set_content(self.LATE_CHART)

        self.reflow_to(360, "box")

        # the page less its body's 8 px margins
        assert self.read_chart("box", "return c.chartWidth;") == 344
