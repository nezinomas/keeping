import pytest
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import Browser
from .factories import SavingTypeFactory

pytestmark = pytest.mark.django_db


@pytest.mark.webtest
class Savings(Browser):
    def test_a_saving_saved_lands_in_the_table_and_empties_the_form(self):
        account = AccountFactory()
        fund = SavingTypeFactory(title="Zeta fund")

        self.open("/savings/")
        self.page.locator(
            f'.quick-add__pill[hx-get="{reverse("savings:new")}"]'
        ).click()
        self.wait_until_idle()

        self.page.locator("#id_saving_type").select_option(value=f"{fund.id}")
        self.page.locator("#id_account").select_option(value=f"{account.id}")
        self.page.locator("#id_price").fill("100")
        self.page.locator("#_new").click()
        self.wait_until_idle()

        assert self.page.locator(
            'xpath=//*[@id="tab_content"]//td[normalize-space()="Zeta fund"]'
        ).all()
        # sum and fee fields should be empty, not 0.0 or 0
        assert self.page.locator("#id_price").input_value() == ""
        assert self.page.locator("#id_fee").input_value() == ""
