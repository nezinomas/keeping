import tempfile

import pytest
from django.test import override_settings
from parameterized import parameterized
from playwright.sync_api import Locator

from ...core.tests.browser import Browser
from .factories import CountFactory, CountTypeFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db


def _links(test, selector):
    """(url, label) of each link `selector` finds."""
    return [
        (link.get_attribute("href"), link.text_content().strip())
        for link in test.page.locator(selector).all()
    ]


# the Counters each menu links: the quick-add bar's and the navbar's
QUICK_ADD_MENU = ".quick-add__bar .dropdown__menu a"
NAVBAR_MENU = "nav#main-nav .dropdown__menu a[href^='/counts/']"


@pytest.mark.webtest
class CountsIntegrationTests(Browser):
    @override_settings(MEDIA_ROOT=tempfile.gettempdir())
    def test_delete(self):
        kept = CountTypeFactory(title="-AAA-")

        self.open("/counts/")

        # the counter menu opens on focus, so the pill is clicked to open it
        self.page.locator(".quick-add__bar .dropdown__btn").click()
        self.wait_until_idle()

        self.page.locator(
            "xpath=//div[@class='quick-add__bar']//button[contains(@hx-get,'/counts/type/new/')]"
        ).click()
        self.wait_until_idle()

        self.page.locator("#id_title").fill("-XXX-")
        self.page.locator("#_close").click()
        self.wait_until_idle()

        self.page.locator(".quick-add__bar .dropdown__btn").click()
        self.wait_until_idle()

        self.page.locator(
            "xpath=//div[@class='quick-add__bar']//button[contains(@hx-get,'/counts/type/delete/')]"
        ).click()
        self.wait_until_idle()

        # the title has to be typed before the delete button is anything but grey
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


@pytest.mark.webtest
class CountsPeriodicityCharts(Browser):
    def test_periodicity_x_axes_share_one_line(self):
        counter = CountFactory().count_type
        self.open_at(counter_url("counts:tab_periodicity", counter), 1280)

        tops = self.page.evaluate(
            "ids => ids.map(id => document.querySelector("
            "  `#${id} .highcharts-xaxis .highcharts-axis-line`)"
            "  .getBoundingClientRect().top)",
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

        margins = self.page.evaluate(
            "() => Highcharts.charts.filter(c => c)"
            "  .map(c => [c.renderTo.id, c.options.chart.marginBottom ?? 'auto'])"
        )

        assert margins == [["chart-years-container", "auto"]]


def _settled(element):
    element.evaluate(
        "element => Promise.all(element.getAnimations().map(a => a.finished))"
        # resolves to nothing: Animation objects do not serialise back to Python
        "  .then(() => {})"
    )


@pytest.mark.webtest
class CountsQuickAddMenu(Browser):
    # the bar's menu acts are bare buttons, whose own background outranks the nav's
    @parameterized.expand([("pointed_at", Locator.hover), ("focused", Locator.focus)])
    def test_a_menu_act_wears_the_hover_fill(self, _, reach):
        CountTypeFactory()
        self.open_at("/counts/", 1280)
        self.page.locator(".quick-add__bar .dropdown__btn").click()
        menu = self.page.locator(".quick-add__bar .dropdown__menu")
        _settled(menu)
        act = menu.locator(":scope > button").first

        reach(act)
        _settled(act)

        assert act.evaluate(
            "act => getComputedStyle(act).backgroundColor"
        ) == self.skin("hair-soft", "backgroundColor")
