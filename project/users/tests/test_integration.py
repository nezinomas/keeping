import pytest
from django.core import mail
from django.urls import reverse

from ...core.tests.browser import Browser

pytestmark = pytest.mark.django_db


@pytest.mark.webtest
class Invite(Browser):
    def test_a_double_click_sends_one_invitation(self):
        self.open("/settings/users/")
        self.page.locator(f'[hx-get="{reverse("users:invite")}"]').evaluate(
            "button => button.click()"
        )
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

    # `drawn` is always true: a dropped submit draws nothing to wait for
    def test_a_second_submit_while_a_save_is_out_is_dropped(self):
        self.open("/settings/unnecessary/")
        posts = []
        self.page.on(
            "request",
            lambda request: request.method == "POST" and posts.append(request.url),
        )

        self.race("/settings/unnecessary/", self._save, self._save, "() => true")

        assert posts == [f"{self.live_server_url}/settings/unnecessary/"]

    def test_a_tab_clicked_while_a_save_is_out_wins(self):
        self.open("/settings/unnecessary/")

        self.race(
            "/settings/unnecessary/",
            self._save,
            lambda: self.page.locator("#tab-users").click(),
            "() => document.querySelector('#tab_content .alert') !== null",
        )

        assert self.page.locator("#tab_content form").count() == 0

    def test_a_save_by_keyboard_keeps_the_focus_on_its_button(self):
        self.open("/settings/unnecessary/")
        button = self.page.locator("#tab_content form button[type=submit]")
        button.evaluate("button => { button.dataset.old = ''; button.focus(); }")

        self.page.keyboard.press("Enter")
        self.wait_until_idle()

        assert self.page.evaluate(
            "() => [document.activeElement.id, 'old' in document.activeElement.dataset]"
        ) == ["settings-save", False]

    # the header's Add menu saves its forms from any page, each save sending `reload`
    def test_a_reload_leaves_a_half_typed_form_as_it_is(self):
        self.open("/settings/journal/")
        self.page.locator("#id_title").fill("Half typed")

        self.reload_the_tab()

        assert self.page.locator("#id_title").input_value() == "Half typed"
