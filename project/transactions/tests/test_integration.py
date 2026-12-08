import pytest
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import Browser
from .factories import SavingCloseFactory, TransactionFactory

pytestmark = pytest.mark.django_db

ROWS_TALLER_THAN_THE_WINDOW = 30

# the scroll event dispatched: a window that draws no frame fires none (Webtests
# lessons)
SCROLL_PAST_THE_TABLE_TOP = """() => {
const table = document.querySelector('.sticky-table');
window.scrollTo(0, table.getBoundingClientRect().top + window.scrollY + 1);
window.dispatchEvent(new Event('scroll'));
}"""
# the sticky-table-headers library's own state of the page's table
PINNED = """() => {
const table = document.querySelector('.sticky-table');
const pin = window.dataStore && window.dataStore.get(table, 'stickyThead');
return Boolean(pin && pin.isSticky);
}"""
CLOSED_FOLD_SWITCH = "#tab_content .switch"
# the closed accounts' table is the second
CLOSED_FOLD = """(selector) => {
const own = document.querySelector(selector);
const closed = document.querySelectorAll('#tab_content table')[1];
return {
    state: own && own.getAttribute('aria-checked'),
    drawn: closed.checkVisibility(),
};
}"""


@pytest.mark.webtest
class Transactions(Browser):
    def open_transactions(self):
        self.open_at(reverse("transactions:tab_transactions"), 1280)

    def swap_to_sales_and_back(self):
        self.open_transactions()
        for tab in ("sales", "transactions"):
            self.click_tab(tab)

    @parameterized.expand(
        [("opened_by_url", open_transactions), ("swapped_back", swap_to_sales_and_back)]
    )
    def test_a_tab_pins_its_table_head_on_scroll(self, _, arrive):
        TransactionFactory.create_batch(ROWS_TALLER_THAN_THE_WINDOW)
        arrive(self)

        self.page.evaluate(SCROLL_PAST_THE_TABLE_TOP)
        self.wait_two_frames()

        assert self.page.evaluate(PINNED) is True

    def test_a_tab_swap_keeps_no_pin_of_the_swapped_out_table(self):
        TransactionFactory()
        SavingCloseFactory()

        self.swap_to_sales_and_back()

        print_styles = self.page.locator("head style[media=print]").all()
        assert len(print_styles) == 1

    @parameterized.expand([(1280,), (360,)])
    def test_the_closed_accounts_switch_starts_folded(self, width):
        self._open_closed_accounts(width)

        self._assert_folded()

    @parameterized.expand(
        [
            (f"{name}_{width}", width, press)
            for width in (1280, 360)
            for name, press in (
                ("click", lambda test: test._click_the_closed_fold()),
                ("enter", lambda test: test._key_on_the_closed_fold("Enter")),
                ("space", lambda test: test._key_on_the_closed_fold("Space")),
            )
        ]
    )
    def test_the_closed_accounts_switch_unfolds_them(self, _, width, press):
        self._open_closed_accounts(width)

        press(self)

        assert self._closed_fold() == {"state": "true", "drawn": True}

    # a tab reload draws it afresh, folded (Q173)
    @parameterized.expand(
        [
            (f"{name}_{width}", width, act)
            for width in (1280, 360)
            for name, act in (
                ("click", lambda test: test._click_the_closed_fold()),
                ("enter", lambda test: test._key_on_the_closed_fold("Enter")),
                ("space", lambda test: test._key_on_the_closed_fold("Space")),
                ("reload", lambda test: test.reload_the_tab()),
            )
        ]
    )
    def test_a_second_press_or_a_reload_folds_the_closed_accounts_again(
        self, _, width, act
    ):
        self._open_closed_accounts(width)
        self._click_the_closed_fold()

        act(self)

        self._assert_folded()

    # an account's Lead cell: its link, and its free area right of the link
    @parameterized.expand(
        [
            ("link", lambda lead, box: lead.locator(".lead-cell__link").dblclick()),
            (
                "free_area",
                lambda lead, box: lead.dblclick(
                    position={"x": box["width"] - 5, "y": box["height"] / 2}
                ),
            ),
        ]
    )
    def test_a_double_click_on_an_accounts_first_cell_asks_once_for_its_form(
        self, _, double_click
    ):
        account = AccountFactory(title="Open")
        self.open_at(reverse("transactions:tab_accounts"), 1280)
        asked = []
        self.page.on(
            "request",
            lambda request: (
                asked.append(request.url.split("/", 3)[3])
                if "/update/" in request.url
                else None
            ),
        )
        lead = self.page.locator("#tab_content .lead-cell").first

        double_click(lead, lead.bounding_box())
        self.wait_until_idle()

        assert asked == [f"accounts/update/{account.pk}/"]

    def _assert_folded(self):
        assert self._closed_fold() == {"state": "false", "drawn": False}

    def _click_the_closed_fold(self):
        self.page.locator(CLOSED_FOLD_SWITCH).click()
        self.wait_two_frames()

    def _key_on_the_closed_fold(self, key):
        self.page.locator(CLOSED_FOLD_SWITCH).press(key)
        self.wait_two_frames()

    def _closed_fold(self):
        return self.page.evaluate(CLOSED_FOLD, CLOSED_FOLD_SWITCH)

    def _open_closed_accounts(self, width):
        AccountFactory(title="Open")
        AccountFactory(title="Old", closed=1998)
        self.open_at(reverse("transactions:tab_accounts"), width)
