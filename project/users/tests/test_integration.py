import pytest
from django.core import mail
from django.urls import reverse

from ...core.tests.browser import Browser

pytestmark = pytest.mark.django_db


@pytest.mark.webtest
class Invite(Browser):
    def test_a_double_click_sends_one_invitation(self):
        self.open(reverse("users:settings_index"))
        self.page.locator(f'[hx-get="{reverse("users:invite")}"]').evaluate(
            "button => button.click()"
        )
        self.wait_until_idle()
        self.page.locator("#id_email").fill("guest@example.com")

        # both clicks before the first one's answer
        self.page.locator("#submit").evaluate("b => { b.click(); b.click(); }")
        self.wait_until_idle()

        assert [sent.to for sent in mail.outbox] == [["guest@example.com"]]
