import pytest
from django.urls import reverse
from parameterized import parameterized
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from ...accounts.tests.factories import AccountFactory
from ...core.tests.test_integration_browser import Browser
from .factories import SavingCloseFactory, TransactionFactory

pytestmark = pytest.mark.django_db

ROWS_TALLER_THAN_THE_WINDOW = 30

# the minimized webtest Chrome may draw no frame, and without one no scroll event
# fires: the event is dispatched here, so the library's handler runs every time
HEAD_POSITION_AFTER_A_SCROLL_PAST_THE_TABLE_TOP = """
const done = arguments[arguments.length - 1];
const table = document.querySelector('.sticky-table');
window.scrollTo(0, table.getBoundingClientRect().top + window.scrollY + 1);
window.dispatchEvent(new Event('scroll'));
setTimeout(() => done(getComputedStyle(table.querySelector('thead')).position), 100);
"""
CLOSED_FOLD_SWITCH = "#tab_content .switch"
FOLDED = ["false", False, []]
# the switch's state, whether the closed accounts' table (the second) is drawn, its
# left edge off the names, its gap within 1px of arguments[1] insets, insets alike
CLOSED_FOLD = """
const own = document.querySelector(arguments[0]);
const closed = document.querySelectorAll('#tab_content table')[1];
const drawn = closed.checkVisibility();
if (!own || !drawn) return [own && own.getAttribute('aria-checked'), drawn, []];
const name = closed.querySelector('td.main__name');
const pad = getComputedStyle(name);
const inset = parseFloat(pad.paddingLeft);
const names = name.getBoundingClientRect().left + inset;
const [at, table] = [own.getBoundingClientRect(), closed.getBoundingClientRect()];
return [own.getAttribute('aria-checked'), drawn,
    [Math.round(at.left - names),
     Math.abs(table.top - at.bottom - arguments[1] * inset) < 1,
     pad.paddingLeft === pad.paddingRight]];
"""


@pytest.mark.webtest
class Transactions(Browser):
    def open_transactions(self):
        self.open_at(reverse("transactions:tab_transactions"), 1280)

    def swap_to_sales_and_back(self):
        self.open_transactions()
        for tab in ("sales", "transactions"):
            self.browser.find_element(By.ID, f"tab-{tab}").click()
            self.wait_until_idle()

    @parameterized.expand(
        [("opened_by_url", open_transactions), ("swapped_back", swap_to_sales_and_back)]
    )
    def test_a_tab_pins_its_table_head_on_scroll(self, _, arrive):
        TransactionFactory.create_batch(ROWS_TALLER_THAN_THE_WINDOW)
        arrive(self)

        position = self.browser.execute_async_script(
            HEAD_POSITION_AFTER_A_SCROLL_PAST_THE_TABLE_TOP
        )

        assert position == "fixed"

    def test_a_pinned_table_head_pads_its_top_as_its_bottom(self):
        TransactionFactory()
        self.open_transactions()

        pads = self.browser.execute_script(
            "const th = getComputedStyle(document.querySelector('.sticky-table th'));"
            " return [th.paddingTop, th.paddingBottom];"
        )

        # a pinned head pads its top as its bottom, as the table's base padding does
        # (Q251)
        top, bottom = pads
        assert top == bottom

    def test_a_tab_swap_keeps_no_pin_of_the_swapped_out_table(self):
        TransactionFactory()
        SavingCloseFactory()

        self.swap_to_sales_and_back()

        print_styles = self.browser.find_elements(
            By.CSS_SELECTOR, "head style[media=print]"
        )
        assert len(print_styles) == 1

    @parameterized.expand([(1280,), (360,)])
    def test_the_closed_accounts_switch_starts_folded(self, width):
        self._open_closed_accounts(width)

        assert self._closed_fold() == FOLDED

    # in line with the names (Q200), a name's inset above the table it unfolds, as
    # $cell-inset is $gap; a phone's name keeps half the side padding (Q202), so two
    @parameterized.expand(
        [
            (f"{name}_{width}", width, press, insets)
            for width, insets in ((1280, 1), (360, 2))
            for name, press in (
                ("click", lambda test: test._click_the_closed_fold()),
                ("enter", lambda test: test._key_on_the_closed_fold(Keys.ENTER)),
                ("space", lambda test: test._key_on_the_closed_fold(Keys.SPACE)),
            )
        ]
    )
    def test_the_closed_accounts_switch_unfolds_them_by_the_names(
        self, _, width, press, insets
    ):
        self._open_closed_accounts(width)

        press(self)

        assert self._closed_fold(insets) == ["true", True, [0, True, True]]

    # a tab reload draws it afresh, folded (Q173)
    @parameterized.expand(
        [
            (f"{name}_{width}", width, act)
            for width in (1280, 360)
            for name, act in (
                ("click", lambda test: test._click_the_closed_fold()),
                ("enter", lambda test: test._key_on_the_closed_fold(Keys.ENTER)),
                ("space", lambda test: test._key_on_the_closed_fold(Keys.SPACE)),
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

        assert self._closed_fold() == FOLDED

    def _click_the_closed_fold(self):
        self.browser.find_element(By.CSS_SELECTOR, CLOSED_FOLD_SWITCH).click()
        self.wait_two_frames()

    def _key_on_the_closed_fold(self, key):
        self.browser.execute_script(
            "document.querySelector(arguments[0]).focus();", CLOSED_FOLD_SWITCH
        )
        ActionChains(self.browser).send_keys(key).perform()
        self.wait_two_frames()

    def _closed_fold(self, insets: int = 1):
        return self.browser.execute_script(CLOSED_FOLD, CLOSED_FOLD_SWITCH, insets)

    def _open_closed_accounts(self, width):
        AccountFactory(title="Open")
        AccountFactory(title="Old", closed=1998)
        self.open_at(reverse("transactions:tab_accounts"), width)
