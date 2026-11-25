import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from ...core.tests.test_integration_browser import CHART_ARRIVALS, Browser
from .factories import IncomeFactory

pytestmark = pytest.mark.django_db

COLUMNS = ("date", "type", "account", "remark", "amount")


@pytest.mark.webtest
class Incomes(Browser):
    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert self.overview_chart_drawn(
            reverse("incomes:index"), "chart-months-container", tabs
        )

    @time_machine.travel("1999-1-1")
    def test_search(self):
        IncomeFactory(remark="xxxx")
        IncomeFactory(remark="yyyy")
        IncomeFactory(remark="zzzz")

        self.browser.get(f"{self.live_server_url}{reverse('incomes:tab_data')}")
        self.wait_until_idle()

        assert sorted(income["remark"] for income in self.listed_rows(COLUMNS)) == [
            "xxxx",
            "yyyy",
            "zzzz",
        ]

        search = self.browser.find_element(by=By.ID, value="id_search")
        search.send_keys("xxxx")
        search.send_keys(Keys.RETURN)
        self.wait_until_idle()

        assert [income["remark"] for income in self.listed_rows(COLUMNS)] == ["xxxx"]

    def test_reset_empties_the_search_box(self):
        # the reset swaps only #data, so the box outside it is emptied by its click
        self.browser.get(f"{self.live_server_url}{reverse('incomes:tab_data')}")
        self.wait_until_idle()
        search = self.browser.find_element(By.ID, "id_search")
        search.send_keys("xxxx")
        search.send_keys(Keys.RETURN)
        self.wait_until_idle()

        reset = f"#search-form button[hx-get='{reverse('incomes:list')}']"
        self.browser.find_element(By.CSS_SELECTOR, reset).click()
        self.wait_until_idle()

        assert search.get_attribute("value") == ""
