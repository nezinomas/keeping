import atexit
import functools
import itertools
import json
import os
import unittest
from pathlib import Path
from urllib.parse import urlparse

import pytest
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from ...users.tests.factories import UserFactory

# an overview chart's rows: on load, and back on its tab after another
CHART_ARRIVALS = [("on_load", ()), ("after_a_tab_swap", ("data", "index"))]
# how a post fails, each a handler of `page.route`: answered 500, or never sent
FAILED_POSTS = [
    ("server_error", lambda route: route.fulfill(status=500, body="error")),
    ("no_network", lambda route: route.abort()),
]
# whether an element's top edge is what the screen shows at its place: not scrolled
# away, nor under a bar
TOP_IS_SEEN = """element => {
    const { x, y, width } = element.getBoundingClientRect();
    return element.contains(document.elementFromPoint(x + width / 2, y + 2));
}"""
# the tip a body reads: `selector` in its arguments
FIND_TIP = "const tip = document.querySelector(selector);"
# the one table `selector` names, strict as a locator: a second match or none raises
_ONE_TABLE = """const found = document.querySelectorAll(selector);
if (found.length !== 1) throw new Error(`${selector} matches ${found.length}`);
const table = found[0];"""
# one pixel past the top of the table `selector` names, the scroll event dispatched:
# a window that draws no frame fires none (Webtests lessons)
SCROLL_PAST_THE_TOP_OF = f"""(selector) => {{
{_ONE_TABLE}
window.scrollTo(0, table.getBoundingClientRect().top + window.scrollY + 1);
window.dispatchEvent(new Event('scroll'));
}}"""
# whether the head of the table `selector` names is pinned: the sticky-table-headers
# library's own state of it
PINNED = f"""(selector) => {{
{_ONE_TABLE}
const pin = window.dataStore && window.dataStore.get(table, 'stickyThead');
return Boolean(pin && pin.isSticky);
}}"""
# a streak of quiet polls, counted afresh for each wait (its token) and after a load
IDLE = """([token, needed]) => {
    const idle = document.readyState === 'complete'
        && !document.querySelector('.htmx-request');
    if (window.idleStreak?.token !== token) window.idleStreak = {token, quiet: 0};
    window.idleStreak.quiet = idle ? window.idleStreak.quiet + 1 : 0;
    return window.idleStreak.quiet >= needed;
}"""
WIDTH, HEIGHT = 1280, 900
# seconds each step of `race` may take: the held request, `second`, its answer drawn
RACE_WAIT = 5
# milliseconds, Playwright's default for every wait, which it offers no getter for
PLAYWRIGHT_TIMEOUT = 30_000
# a fresh clone's webtests without the browser: skipped, so `uv run pytest` ends
# green; webtests.sh counts a skip as red
NO_BROWSER = (
    "no Playwright browser: run `uv run playwright install chromium --only-shell`"
)
TRACES = Path(__file__).resolve().parents[3] / ".pytest_cache" / "traces"
# the folder `.plans/playbooks/mutate.py` reads the JS lines each webtest ran from
JS_COVERAGE = "MUTATE_JS_COVERAGE"
_waits = itertools.count()
# Firefox focuses the header's button as a dialog opens, where Chromium takes the form
FOCUS_AS_FIREFOX = """
const { showModal } = HTMLDialogElement.prototype;
HTMLDialogElement.prototype.showModal = function () {
    showModal.call(this);
    this.querySelector('.modal-close')?.focus();
};
"""


@functools.cache
def _browser():
    """The test process's one browser, Playwright's headless shell, which asks
    Windows nothing, so a run fails no sign-in, closed when the process exits."""
    # Playwright's loop runs in the test thread, where every ORM call (a factory,
    # client.force_login) would otherwise raise SynchronousOnlyOperation
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
    playwright = sync_playwright().start()
    try:
        # its scrollbar kept, as a desktop Chrome's: hidden, a page is 15px wider and
        # the widths a webtest reads are not the user's
        browser = playwright.chromium.launch(ignore_default_args=["--hide-scrollbars"])
    except Exception:
        # a driver left running fails the next class's start with a loop error,
        # which hides this one
        playwright.stop()
        raise
    # exit handlers run last first: the browser closes, then Playwright stops
    atexit.register(playwright.stop)
    atexit.register(browser.close)
    return browser


# the charts on the page: Highcharts keeps an empty slot for a destroyed chart, and a
# chart whose box an htmx swap took away
LIVE_CHARTS = "Highcharts.charts.filter(c => c && c.renderTo.isConnected)"
FITS_ITS_BOX = "c.chartWidth === parseInt(getComputedStyle(c.renderTo).width)"

# the open tooltip's text, on `c`, the chart a `read_chart` script runs on
TOOLTIP_SPAN = "c.tooltip.container.querySelector('.highcharts-tooltip span')"
# opens `c`'s tooltip on the first point of every series
TOOLTIP_ON_THE_FIRST = "c.tooltip.refresh(c.series.map(s => s.points[0]));"


def _on_chart(body: str) -> str:
    """A function of `[container, ...args]` running `body` on `c`, the chart drawn in
    `container`."""
    return (
        "([container, ...args]) => {"
        f" const c = {LIVE_CHARTS}.find(c => c.renderTo.id === container);"
        f" {body} }}"
    )


class _Watched:
    """A test's result that remembers whether the test went red."""

    def __init__(self, result):
        self.wrapped = result
        self.red = False

    def __getattr__(self, name):
        return getattr(self.wrapped, name)

    def addError(self, test, err):  # noqa: N802, unittest's name
        self.red = True
        self.wrapped.addError(test, err)

    def addFailure(self, test, err):  # noqa: N802, unittest's name
        self.red = True
        self.wrapped.addFailure(test, err)


class Browser(StaticLiveServerTestCase):
    # the id V8's coverage is written under; a test run outside pytest names its own
    pytest_id = ""

    @pytest.fixture(autouse=True)
    def _take_pytest_id(self, request):
        # not PYTEST_CURRENT_TEST, whose form pytest says may change in any release
        self.pytest_id = request.node.nodeid

    @classmethod
    def setUpClass(cls):
        # the browser first: a live server started before Playwright's loop shares no
        # connection with a TestCase webtest, whose transaction locks it out (a 500)
        try:
            cls.playwright_browser = _browser()
        except PlaywrightError as error:
            if "Executable doesn't exist" not in error.message:
                raise
            raise unittest.SkipTest(NO_BROWSER) from error
        super().setUpClass()

    def setUp(self):
        super().setUp()

        self.client.force_login(UserFactory())
        cookie = self.client.cookies["sessionid"]

        context = self.playwright_browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT}
        )
        # at once, so a raise later in setUp leaves no context open
        self.addCleanup(context.close)
        context.tracing.start(screenshots=True, snapshots=True)
        # after start, so a failed start leaves no stop to raise; cleanups run last
        # first, so the trace stops before its context closes
        self.addCleanup(self._stop_tracing, context)
        self.page = context.new_page()
        self.cdp = context.new_cdp_session(self.page)
        # the emulation keeps the page focused, which :focus-within needs
        self.cdp.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        if folder := os.environ.get(JS_COVERAGE, ""):
            self._cover_js(Path(folder))
        context.add_cookies(
            [{"name": "sessionid", "value": cookie.value, "url": self.live_server_url}]
        )
        # no page here: the test's own open() is its first load

    def run(self, result=None):
        self.watched = _Watched(result or self.defaultTestResult())
        return super().run(self.watched)

    def _cover_js(self, folder: Path):
        """V8's block coverage of the test's pages, written to <folder> as it ends,
        for `mutate.py`, which runs a JS mutant first on the tests that ran its line."""
        self.cdp.send("Profiler.enable", {})
        self.cdp.send(
            "Profiler.startPreciseCoverage", {"callCount": False, "detailed": True}
        )
        # added after the context's, so it runs before the context closes
        self.addCleanup(self._write_js_coverage, folder)

    def _write_js_coverage(self, folder: Path):
        """One line for the test, `{pytest id: {"static:js/x.js": [ranges] a load}}`,
        each range `[start, end, count]`; only keeping's own scripts, as a vendor
        library is never mutated and holds thousands of ranges."""
        own = f"{settings.STATIC_URL}js/"
        ran = {}
        for script in self.cdp.send("Profiler.takePreciseCoverage", {})["result"]:
            path = urlparse(script["url"]).path
            if path.startswith(own):
                key = f"static:{path.removeprefix(settings.STATIC_URL)}"
                ran.setdefault(key, []).append(
                    [
                        [run["startOffset"], run["endOffset"], run["count"]]
                        for function in script["functions"]
                        for run in function["ranges"]
                    ]
                )
        # an xdist worker is a process: each appends to its own file
        with (folder / f"{os.getpid()}.jsonl").open(
            "a", encoding="utf-8", newline="\n"
        ) as written:
            written.write(f"{json.dumps({self.pytest_id: ran})}\n")

    def _stop_tracing(self, context):
        # a trace only of a red, which the result hears of before the cleanups run
        if self.watched.red:
            context.tracing.stop(path=TRACES / f"{self.id()}.zip")
        else:
            context.tracing.stop()

    def wait_until_idle(self, timeout=10):
        # no query mid-request: the test and live server share one sqlite connection
        # 3 quiet 50 ms polls (~100 ms) outlast a swap's follow-up request; 2 do not
        self.page.wait_for_function(
            IDLE, arg=[next(_waits), 3], polling=50, timeout=timeout * 1000
        )

    def wait_two_frames(self):
        # a scroll's fade or Alpine's x-show lands a frame after what set it off
        self.page.evaluate(
            "() => new Promise(done =>"
            " requestAnimationFrame(() => requestAnimationFrame(done)))"
        )

    def reflow_to(self, width: int, container: str):
        """The page resized to `width`, once the chart in `container` has redrawn as
        wide as its box: the scrollbar's own late reflow changes its width first."""
        before = self.read_chart(container, "return c.chartWidth;")
        self.page.set_viewport_size({"width": width, "height": HEIGHT})
        self.page.wait_for_function(
            "([id, before]) => Highcharts.charts.some(c => c"
            f" && c.renderTo.id === id && c.chartWidth !== before && {FITS_ITS_BOX})",
            arg=[container, before],
        )
        self.wait_two_frames()

    def open_at(self, path: str, width: int):
        self.page.set_viewport_size({"width": width, "height": HEIGHT})
        self.open(path)

    def open(self, path: str):
        self.page.goto(f"{self.live_server_url}{path}")
        self.wait_until_idle()

    def focus_dialogs_as_firefox(self):
        """Called before `open`."""
        self.page.add_init_script(FOCUS_AS_FIREFOX)

    def watch_page_errors(self) -> list[str]:
        """The errors the page throws from now on: called before `open`, a throw on
        the first draw is caught."""
        errors = []
        self.page.on("pageerror", lambda error: errors.append(str(error)))
        return errors

    def send_reload(self):
        """A save's `reload` event, its request not waited for."""
        self.page.evaluate("() => htmx.trigger(document.body, 'reload')")

    def reload_the_tab(self):
        """What a save's `reload` event does to the open tab."""
        self.send_reload()
        self.wait_until_idle()
        self.wait_two_frames()

    def click_tab(self, name: str):
        self.page.locator(f"#tab-{name}").click()
        self.wait_until_idle()

    def race(self, held: str, first, second, drawn: str):
        """`first` sends a request whose url holds `held`: the server answers it at once,
        the page only once `second`'s answer is drawn (`drawn`, a JS predicate), so
        the first answer arrives last. What `#tab_content` held before `second` is
        marked `data-old`."""
        answers = []
        try:
            # 340 ms into the held request the scrim takes clicks (its reveal's delay
            # and half its run), and a busy CPU puts `second` past it
            self.cdp.send("Animation.setPlaybackRate", {"playbackRate": 0})
            try:
                self._hold(held, first, answers)
                self._within_race_wait(held, "`second`", second)
            finally:
                self.cdp.send("Animation.setPlaybackRate", {"playbackRate": 1})
            self._within_race_wait(
                held, f"`drawn` ({drawn})", lambda: self.page.wait_for_function(drawn)
            )
        finally:
            # a route left held warns from a later test, once its handler is collected
            for route, response in answers:
                route.fulfill(response=response)
        self.wait_until_idle()
        self.wait_two_frames()

    def _within_race_wait(self, held: str, step: str, act):
        """`act`, each Playwright wait in it cut to `RACE_WAIT`, a timeout naming
        `step` of the race on `held`."""
        self.page.set_default_timeout(RACE_WAIT * 1000)
        try:
            act()
        except PlaywrightTimeoutError as error:
            raise AssertionError(
                f"race on {held}: {step} not done in {RACE_WAIT} s"
            ) from error
        finally:
            self.page.set_default_timeout(PLAYWRIGHT_TIMEOUT)

    def _hold(self, held: str, first, answers: list):
        """Into `answers` the (route, answer) of the request `first` sends, held;
        `#tab_content`'s elements marked `data-old`."""
        # a route left once the held one is used up: with none, Playwright stops
        # intercepting as the answer goes out, and a request sent just then hangs
        self.page.route("**/*", lambda route: route.fallback())
        self.page.route(
            lambda url: held in url,
            lambda route: answers.append((route, route.fetch())),
            times=1,
        )
        first()
        self._wait_for_route(held, answers)
        self.page.evaluate(
            "() => document.querySelectorAll('#tab_content *')"
            ".forEach(element => { element.dataset.old = ''; })"
        )

    def _wait_for_route(self, held: str, routed: list):
        # the route's handler runs only while Playwright waits
        for _ in range(RACE_WAIT * 50):
            if routed:
                break
            self.page.wait_for_timeout(20)
        assert len(routed) == 1, f"no request to {held} reached its route"

    def hold_request(self, url: str, act):
        """The route of the request `act` sends to `url`, unanswered until its
        `continue_()`."""
        routes = []
        self.page.route(f"**{url}", lambda route: routes.append(route))
        act()
        self._wait_for_route(url, routes)
        return routes[0]

    def force_hover(self, selector: str):
        """DevTools holds `:hover` on the element, as a pointer resting on it."""
        root = self.cdp.send("DOM.getDocument", {})["root"]["nodeId"]
        node = self.cdp.send(
            "DOM.querySelector", {"nodeId": root, "selector": selector}
        )
        self.cdp.send("CSS.enable", {})
        self.cdp.send(
            "CSS.forcePseudoState",
            {"nodeId": node["nodeId"], "forcedPseudoClasses": ["hover"]},
        )

    def read_chart(self, container: str, body: str, *args):
        return self.page.evaluate(_on_chart(body), [container, *args])

    def chart_element(self, container: str, body: str):
        """The element `body` returns from the chart in `container`, as a handle: an
        element is no value `read_chart` can hand back."""
        element = self.page.evaluate_handle(_on_chart(body), [container]).as_element()
        if not element:
            raise ValueError(f"{body!r} returns no element from #{container}'s chart")
        return element

    def wait_for_chart(self, container: str, body: str, timeout=5):
        """Until `body`, run on the chart in `container`, returns true."""
        self.page.wait_for_function(
            _on_chart(body), arg=[container], timeout=timeout * 1000
        )

    def wait_for_charts_to_fit(self):
        """Until every chart is as wide as its box: one drawn before the scrollbar
        showed reflows 100 ms later, its axes until then the wider chart's."""
        self.page.wait_for_function(
            f"() => {LIVE_CHARTS}.every(c => {FITS_ITS_BOX})",
            timeout=5000,
        )

    def y_axis_labels(self, container: str) -> list[str]:
        """The y axis' labels of the chart in `container`, once every chart fits."""
        self.wait_for_charts_to_fit()
        return self.read_chart(
            container,
            "return [...c.container.querySelectorAll('.highcharts-yaxis-labels text')]"
            ".map(t => t.textContent);",
        )

    def overview_charts_drawn(self, path: str, container: str, tabs: tuple) -> int:
        """How many charts `container` holds once `path` loads and `tabs` are
        clicked."""
        self.open(path)
        for tab in tabs:
            self.click_tab(tab)
        return self._charts_drawn_in(container)

    def open_the_search_help(self, path: str):
        self.open(path)
        self.search_help_button().click()
        self.wait_two_frames()

    def click_a_search_example(self, path: str, example: str) -> tuple[str, bool, bool]:
        """(the box's text, whether the Search help's card shows, whether the box
        holds the focus) once `example` is clicked in `path`'s open card and its
        search has run."""
        self.open_the_search_help(path)
        self.page.locator(
            f"xpath=//button[contains(@class, 'search-help__example')][.='{example}']"
        ).click()
        self.wait_until_idle()
        self.wait_two_frames()
        # found again: a search that swaps the whole tab draws a new card
        box = self.page.locator("#id_search")
        return (
            box.input_value(),
            self.page.locator("#search-help").is_visible(),
            box.evaluate("b => b === document.activeElement"),
        )

    def search_help_state(self) -> tuple[bool, str, bool]:
        """(whether the Search help's card shows, its **?**'s `aria-expanded`,
        whether the **?** holds the focus)."""
        button = self.search_help_button()
        return (
            self.page.locator("#search-help").is_visible(),
            button.get_attribute("aria-expanded"),
            button.evaluate("b => b === document.activeElement"),
        )

    def search_help_button(self):
        return self.page.locator("#search-form .search-form__help")

    def listed_rows(self, columns: tuple[str, ...]) -> list[dict[str, str]]:
        cells = self.page.locator("#data tbody tr").evaluate_all(
            "rows => rows.filter(tr => tr.checkVisibility()).map(tr =>"
            " [...tr.querySelectorAll('td')].map(td => td.innerText.trim()))"
        )
        return [dict(zip(columns, row)) for row in cells]

    def _charts_drawn_in(self, container: str) -> int:
        return self.page.locator(f"#{container} svg.highcharts-root").count()
