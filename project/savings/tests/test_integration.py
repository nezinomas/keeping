import pytest
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import Browser
from .factories import SavingTypeFactory

pytestmark = pytest.mark.django_db

ZETA_FUND_CELL = 'xpath=//*[@id="tab_content"]//td[normalize-space()="Zeta fund"]'


@pytest.mark.webtest
class Savings(Browser):
    @parameterized.expand(
        [
            (
                "lands_in_the_table",
                lambda test: test.page.locator(ZETA_FUND_CELL).count(),
                1,
            ),
            # the amount and fee emptied, not 0.0 or 0, which read as amounts typed
            (
                "empties_the_form",
                lambda test: [
                    test.page.locator(f"#id_{field}").input_value()
                    for field in ("price", "fee")
                ],
                ["", ""],
            ),
        ]
    )
    def test_a_saving_saved(self, _, read, expected):
        account = AccountFactory()
        fund = SavingTypeFactory(title="Zeta fund")

        self.open(reverse("savings:index"))
        self.page.locator(
            f'.quick-add__bar .quick-add__pill[hx-get="{reverse("savings:new")}"]'
        ).click()
        self.wait_until_idle()

        self.page.locator("#id_saving_type").select_option(value=f"{fund.id}")
        self.page.locator("#id_account").select_option(value=f"{account.id}")
        self.page.locator("#id_price").fill("100")
        self.page.locator("#id_fee").fill("5")
        self.page.locator("#_new").click()
        self.wait_until_idle()

        assert read(self) == expected
