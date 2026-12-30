from datetime import date
from urllib.parse import urlparse

import pytest
from django.core import mail
from django.urls import reverse
from parameterized import parameterized

from ...books.tests.factories import BookFactory
from ...core.tests.browser import Browser
from ...counts.tests.factories import CountTypeFactory
from ...expenses.models import ExpenseType
from ...expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ...savings.models import SavingType
from ..models import User
from .factories import UserFactory
from .views.utils import delete_url

pytestmark = pytest.mark.django_db


@pytest.mark.webtest
class Invite(Browser):
    def test_a_double_click_sends_one_invitation(self):
        self.open("/settings/users/")
        self.page.locator(
            f'.quick-add__bar [hx-get="{reverse("users:invite")}"]'
        ).evaluate("button => button.click()")
        self.wait_until_idle()
        self.page.locator("#id_email").fill("guest@example.com")

        # both clicks before the first one's answer
        self.page.locator("#submit").evaluate("b => { b.click(); b.click(); }")
        self.wait_until_idle()

        assert [sent.to for sent in mail.outbox] == [["guest@example.com"]]


@pytest.mark.webtest
class SettingsForms(Browser):
    def _save(self):
        self.page.locator("#tab_content form button[type=submit]").click()

    def _posts(self):
        """The url of each POST the page sends from now on."""
        posts = []
        self.page.on(
            "request",
            lambda request: request.method == "POST" and posts.append(request.url),
        )
        return posts

    # `drawn` is always true: a dropped submit draws nothing to wait for
    def test_a_second_submit_while_a_save_is_out_is_dropped(self):
        self.open("/settings/journal/")
        posts = self._posts()

        self.race("/settings/journal/", self._save, self._save, "() => true")

        assert posts == [f"{self.live_server_url}/settings/journal/"]

    def test_a_tab_clicked_while_a_save_is_out_wins(self):
        self.open("/settings/journal/")

        self.race(
            "/settings/journal/",
            self._save,
            lambda: self.page.locator("#tab-users").click(),
            "() => document.querySelector('#tab_content .alert') !== null",
        )

        assert self.page.locator("#tab_content form").count() == 0

    # htmx forgets the second load once the first has ended, and would send the save
    def test_a_save_after_two_tab_presses_is_dropped(self):
        self.open("/settings/journal/")
        posts, held = self._posts(), []
        for tab in ("users", "journal"):
            self.page.route(f"**/settings/{tab}/", lambda route: held.append(route))

        # by script: a held load's scrim takes a real click
        for tab in ("users", "journal"):
            with self.page.expect_request(f"**/settings/{tab}/"):
                self.page.locator(f"#tab-{tab}").evaluate("tab => tab.click()")
            self.wait_two_frames()
        self.page.locator("#tab_content form button[type=submit]").evaluate(
            "button => button.click()"
        )
        self.wait_two_frames()
        for route in held:
            route.continue_()
        self.wait_until_idle()

        assert posts == []

    # Users hears the header's `reload`, Journal's form does not
    def test_a_reload_sent_as_a_form_tab_loads_leaves_the_form(self):
        self.open("/settings/users/")
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self.race(
            "/settings/journal/",
            self.page.locator("#tab-journal").click,
            lambda: self.page.evaluate("() => htmx.trigger(document.body, 'reload')"),
            "() => true",
        )

        assert asked == [f"{self.live_server_url}/settings/journal/"]

    def _press_enter_on_the_button(self):
        self.page.locator("#settings-save").focus()
        self.page.keyboard.press("Enter")

    def _type_a_short_title(self):
        self.page.locator("#id_title").fill("xx")

    def _tick_a_type_deleted_since(self):
        self.page.locator("#id_choices_1").check()
        ExpenseType.objects.get(title="Y").delete()

    @parameterized.expand(
        [
            ("a_title_by_a_click", _type_a_short_title, _save, "id_title"),
            (
                "a_title_by_enter",
                _type_a_short_title,
                _press_enter_on_the_button,
                "id_title",
            ),
            (
                "a_type_by_a_click",
                _tick_a_type_deleted_since,
                _save,
                "id_choices_0",
            ),
        ]
    )
    def test_a_refused_save_focuses_the_first_refused_control(
        self, _, refuse, save, focused
    ):
        ExpenseTypeFactory(title="X")
        ExpenseTypeFactory(title="Y")
        self.open("/settings/journal/")
        self.page.locator("#tab_content form").evaluate("form => form.dataset.old = ''")
        refuse(self)

        save(self)
        self.wait_until_idle()
        self.wait_two_frames()

        assert self.page.evaluate(
            "() => [document.activeElement.id,"
            " 'old' in document.querySelector('#tab_content form').dataset]"
        ) == [focused, False]

    # the launcher saves its forms from any page, each save sending `reload`
    def test_a_reload_leaves_a_half_typed_form_as_it_is(self):
        self.open("/settings/journal/")
        self.page.locator("#id_title").fill("Half typed")

        self.reload_the_tab()

        assert self.page.locator("#id_title").input_value() == "Half typed"


@pytest.mark.webtest
class BackToATab(Browser):
    def test_back_from_another_page_draws_the_whole_page_of_the_tab(self):
        self.open("/settings/")
        self.click_tab("users")
        # the bar's own, not the one in *Daugiau*
        self.page.locator(
            f'#main-nav .nav-tier > div > a[href="{reverse("books:index")}"]'
        ).click()
        self.wait_until_idle()

        self.page.go_back()
        self.wait_until_idle()

        assert urlparse(self.page.url).path == "/settings/users/"
        assert self.page.locator("#main-nav").count() == 1
        assert self.page.locator(".subnav").count() == 1
        assert self.page.locator("#tab-users").get_attribute("aria-selected") == "true"


MODAL_FORM_DRAWN = "() => document.querySelector('#mainModal form') !== null"


@pytest.mark.webtest
class ModalOpeners(Browser):
    def _press(self, url):
        # not a pointer: a launcher's row is hidden until the list opens
        self.page.locator(f'button[hx-get="{url}"]').first.evaluate("b => b.click()")

    def _open_two_users(self):
        """The delete urls of two other users of the Journal, their list open."""
        journal = User.objects.get().journal
        urls = [
            delete_url(
                UserFactory(username=name, email=f"{name}@x.lt", journal=journal)
            )
            for name in ("ana", "ben")
        ]
        self.open("/settings/users/")
        return urls

    # each: (the form asked first, the one asked last, the two presses)
    def _two_bins(self):
        ana, ben = self._open_two_users()
        return ana, ben, lambda: self._press(ana), lambda: self._press(ben)

    def _one_bin_twice(self):
        ana, _ = self._open_two_users()
        return ana, ana, lambda: self._press(ana), lambda: self._press(ana)

    # its own second press is dropped, yet it is the last one
    def _first_bin_again(self):
        ana, ben = self._open_two_users()

        def ben_then_ana():
            self._press(ben)
            self._press(ana)

        return ana, ana, lambda: self._press(ana), ben_then_ana

    # both ask at one address, each in a queue of its own
    def _more_then_the_launchers_drink(self):
        form, more = self._drinks_more()
        row = self.page.locator(f'#launcher .launcher__row[hx-get="{form}"]')
        return (
            form,
            form,
            lambda: self.page.locator(more).evaluate("b => b.click()"),
            lambda: row.evaluate("b => b.click()"),
        )

    # a second press on one bin is dropped, so it draws nothing to wait for
    @parameterized.expand(
        [
            ("two_bins", _two_bins, MODAL_FORM_DRAWN),
            ("one_bin_twice", _one_bin_twice, "() => true"),
            ("first_again", _first_bin_again, "() => true"),
            ("two_openers", _more_then_the_launchers_drink, MODAL_FORM_DRAWN),
        ]
    )
    def test_the_last_press_picks_the_dialog_when_the_first_answers_last(
        self, _, seed, drawn
    ):
        asked_first, asked_last, first, second = seed(self)

        self.race(asked_first, first, second, drawn)

        assert self._dialog_forms() == [(asked_last, True)]

    def _invite_pill(self):
        self.open("/settings/users/")
        invite = reverse("users:invite")
        return invite, f'.quick-add__bar button[hx-get="{invite}"]'

    def _counters_add_record(self):
        counter = CountTypeFactory(title="Tea", user=User.objects.get())
        self.open(reverse("counts:index", args=[counter.pk]))
        record = reverse("counts:new", args=[counter.pk])
        return record, f'.quick-add__bar button[hx-get="{record}"]'

    def _drinks_more(self):
        self.open(reverse("drinks:index"))
        self.page.locator(".quick-add__pill").click()
        form = reverse("drinks:new")
        return form, f'.quick-add__sheet button[hx-get="{form}"]'

    def _a_cards_pencil(self):
        self.open(reverse("drinks:index"))
        form = reverse("drinks:target_new")
        return form, f'.trend-card__edit[hx-get="{form}"]'

    def _book_update(self):
        form = reverse("books:update", args=[BookFactory().pk])
        self.open(reverse("books:tab_data", args=["year"]))
        return form

    def _a_shelfs_book(self):
        form = self._book_update()
        return form, f'.reading-shelf__edit[hx-get="{form}"]'

    def _a_shared_tables_row(self):
        form = self._book_update()
        return form, f'tr[hx-get="{form}"]'

    def _an_expense_row(self):
        january = date(1999, 1, 1)
        form = reverse("expenses:update", args=[ExpenseFactory(date=january).pk])
        self.open(reverse("expenses:tab_data", args=[january.month]))
        return form, f'tr[hx-get="{form}"]'

    # a second answer would draw the form anew, over what was typed in the first
    @parameterized.expand(
        [
            ("pill", _invite_pill, "click"),
            ("counts_add_record", _counters_add_record, "click"),
            ("drinks_more", _drinks_more, "click"),
            ("cards_pencil", _a_cards_pencil, "click"),
            ("shelfs_book", _a_shelfs_book, "click"),
            ("shared_tables_row", _a_shared_tables_row, "dblclick"),
            ("expense_row", _an_expense_row, "dblclick"),
        ]
    )
    def test_a_second_press_on_an_opener_is_dropped(self, _, opener, press):
        form, selector = opener(self)
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self.race(
            form,
            lambda: self.page.locator(selector).evaluate(
                """(opener, press) => [1, 2].forEach(
                    () => opener.dispatchEvent(new MouseEvent(press, {bubbles: true}))
                )""",
                press,
            ),
            lambda: None,
            "() => true",
        )

        assert [url for url in asked if form in url] == [
            f"{self.live_server_url}{form}"
        ]

    @parameterized.expand(
        [
            ("counts_add_record", _counters_add_record),
            ("drinks_more", _drinks_more),
        ]
    )
    def test_a_press_repeated_on_another_tab_is_dropped(self, _, opener):
        form, selector = opener(self)
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        def press():
            self.page.locator(selector).evaluate("b => b.click()")

        def press_on_the_data_tab():
            self.page.locator("#tab-data").evaluate("b => b.click()")
            self.page.wait_for_url("**/data/")
            press()

        # a dropped press draws nothing to wait for
        self.race(form, press, press_on_the_data_tab, "() => true")

        assert (
            [url for url in asked if "/new/" in url],
            self._dialog_forms(),
        ) == ([f"{self.live_server_url}{form}"], [(form, True)])

    # both openers ask for one form: the first's late answer would draw it anew
    def test_a_second_openers_form_keeps_what_was_typed(self):
        self.open(reverse("incomes:index"))
        form = reverse("incomes:new")
        remark = self.page.locator("#mainModal [name=remark]")
        pill = self.page.locator(f'.quick-add__pills button[hx-get="{form}"]')
        row = self.page.locator(f'#launcher .launcher__row[hx-get="{form}"]')

        def open_and_type():
            row.evaluate("b => b.click()")
            remark.fill("Bonus")

        self.race(
            form, lambda: pill.evaluate("b => b.click()"), open_and_type, "() => true"
        )

        assert remark.input_value() == "Bonus"

    def _dialog_forms(self):
        return [
            (form.get_attribute("hx-post"), form.is_visible())
            for form in self.page.locator("#mainModal form").all()
        ]

    def _save_and_leave(self, submit):
        self.page.locator(submit).click()
        self.page.keyboard.press("Escape")

    def _save_and_leave_then_press(self, form, submit, url):
        """`form`, open in the dialog, is saved and left by Escape, and answered only
        once the delete form at `url`, asked next, is drawn."""
        self.race(
            form,
            lambda: self._save_and_leave(submit),
            lambda: self._press(url),
            "() => document.querySelector('#delete-form') !== null",
        )

    def test_a_refused_save_answered_late_still_shows_its_errors(self):
        ana, _ = self._open_two_users()
        invite = reverse("users:invite")
        self._press(invite)
        self.wait_until_idle()

        self._save_and_leave_then_press(invite, "#submit", ana)

        errors = self.page.locator("#mainModal .invalid-feedback").all()
        assert (
            self._dialog_forms(),
            [(error.inner_text(), error.is_visible()) for error in errors],
        ) == ([(invite, True)], [("Šis laukas yra privalomas.", True)])

    def _write_an_invitation(self):
        self._press(reverse("users:invite"))
        self.wait_until_idle()
        self.page.locator("#id_email").fill("guest@example.com")

    def test_an_invitation_sent_late_leaves_the_next_dialog_alone(self):
        ana, _ = self._open_two_users()
        self._write_an_invitation()

        self._save_and_leave_then_press(reverse("users:invite"), "#submit", ana)

        assert (len(mail.outbox), self._dialog_forms()) == (1, [(ana, True)])

    @parameterized.expand(
        [
            ("dialog_kept", lambda self: self.page.locator("#submit").click()),
            ("dialog_left", lambda self: self._save_and_leave("#submit")),
        ]
    )
    def test_an_invitation_sent_with_no_newer_dialog_says_so(self, _, send):
        self.open("/settings/users/")
        self._write_an_invitation()

        self.race(
            reverse("users:invite"), lambda: send(self), lambda: None, "() => true"
        )

        news = self.page.locator("#mainModal .modal-body").all()
        assert [(body.inner_text(), body.is_visible()) for body in news] == [
            ("Laiškas išsiųstas", True)
        ]

    def test_a_stored_save_answered_late_leaves_the_next_dialog_open(self):
        ana, _ = self._open_two_users()
        fund = reverse("savings:type_new")
        self._press(fund)
        self.wait_until_idle()
        self.page.locator("#id_title").fill("Gold")

        self._save_and_leave_then_press(fund, "#_close", ana)

        assert (
            list(SavingType.objects.values_list("title", flat=True)),
            self.page.locator("#delete-form").is_visible(),
        ) == (["Gold"], True)

    def _press_ben_after_ana(self, ana, ben):
        self.race(ana, lambda: self._press(ana), lambda: self._press(ben), "() => true")

    @parameterized.expand(
        [
            ("alone", 500, lambda self, ana, ben: self._press(ben)),
            ("refused", 400, lambda self, ana, ben: self._press(ben)),
            ("after_another", 500, _press_ben_after_ana),
        ]
    )
    def test_a_press_the_server_fails_opens_no_dialog(self, _, status, press):
        ana, ben = self._open_two_users()
        self.page.route(
            lambda url: ben in url,
            lambda route: route.fulfill(status=status, body="error"),
        )

        with self.page.expect_response(lambda answer: ben in answer.url):
            press(self, ana, ben)
        self.wait_until_idle()

        assert not self.page.locator("#mainModalContainer").is_visible()
