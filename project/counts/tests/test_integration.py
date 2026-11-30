import tempfile

import pytest
from django.test import override_settings
from parameterized import parameterized
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By

from ...core.tests.test_integration_browser import Browser
from .factories import CountFactory, CountTypeFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db


def _links(test, selector):
    """(url, label) of each link `selector` finds."""
    return [
        (link.get_dom_attribute("href"), link.get_attribute("textContent").strip())
        for link in test.browser.find_elements(By.CSS_SELECTOR, selector)
    ]


# the Counters each menu links: the quick-add bar's and the navbar's
QUICK_ADD_MENU = ".quick-add__bar .dropdown__menu a"
NAVBAR_MENU = "nav#main-nav .dropdown__menu a[href^='/counts/']"


@pytest.mark.webtest
class CountsIntegrationTests(Browser):
    @override_settings(MEDIA_ROOT=tempfile.gettempdir())
    def test_create(self):
        self.browser.get(f"{self.live_server_url}/counts/")
        self.wait_until_idle()

        self.browser.find_element(By.CSS_SELECTOR, ".button-secondary").click()
        self.wait_until_idle()

        self.browser.find_element(By.ID, "id_title").send_keys("-AAA-")
        self.browser.find_element(By.ID, "_close").click()
        self.wait_until_idle()

        # the new Counter's own page opens
        assert self.browser.title == "-AAA- | Apžvalga"

    @override_settings(MEDIA_ROOT=tempfile.gettempdir())
    def test_delete(self):
        kept = CountTypeFactory(title="-AAA-")

        self.browser.get(f"{self.live_server_url}/counts/")
        self.wait_until_idle()

        # the counter menu opens on focus, so the pill is clicked to open it
        self.browser.find_element(
            By.CSS_SELECTOR, ".quick-add__bar .dropdown__btn"
        ).click()
        self.wait_until_idle()

        self.browser.find_element(
            By.XPATH,
            "//div[@class='quick-add__bar']//button[contains(@hx-get,'/counts/type/new/')]",
        ).click()
        self.wait_until_idle()

        self.browser.find_element(By.ID, "id_title").send_keys("-XXX-")
        self.browser.find_element(By.ID, "_close").click()
        self.wait_until_idle()

        self.browser.find_element(
            By.CSS_SELECTOR, ".quick-add__bar .dropdown__btn"
        ).click()
        self.wait_until_idle()

        self.browser.find_element(
            By.XPATH,
            "//div[@class='quick-add__bar']//button[contains(@hx-get,'/counts/type/delete/')]",
        ).click()
        self.wait_until_idle()

        # the title has to be typed before the delete button is anything but grey
        self.browser.find_element(By.ID, "delete-confirm").send_keys("-XXX-")
        self.browser.find_element(By.ID, "_close").click()
        self.wait_until_idle()

        # the first Counter left opens, and each menu lists it alone
        url = counter_url("counts:index", kept)
        assert (
            self.browser.title,
            _links(self, QUICK_ADD_MENU),
            _links(self, NAVBAR_MENU),
        ) == ("-AAA- | Apžvalga", [(url, "-AAA-")], [(url, "-AAA-")])


@pytest.mark.webtest
class CountsPeriodicityCharts(Browser):
    def test_periodicity_x_axes_share_one_line(self):
        counter = CountFactory().count_type
        self.open_at(counter_url("counts:tab_periodicity", counter), 1280)

        tops = self.browser.execute_script(
            "return arguments[0].map(id => document.querySelector("
            "  `#${id} .highcharts-xaxis .highcharts-axis-line`)"
            "  .getBoundingClientRect().top);",
            [
                "chart-weekdays-container",
                "chart-months-container",
                "chart-histogram-container",
            ],
        )

        assert len(set(tops)) == 1, tops

    def test_history_years_chart_keeps_highcharts_own_bottom_margin(self):
        counter = CountFactory().count_type
        self.open_at(counter_url("counts:tab_history", counter), 1280)

        margins = self.browser.execute_script(
            "return Highcharts.charts.filter(c => c)"
            "  .map(c => [c.renderTo.id, c.options.chart.marginBottom ?? 'auto']);"
        )

        assert margins == [["chart-years-container", "auto"]]


def _settled(test, element):
    test.browser.execute_async_script(
        "const done = arguments[1];"
        " Promise.all(arguments[0].getAnimations().map(a => a.finished))"
        "  .then(() => done());",
        element,
    )


def _point_at(test, act):
    ActionChains(test.browser).move_to_element(act).perform()


def _focus(test, act):
    test.browser.execute_script("arguments[0].focus();", act)


@pytest.mark.webtest
class CountsQuickAddMenu(Browser):
    # the bar's menu acts are bare buttons, whose own background outranks the nav's
    @parameterized.expand([("pointed_at", _point_at), ("focused", _focus)])
    def test_a_menu_act_wears_the_hover_fill(self, _, reach):
        CountTypeFactory()
        self.open_at("/counts/", 1280)
        self.browser.find_element(
            By.CSS_SELECTOR, ".quick-add__bar .dropdown__btn"
        ).click()
        menu = self.browser.find_element(
            By.CSS_SELECTOR, ".quick-add__bar .dropdown__menu"
        )
        _settled(self, menu)
        act = menu.find_element(By.CSS_SELECTOR, ":scope > button")

        reach(self, act)
        _settled(self, act)

        assert self.browser.execute_script(
            "return getComputedStyle(arguments[0]).backgroundColor;", act
        ) == self.skin("hair-soft", "backgroundColor")
