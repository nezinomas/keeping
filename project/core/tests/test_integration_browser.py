import atexit
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pytest
import time_machine
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.urls import reverse
from parameterized import parameterized
from selenium import webdriver
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from ...bookkeeping.tabs import INDEX_TABS
from ...expenses.tests.factories import ExpenseFactory
from ...incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ...plans.tests.factories import IncomePlanFactory
from ...users.tests.factories import UserFactory
from . import browser
from .browser import CHART_ARRIVALS as CHART_ARRIVALS

# Chrome asks Windows once per profile whether the account's password is blank, by
# signing in with an empty one: a fresh profile a class failed a sign-in each, and
# four classes at once locked the account. Its answer is kept and seeded instead.
PASSWORD_CHECK = Path.home() / ".cache" / "keeping" / "chrome-password-check.json"
# a tip's bubble is a ::before, with no rect: a point in a drawn one answers with
# its .tip, every fourth pixel to find it and each pixel of its rim for its edges
FIND_TIP = "const tip = document.querySelector(arguments[0]);"
TIP_BOX = (
    FIND_TIP
    + """
    const own = tip.getBoundingClientRect();
    const drawn = (x, y) => document.elementFromPoint(x, y) === tip
        && !(x >= own.left - 1 && x <= own.right + 1
            && y >= own.top - 1 && y <= own.bottom + 1);
    let at = null;
    const grow = (x, y) => {
        at ??= {left: x, top: y, right: x + 1, bottom: y + 1};
        at.left = Math.min(at.left, x); at.right = Math.max(at.right, x + 1);
        at.top = Math.min(at.top, y); at.bottom = Math.max(at.bottom, y + 1);
    };
    for (let y = 0; y < innerHeight; y += 4) {
        for (let x = 0; x < innerWidth; x += 4) if (drawn(x, y)) grow(x, y);
    }
    const found = {...at};
    for (let y = found.top - 4; at && y < found.bottom + 4; y++) {
        for (let x = found.left - 4; x < found.right + 4; x++) {
            const inside = x > found.left && x < found.right - 1
                && y > found.top && y < found.bottom - 1;
            if (!inside && drawn(x, y)) grow(x, y);
        }
    }
    const bubble = getComputedStyle(tip, '::before');
    const [width, height] = [bubble.width, bubble.height].map(parseFloat);
    const lines = (height - parseFloat(bubble.paddingTop)
        - parseFloat(bubble.paddingBottom)) / parseFloat(bubble.lineHeight);
"""
)
# the bundle as a browser without anchor positioning reads it: the anchored rules
# gone, the `@supports not` ones lifted out of their query. Returns the queries met
NO_ANCHORING = """
    let met = 0;
    const unanchor = (parent) => {
        for (let i = parent.cssRules.length - 1; i >= 0; i--) {
            const rule = parent.cssRules[i];
            const query = rule instanceof CSSSupportsRule ? rule.conditionText : '';
            if (!query.includes('anchor-scope')) {
                if (rule.cssRules) unanchor(rule);
                continue;
            }
            const lifted = [...rule.cssRules].map(inner => inner.cssText).reverse();
            parent.deleteRule(i);
            if (query.startsWith('not')) {
                lifted.forEach(text => parent.insertRule(text, i));
            }
            met++;
        }
    };
    [...document.styleSheets]
        .filter(sheet => (sheet.href || '').includes('paper.min.css'))
        .forEach(unanchor);
    return met;
"""


def _profile_with_password_check():
    """A fresh Chrome profile holding the kept answer to the blank-password check."""
    profile = Path(tempfile.mkdtemp(prefix="keeping-chrome-"))
    check = {}
    if PASSWORD_CHECK.exists():
        check = json.loads(PASSWORD_CHECK.read_text(encoding="utf-8"))
    (profile / "Local State").write_text(
        json.dumps({"password_manager": check}), encoding="utf-8"
    )
    return profile


def _keep_password_check(profile):
    """Keep the answer the closed Chrome wrote, for the next profile; drop this one."""
    state = json.loads((profile / "Local State").read_text(encoding="utf-8"))
    check = {
        key: value
        for key, value in state.get("password_manager", {}).items()
        if key.startswith("os_password_")
    }
    kept = {}
    if PASSWORD_CHECK.exists():
        kept = json.loads(PASSWORD_CHECK.read_text(encoding="utf-8"))
    if check and check != kept:
        PASSWORD_CHECK.parent.mkdir(parents=True, exist_ok=True)
        # four workers keep it at once: a whole file replaces, never half, and
        # Windows refuses a replace while another's is under way: theirs is kept
        written = PASSWORD_CHECK.with_suffix(f".{os.getpid()}.tmp")
        written.write_text(json.dumps(check), encoding="utf-8")
        try:
            os.replace(written, PASSWORD_CHECK)
        except PermissionError:
            written.unlink()
    shutil.rmtree(profile, ignore_errors=True)


@functools.cache
def _chrome():
    """The test process's one Chrome, shared by its classes: a quit costs 2 s, a
    class's own Chrome spent 27 of drinks' 70 s closing. It quits when the process
    exits, its password answer kept after it."""
    profile = _profile_with_password_check()
    chrome_options = ChromeOptions()
    chrome_options.add_argument(f"--user-data-dir={profile}")
    chrome_options.add_argument("--disable-search-engine-choice-screen")
    # headless, so a run opens no window; a minimized one drew no animation frame
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--window-size=1280,900")
    browser = webdriver.Chrome(
        options=chrome_options,
        service=ChromeService(ChromeDriverManager().install()),
    )
    # exit handlers run last first: the browser quits, then its answer is kept
    atexit.register(_keep_password_check, profile)
    atexit.register(browser.quit)
    # the emulation keeps the page focused, which :focus-within needs
    browser.execute_cdp_cmd("Emulation.setFocusEmulationEnabled", {"enabled": True})
    return browser


class Browser(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.browser = _chrome()
        # a class starts as on a fresh Chrome: no page, cookie or size an earlier
        # class left (the live server's port is new each class, so its storage too)
        cls.browser.get("about:blank")
        cls.browser.execute_cdp_cmd("Network.clearBrowserCookies", {})
        cls.browser.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})

    def setUp(self):
        super().setUp()

        UserFactory()
        self.client.login(username="bob", password="123")
        cookie = self.client.cookies["sessionid"]

        self.browser.get(self.live_server_url)
        self.browser.add_cookie(
            {"name": "sessionid", "value": cookie.value, "secure": False, "path": "/"}
        )
        # each test starts logged in on the index; not refresh(), which reloads the
        # login the first get was sent to before the cookie existed
        self.browser.get(self.live_server_url)
        self.wait_until_idle()

    def wait_until_idle(self, timeout=10):
        # no query here mid-request: the test and the live server share one sqlite
        # connection; a streak, since a swap starts the next load-triggered requests
        quiet = 0

        def settled(browser):
            nonlocal quiet
            idle = browser.execute_script(
                "return document.readyState === 'complete'"
                " && !document.querySelector('.htmx-request')"
            )
            quiet = quiet + 1 if idle else 0
            return quiet == 3

        WebDriverWait(self.browser, timeout, poll_frequency=0.1).until(settled)

    def wait_two_frames(self):
        # a scroll's fade or Alpine's x-show lands a frame after what set it off
        self.browser.execute_async_script(
            "requestAnimationFrame(() => requestAnimationFrame(arguments[0]));"
        )

    def open_at(self, path: str, width: int):
        self.addCleanup(
            self.browser.execute_cdp_cmd, "Emulation.clearDeviceMetricsOverride", {}
        )
        self.browser.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
        self.open(path)

    def open(self, path: str):
        self.browser.get(f"{self.live_server_url}{path}")
        self.wait_until_idle()

    def reload_the_tab(self):
        """What a save's `reload` event does to the open tab."""
        self.browser.execute_script("htmx.trigger(document.body, 'reload');")
        self.wait_until_idle()
        self.wait_two_frames()

    def click_tab(self, name: str):
        self.browser.find_element(By.ID, f"tab-{name}").click()
        self.wait_until_idle()

    def skin(self, name: str, prop: str = "color") -> str:
        # `getPropertyValue("--skin-ink")` is the declared `#16222b`, which no computed
        # colour equals: a probe wearing the token gives Chrome's computed form
        return self._probe(name, prop, "'var(--skin-' + name + ')'")

    def faded(self, name: str) -> str:
        # the page's own `paperFaded`, from chart_paper.js: a page that loads it
        return self._probe(name, "color", "paperFaded('var(--skin-' + name + ')')")

    def _probe(self, name: str, prop: str, paint: str) -> str:
        read = self.browser.execute_script(
            "const [name, prop] = arguments;"
            " const root = getComputedStyle(document.documentElement);"
            " if (!root.getPropertyValue('--skin-' + name).trim()) return null;"
            " const probe = document.body.appendChild(document.createElement('span'));"
            f" probe.style[prop] = {paint};"
            " const read = getComputedStyle(probe)[prop];"
            " probe.remove();"
            " return read;",
            name,
            prop,
        )
        # a typo must not compare equal to Chrome's fallback for an unset property
        if read is None:
            raise KeyError(f"--skin-{name} is not set on :root")
        return read

    def style_of(self, selector: str, prop: str) -> str:
        """The computed `prop` of the first element `selector` finds."""
        return self.browser.execute_script(
            "return getComputedStyle(document.querySelector(arguments[0]))"
            "[arguments[1]];",
            selector,
            prop,
        )

    def read_chart(self, container: str, body: str, *args):
        # `body` reads `c`, the chart in `container`; its own arguments start at [1]
        return self.browser.execute_script(
            "const c = Highcharts.charts.find(c => c"
            "  && c.renderTo.id === arguments[0] && c.renderTo.isConnected);" + body,
            container,
            *args,
        )

    def overview_chart_drawn(self, path: str, container: str, tabs: tuple) -> bool:
        """Whether `container` holds a chart once `path` loads and `tabs` are clicked."""
        self.open(path)
        for tab in tabs:
            self.click_tab(tab)
        return self._chart_drawn_in(container)

    def search_help_on_load(self, path: str) -> tuple[str, list[bool]]:
        """(the Search help Switch's `aria-checked`, whether its fold and its note
        show, in that order) on `path`."""
        self.open(path)
        return (
            self._search_switch().get_attribute("aria-checked"),
            [
                part.is_displayed()
                for part in self.browser.find_elements(
                    By.CSS_SELECTOR,
                    "#search-form .search-help__fold, #search-form .search-help__note",
                )
            ],
        )

    def open_the_search_help(self, path: str, width: int = 1500):
        self.open_at(path, width)
        self._search_switch().click()
        self.wait_two_frames()

    def click_a_search_example(self, path: str, example: str) -> tuple[str, str]:
        """(the box's text, the Switch's `aria-checked`) once `example` is clicked in
        `path`'s unfolded Search help and its search has run."""
        self.open_the_search_help(path)
        self.browser.find_element(
            By.XPATH,
            f"//button[contains(@class, 'search-help__example')][.='{example}']",
        ).click()
        self.wait_until_idle()
        # found again: a search that swaps the whole tab draws a new Switch
        return (
            self.browser.find_element(By.ID, "id_search").get_attribute("value"),
            self._search_switch().get_attribute("aria-checked"),
        )

    def rect_of(self, selector: str) -> dict[str, float]:
        return self.browser.execute_script(
            "return document.querySelector(arguments[0]).getBoundingClientRect();",
            selector,
        )

    def _search_switch(self):
        return self.browser.find_element(By.CSS_SELECTOR, "#search-form .switch")

    def listed_rows(self, columns: tuple[str, ...]) -> list[dict[str, str]]:
        return [
            dict(zip(columns, [td.text for td in tr.find_elements(By.TAG_NAME, "td")]))
            for tr in self.browser.find_elements(By.CSS_SELECTOR, "#data tbody tr")
        ]

    def _chart_drawn_in(self, container: str) -> bool:
        return bool(
            self.browser.find_elements(
                By.CSS_SELECTOR, f"#{container} svg.highcharts-root"
            )
        )


@pytest.mark.webtest
class SkinTokens(browser.Browser):
    CHARTS = INDEX_TABS["charts"].url
    DETAILED = reverse("bookkeeping:detailed")
    EXPENSES_BAR = "#chart-expenses-container .highcharts-point"

    @parameterized.expand(
        [
            ("ink", "color", "color", "/", ".paper-skin .panel__title"),
            ("body", "fontFamily", "fontFamily", "/", ".paper-skin"),
            ("display", "fontFamily", "fontFamily", "/", ".paper-skin .panel__title"),
            ("data-tint", "color", "fill", CHARTS, EXPENSES_BAR),
            (
                "band",
                "color",
                "backgroundColor",
                DETAILED,
                ".month-table thead tr:last-child th",
            ),
            (
                "stripe",
                "color",
                "backgroundColor",
                DETAILED,
                ".month-table tbody tr:nth-child(2) td:nth-child(2)",
            ),
        ]
    )
    def test_skin_reads_what_an_element_wearing_the_token_reads(
        self, name, skin_prop, worn_prop, path, selector
    ):
        # two incomes: the band and stripe rows read a Detailed table's even row
        IncomeFactory()
        IncomeFactory(income_type=IncomeTypeFactory(title="Kitos"))
        self.open_at(path, 1280)

        assert self.skin(name, skin_prop) == self.style_of(selector, worn_prop)

    def test_skin_of_a_token_not_on_root_raises(self):
        with pytest.raises(KeyError, match="skin-no-such-token"):
            self.skin("no-such-token")

    @parameterized.expand(
        [
            ("data", "chart-incomes-expenses-container"),
            ("data-tint", "chart-balance-container"),
        ]
    )
    @time_machine.travel("1999-03-15")
    def test_faded_reads_what_the_page_paints_a_current_month_mark(self, name, chart):
        IncomeFactory(date=date(1999, 3, 1), price=50000)
        ExpenseFactory(date=date(1999, 12, 1), price=10000)
        self.open_at(self.CHARTS, 1500)

        current_month = self.read_chart(
            chart,
            "return getComputedStyle(c.series[0].points[2].graphic.element).fill;",
        )

        assert self.faded(name) == current_month

    @parameterized.expand([("data",), ("data-tint",)])
    def test_faded_differs_from_its_token(self, name):
        self.open_at(self.CHARTS, 1500)

        assert self.faded(name) != self.skin(name)


@pytest.mark.webtest
class ChartElement(browser.Browser):
    def test_a_read_that_returns_no_element_raises(self):
        self.open_at(INDEX_TABS["charts"].url, 1500)

        with pytest.raises(ValueError, match="returns no element"):
            self.chart_element("chart-balance-container", "return 0;")


@pytest.mark.webtest
class StatCardDelta(browser.Browser):
    # Planas' first Card, Pajamos, in the user's December 1999: its delta is the
    # month's incomes less their plan
    @parameterized.expand(
        [
            ("gain", 20000, 10000, "gain"),
            ("loss", 10000, 20000, "harm"),
            ("zero", 10000, 10000, "ink-muted"),
        ]
    )
    def test_a_delta_wears_its_signs_colour(self, _, income, plan, token):
        IncomeFactory(date=date(1999, 12, 1), price=income)
        IncomePlanFactory(year=1999, month=12, price=plan)
        self.open_at(reverse("bookkeeping:month"), 1500)
        self.click_tab("plan")

        assert self.style_of(".trend-card__note > span", "color") == self.skin(token)


# no headless shell installed: each launch of a process fails, the second being the
# next class's, and each must name the missing executable
LAUNCH_TWICE = """
import django
django.setup()
from project.core.tests.browser import Browser
for _ in range(2):
    try:
        Browser.setUpClass()
    except Exception as error:
        print(str(error).splitlines()[0])
"""
MISSING = "BrowserType.launch: Executable doesn't exist at"


@pytest.mark.webtest
def test_a_failed_launch_raises_its_own_error_on_every_call(tmp_path):
    env = {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}
    run = subprocess.run(
        [sys.executable, "-c", LAUNCH_TWICE],
        cwd=browser.TRACES.parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    first_lines = [line[: len(MISSING)] for line in run.stdout.splitlines()]
    assert first_lines == [MISSING, MISSING], run.stderr


# pytest collects neither: only BrowserCleanup's tests run their methods, each alone
class RedOrGreen(browser.Browser):
    __test__ = False

    def red(self):
        raise AssertionError("red")

    def green(self):
        pass


class RaisesInSetUp(browser.Browser):
    __test__ = False

    def open(self, path: str):
        raise RuntimeError("setUp raises once its context is open")

    def nothing(self):
        pass


def run_alone(test: unittest.TestCase) -> tuple[int, list[str], list[str]]:
    """(tests run, each failure's and each error's last traceback line), so a class
    that never set up reads as such."""
    result = unittest.TestResult()
    unittest.TestSuite([test]).run(result)
    return (
        result.testsRun,
        [trace.splitlines()[-1] for _, trace in result.failures],
        [trace.splitlines()[-1] for _, trace in result.errors],
    )


@pytest.mark.webtest
class BrowserCleanup(browser.Browser):
    # each inner test flushes the database at its end; these read none after it
    @parameterized.expand(
        [
            ("red", "red", (1, ["AssertionError: red"], []), True),
            ("green", "green", (1, [], []), False),
        ]
    )
    def test_a_trace_is_saved_only_for_a_red(self, _, method, outcome, saved):
        test = RedOrGreen(method)
        trace = self._no_trace_yet(test)

        assert (run_alone(test), trace.exists()) == (outcome, saved)

    def test_a_raise_in_setup_leaves_no_context_open(self):
        test = RaisesInSetUp("nothing")
        self._no_trace_yet(test)

        assert (run_alone(test), len(self.playwright_browser.contexts)) == (
            (1, [], ["RuntimeError: setUp raises once its context is open"]),
            # this test's own
            1,
        )

    def _no_trace_yet(self, test: unittest.TestCase) -> Path:
        trace = browser.TRACES / f"{test.id()}.zip"
        trace.unlink(missing_ok=True)
        self.addCleanup(trace.unlink, missing_ok=True)
        return trace
