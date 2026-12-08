import pytest

from ...core.tests.browser import Browser
from .factories import CountTypeFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db


def _links(test, selector):
    """(url, label) of each link `selector` finds."""
    return [
        (link.get_attribute("href"), link.text_content().strip())
        for link in test.page.locator(selector).all()
    ]


# the quick-add bar's Counter menu and the pill that opens it
MENU_PILL = ".quick-add__bar .dropdown__btn"
COUNTER_MENU = ".quick-add__bar .dropdown__menu"


def _click_menu_act(test, url_part):
    """Clicks the Counter menu's act whose URL holds /counts/type/<url_part>/.

    The menu opens on focus, so its pill is clicked to open it.
    """
    test.page.locator(MENU_PILL).click()
    test.wait_until_idle()

    test.page.locator(
        f"{COUNTER_MENU} button[hx-get*='/counts/type/{url_part}/']"
    ).click()
    test.wait_until_idle()


# the Counters each menu links: the quick-add bar's and the navbar's
QUICK_ADD_MENU = f"{COUNTER_MENU} a"
NAVBAR_MENU = "nav#main-nav .dropdown__menu a[href^='/counts/']"


@pytest.mark.webtest
class CountsIntegrationTests(Browser):
    def test_a_deleted_counter_hands_over_to_the_counter_left(self):
        kept = CountTypeFactory(title="-AAA-")

        self.open("/counts/")

        _click_menu_act(self, "new")

        self.page.locator("#id_title").fill("-XXX-")
        self.page.locator("#_close").click()
        self.wait_until_idle()

        _click_menu_act(self, "delete")

        self.page.locator("#delete-confirm").fill("-XXX-")
        self.page.locator("#_close").click()
        self.wait_until_idle()

        # the first Counter left opens, and each menu lists it alone
        url = counter_url("counts:index", kept)
        assert (
            self.page.title(),
            _links(self, QUICK_ADD_MENU),
            _links(self, NAVBAR_MENU),
        ) == ("-AAA- | Apžvalga", [(url, "-AAA-")], [(url, "-AAA-")])

    def test_the_delete_button_waits_for_the_counter_s_title(self):
        CountTypeFactory(title="-XXX-")
        self.open("/counts/")
        _click_menu_act(self, "delete")
        delete = self.page.locator("#_close")
        untyped = delete.is_disabled()

        self.page.locator("#delete-confirm").fill("-XXX-")

        assert (untyped, delete.is_disabled()) == (True, False)
