from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
import time_machine
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.signing import TimestampSigner
from django.test import override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from parameterized import parameterized

from ...books.tests.factories import BookFactory
from ...core.tests.browser import FAILED_POSTS, Browser
from ...counts.tests.factories import CountTypeFactory
from ...expenses.models import ExpenseType
from ...expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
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

        # the form's "?" icons load their font too
        pages = [url for url in asked if "/static/" not in url]
        assert pages == [f"{self.live_server_url}/settings/journal/"]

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
@time_machine.travel("1999-07-15")
class CutMonths(Browser):
    """The months beside the unnecessary expenses, following their ticks."""

    MONTHS = "/settings/journal/months/"

    def setUp(self):
        super().setUp()
        # 10, 20 and 30 a month over the six whole months before July
        spent = date(1999, 6, 30)
        for title, price in (("AAA", 60_00), ("BBB", 120_00), ("CCC", 180_00)):
            kind = ExpenseTypeFactory(title=title)
            name = ExpenseNameFactory(parent=kind)
            ExpenseFactory(
                expense_type=kind, expense_name=name, price=price, date=spent
            )

    def _tick(self, *boxes):
        """Each box pressed by script, all before the first one's answer."""
        self.page.evaluate(
            "boxes => boxes.forEach(id => document.getElementById(id).click())",
            [f"id_choices_{box}" for box in boxes],
        )

    def _given_up(self):
        figure = self.page.locator("#settings-cut-months tr:last-child td")
        return figure.inner_text(), figure.is_visible()

    def _ticked(self):
        return self.page.locator("[name=choices]").evaluate_all(
            "boxes => boxes.map(box => box.checked)"
        )

    @parameterized.expand(
        [
            ("one", (0,), "10"),
            ("two", (0, 1), "30"),
            ("three", (0, 1, 2), "60"),
            ("on_and_off", (0, 2, 0), "30"),
        ]
    )
    def test_the_months_end_on_the_last_tick(self, _, boxes, given_up):
        self.open("/settings/journal/")
        self.page.locator("#id_title").fill("Half typed")
        asked = []
        self.page.on("request", lambda request: asked.append(request.url))

        self._tick(*boxes)
        self.wait_until_idle()

        assert self._given_up() == (given_up, True)
        assert self._ticked() == [boxes.count(box) == 1 for box in range(3)]
        assert self.page.locator("#id_title").input_value() == "Half typed"
        # neither the title nor the form's token is in an address
        assert {name for url in asked for name in parse_qs(urlparse(url).query)} == {
            "choices"
        }

    def test_a_tick_answered_late_loses_to_the_next_one(self):
        self.open("/settings/journal/")

        self.race(
            self.MONTHS,
            lambda: self._tick(0),
            lambda: self._tick(1),
            "() => document.querySelector('#settings-cut-months tr:last-child td')"
            ".innerText === '30'",
        )

        assert self._given_up() == ("30", True)

    def _months(self):
        return self.page.locator("#settings-cut-months td").all_inner_texts()

    def _answer(self, handler):
        self.page.route(f"**{self.MONTHS}*", handler, times=1)

    def _never_answer(self):
        self._answer(lambda route: None)
        self.page.evaluate("() => { htmx.config.defaultTimeout = 300; }")

    def _cut_the_answer_off(self):
        # a route answers whole or not at all
        self.page.evaluate(
            """() => {
                const fetch = window.fetch;
                window.fetch = async () => {
                    window.fetch = fetch;
                    const cut = { start: body => body.error(new Error('cut off')) };
                    return new Response(new ReadableStream(cut));
                };
            }"""
        )

    # the last answer's months would read as these ticks'
    @parameterized.expand(
        [
            *[
                (name, lambda self, f=fail: self._answer(f))
                for name, fail in FAILED_POSTS
            ],
            ("timed_out", _never_answer),
            ("cut_off", _cut_the_answer_off),
        ]
    )
    def test_a_tick_with_no_answer_blanks_the_months_until_the_next(self, _, fail):
        self.open("/settings/journal/")
        fail(self)

        self._tick(0)
        self.wait_until_idle()
        blank = self._months()
        self._tick(1)
        self.wait_until_idle()

        assert (blank, self._given_up()) == ([""] * 5, ("30", True))

    def test_a_tick_the_next_one_cancels_blanks_nothing(self):
        self.open("/settings/journal/")
        held = []
        self.page.route(f"**{self.MONTHS}*", lambda route: held.append(route))

        for box in (0, 1):
            with self.page.expect_request(f"**{self.MONTHS}*"):
                self._tick(box)
            self.wait_two_frames()
        waiting = self._months()
        held[-1].continue_()
        self.wait_until_idle()

        assert (waiting[-1], self._given_up()) == ("–", ("30", True))

    def test_a_save_pressed_while_an_answer_is_out_is_sent(self):
        self.open("/settings/journal/")
        held = self.hold_request(f"{self.MONTHS}*", lambda: self._tick(0))

        with self.page.expect_navigation():
            self.page.locator("#settings-save").click()
        held.abort()
        self.wait_until_idle()

        marked = User.objects.get().journal.unnecessary_expenses
        assert marked == f"[{ExpenseType.objects.get(title='AAA').pk}]"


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


@pytest.mark.webtest
@override_settings(ENV={"CAN_SIGN_UP": True})
class AuthForms(Browser):
    """The forms a visitor sends before a log-in, each a plain post."""

    PASSWORD = "Kx7-winter-lake"

    def setUp(self):
        super().setUp()
        self.page.context.clear_cookies()

    def _posts(self):
        """The path of each POST the page sends from now on."""
        posts = []
        self.page.on(
            "request",
            lambda request: (
                request.method == "POST" and posts.append(urlparse(request.url).path)
            ),
        )
        return posts

    def _open_signup(self):
        self.open(reverse("users:signup"))
        self.page.locator("#id_username").fill("guest")
        self.page.locator("#id_email").fill("guest@example.com")
        self._fill_passwords(self.PASSWORD)
        return reverse("users:signup")

    def _open_invite(self):
        inviter = User.objects.get()
        token = TimestampSigner(salt=settings.SALT).sign_object(
            {
                "jrn": inviter.journal.pk,
                "usr": inviter.pk,
                "email": "guest@example.com",
            }
        )
        url = reverse("users:invite_signup", kwargs={"token": token})
        self.open(url)
        self.page.locator("#id_username").fill("guest")
        self._fill_passwords(self.PASSWORD)
        return url

    def _open_reset(self):
        guest = UserFactory(username="guest", email="guest@example.com")
        self.open(
            reverse(
                "users:password_reset_confirm",
                kwargs={
                    "uidb64": urlsafe_base64_encode(force_bytes(guest.pk)),
                    "token": default_token_generator.make_token(guest),
                },
            )
        )
        self.page.locator("#id_new_password1").fill(self.PASSWORD)
        self.page.locator("#id_new_password2").fill(self.PASSWORD)
        # the link's token is moved into the session, and out of the address
        return urlparse(self.page.url).path

    def _fill_passwords(self, second):
        self.page.locator("#id_password1").fill(self.PASSWORD)
        self.page.locator("#id_password2").fill(second)

    def _enter(self):
        return lambda: self.page.keyboard.press("Enter")

    # its place is read first: a locator waits for the answer to the first press
    def _pointer(self):
        button = self.page.locator(".login-form button").bounding_box()
        return lambda: self.page.mouse.click(button["x"] + 5, button["y"] + 5)

    @parameterized.expand(
        [
            ("enter", _open_signup, _enter, "bookkeeping:tab_overview"),
            ("click", _open_signup, _pointer, "bookkeeping:tab_overview"),
            ("invite_enter", _open_invite, _enter, "users:login"),
            ("invite_click", _open_invite, _pointer, "users:login"),
            ("reset_enter", _open_reset, _enter, "users:password_reset_complete"),
        ]
    )
    def test_a_sign_up_pressed_twice_is_sent_once(self, _, fill, by, landing):
        url, press = fill(self), by(self)
        posts, held = self._posts(), []
        self.page.route(f"**{url}", lambda route: held.append(route))

        with self.page.expect_request(f"**{url}"):
            press()
        # its request is out: two presses before that, the browser joins by itself
        press()
        self.page.wait_for_timeout(200)
        with self.page.expect_navigation():
            held[-1].continue_()
        self.wait_until_idle()

        assert (
            posts,
            urlparse(self.page.url).path,
            User.objects.filter(username="guest").count(),
        ) == ([url], reverse(landing), 1)

    def _repeat_enter(self):
        # the `down` of a key not let go is its repeat
        self.page.keyboard.down("Enter")
        self.page.keyboard.down("Enter")

    def _hold_enter(self):
        """Enter kept down through the post, the redraw's load and its end."""
        # a script at the page's foot, so the form is there and the load is not done
        held, script = [], "/js/modal.js"
        self.page.route(f"**{script}", lambda route: held.append(route), times=1)
        self.page.keyboard.down("Enter")
        self._wait_for_route(script, held)
        self.page.wait_for_function("() => document.activeElement.form")
        self._repeat_enter()
        self.page.wait_for_timeout(200)
        held[0].continue_()
        self.wait_until_idle()
        self._repeat_enter()
        self.wait_until_idle()

    def _hold_enter_on_two_passwords(self):
        """The posts sent from now on, Enter held on a sign-up it refuses."""
        self._open_signup()
        self._fill_passwords("another")
        posts = self._posts()
        self._hold_enter()
        return posts

    def test_enter_held_on_a_refused_sign_up_keeps_its_reason(self):
        posts = self._hold_enter_on_two_passwords()

        errors = self.page.locator(".login-form .invalid-feedback").all()
        assert (
            posts,
            [(error.inner_text(), error.is_visible()) for error in errors],
        ) == ([reverse("users:signup")], [("Slaptažodžiai nesutampa.", True)])

    def test_a_new_press_sends_a_refused_sign_up_again(self):
        posts = self._hold_enter_on_two_passwords()
        self.page.keyboard.up("Enter")
        self._fill_passwords(self.PASSWORD)

        with self.page.expect_navigation():
            self.page.keyboard.press("Enter")
        self.wait_until_idle()

        assert (posts, User.objects.filter(username="guest").count()) == (
            [reverse("users:signup")] * 2,
            1,
        )

    # Chrome answers a Ctrl press in a new tab, and the form's own page stays
    def test_a_form_sent_to_a_new_tab_is_sent_again(self):
        self.open(reverse("users:login"))
        button = self.page.locator(".login-form button")

        for _ in range(2):
            button.click(modifiers=["Control"])
            self.page.wait_for_timeout(500)
        tabs = self.page.context.pages
        for tab in tabs:
            tab.wait_for_load_state()

        assert len(tabs) == 3

    def test_a_sign_up_whose_load_was_stopped_is_sent_again(self):
        url = self._open_signup()
        posts = self._posts()
        self.hold_request(url, lambda: self.page.keyboard.press("Enter"))

        self.cdp.send("Page.stopLoading")
        self.page.wait_for_timeout(200)
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(200)

        assert posts == [url, url]

    # Playwright turns the browser's page cache off, so its event is sent by hand
    @parameterized.expand(
        [("brought_back_by_back", True, 2), ("still_loading_as_it_left", False, 1)]
    )
    def test_a_sign_up_shown_after_its_post(self, _, persisted, sent):
        url = self._open_signup()
        posts = self._posts()
        self.page.route(f"**{url}", lambda route: route.fulfill(status=204))
        self.page.keyboard.press("Enter")
        self.wait_two_frames()

        self.page.evaluate(
            "persisted => window.dispatchEvent("
            "new PageTransitionEvent('pageshow', { persisted }))",
            persisted,
        )
        self.page.keyboard.press("Enter")
        self.wait_two_frames()

        assert posts == [url] * sent

    def test_back_after_a_sign_up_leads_to_the_overview(self):
        self._open_signup()
        with self.page.expect_navigation():
            self.page.keyboard.press("Enter")
        self.wait_until_idle()

        self.page.go_back()
        self.wait_until_idle()

        assert (
            urlparse(self.page.url).path,
            self.page.locator(".login-form").count(),
            self.page.locator("#logout").count(),
        ) == (reverse("bookkeeping:tab_overview"), 0, 1)

    @parameterized.expand([("enter", _enter), ("click", _pointer)])
    def test_the_log_in_is_sent(self, _, by):
        user = User.objects.get()
        user.set_password(self.PASSWORD)
        user.save()
        self.open(reverse("users:login"))
        self.page.locator("#id_username").fill(user.username)
        self.page.locator("#id_password").fill(self.PASSWORD)

        with self.page.expect_navigation():
            by(self)()
        self.wait_until_idle()

        assert urlparse(self.page.url).path == reverse("bookkeeping:tab_overview")


@pytest.mark.webtest
class FormsBesideTheVisitors(Browser):
    """What the rule on a visitor's form leaves to every other one."""

    # refused, as a stored save loads the page anew
    def test_a_log_out_after_a_refused_save_is_sent(self):
        self.open("/settings/journal/")
        self.page.locator("#id_title").fill("xx")
        self.page.locator("#settings-save").click()
        self.wait_until_idle()

        with self.page.expect_navigation():
            self.page.locator("#logout").evaluate("form => form.requestSubmit()")
        self.wait_until_idle()

        assert urlparse(self.page.url).path == reverse("users:login")

    def test_a_held_enter_goes_on_pressing_a_tab(self):
        self.open("/settings/journal/")
        tab = self.page.locator("#tab-journal")
        tab.evaluate(
            "tab => { window.presses = 0;"
            " tab.addEventListener('click', () => { window.presses += 1; }); }"
        )
        tab.focus()

        self.page.keyboard.down("Enter")
        self.page.keyboard.down("Enter")

        assert self.page.evaluate("() => window.presses") == 2
