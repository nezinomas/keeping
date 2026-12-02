import pytest
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import Browser
from .factories import SavingCloseFactory, TransactionFactory

pytestmark = pytest.mark.django_db

ROWS_TALLER_THAN_THE_WINDOW = 30

# the scroll event dispatched: a window that draws no frame fires none (Webtests
# lessons); kept until that case is read green without it
SCROLL_PAST_THE_TABLE_TOP = """() => {
const table = document.querySelector('.sticky-table');
window.scrollTo(0, table.getBoundingClientRect().top + window.scrollY + 1);
window.dispatchEvent(new Event('scroll'));
}"""
CLOSED_FOLD_SWITCH = "#tab_content .switch"
# the closed accounts' table is the second; its placement read once drawn, the gap
# within 1px
CLOSED_FOLD = """([selector, insets]) => {
const own = document.querySelector(selector);
const closed = document.querySelectorAll('#tab_content table')[1];
const drawn = closed.checkVisibility();
const state = own && own.getAttribute('aria-checked');
if (!own || !drawn) return {state, drawn, placement: {}};
const name = closed.querySelector('td.main__name');
const pad = getComputedStyle(name);
const inset = parseFloat(pad.paddingLeft);
const names = name.getBoundingClientRect().left + inset;
const [at, table] = [own.getBoundingClientRect(), closed.getBoundingClientRect()];
return {state, drawn, placement: {
    off_the_names: Math.round(at.left - names),
    gap_is_the_insets: Math.abs(table.top - at.bottom - insets * inset) < 1,
    insets_alike: pad.paddingLeft === pad.paddingRight}};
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

        assert self.style_of(".sticky-table thead", "position") == "fixed"

    def test_a_sticky_table_head_pads_its_top_as_its_bottom(self):
        TransactionFactory()
        self.open_transactions()

        top, bottom = (
            self.style_of(".sticky-table th", side)
            for side in ("paddingTop", "paddingBottom")
        )

        # as the table's base padding does (Q251)
        assert top == bottom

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

    # in line with the names (Q200), a name's inset above the table it unfolds, as
    # $cell-inset is $gap; a phone's name keeps half the side padding (Q202), so two
    @parameterized.expand(
        [
            (f"{name}_{width}", width, press, insets)
            for width, insets in ((1280, 1), (360, 2))
            for name, press in (
                ("click", lambda test: test._click_the_closed_fold()),
                ("enter", lambda test: test._key_on_the_closed_fold("Enter")),
                ("space", lambda test: test._key_on_the_closed_fold("Space")),
            )
        ]
    )
    def test_the_closed_accounts_switch_unfolds_them_by_the_names(
        self, _, width, press, insets
    ):
        self._open_closed_accounts(width)

        press(self)

        fold = self._closed_fold(insets)
        assert fold["state"] == "true"
        assert fold["drawn"] is True
        assert fold["placement"]["off_the_names"] == 0
        assert fold["placement"]["gap_is_the_insets"] is True
        assert fold["placement"]["insets_alike"] is True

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

    def _assert_folded(self):
        fold = self._closed_fold()
        assert fold["state"] == "false"
        assert fold["drawn"] is False
        assert fold["placement"] == {}

    def _click_the_closed_fold(self):
        self.page.locator(CLOSED_FOLD_SWITCH).click()
        self.wait_two_frames()

    def _key_on_the_closed_fold(self, key):
        self.page.locator(CLOSED_FOLD_SWITCH).press(key)
        self.wait_two_frames()

    def _closed_fold(self, insets: int = 1):
        return self.page.evaluate(CLOSED_FOLD, [CLOSED_FOLD_SWITCH, insets])

    def _open_closed_accounts(self, width):
        AccountFactory(title="Open")
        AccountFactory(title="Old", closed=1998)
        self.open_at(reverse("transactions:tab_accounts"), width)
