import atexit
import functools
import itertools
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright

from ...users.tests.factories import UserFactory

# an overview chart's rows: on load, and back on its tab after another
CHART_ARRIVALS = [("on_load", ()), ("after_a_tab_swap", ("data", "index"))]
# a tip's bubble is a ::before, with no rect: a point in it answers with its .tip, every
# 4th pixel to find it, then each around its edge; the bodies read `selector`
FIND_TIP = "const tip = document.querySelector(selector);"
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
NO_ANCHORING = """() => {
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
}"""
# a streak of quiet polls, counted afresh for each wait (its token) and after a load
IDLE = """([token, needed]) => {
    const idle = document.readyState === 'complete'
        && !document.querySelector('.htmx-request');
    if (window.idleStreak?.token !== token) window.idleStreak = {token, quiet: 0};
    window.idleStreak.quiet = idle ? window.idleStreak.quiet + 1 : 0;
    return window.idleStreak.quiet >= needed;
}"""
WIDTH, HEIGHT = 1280, 900
TRACES = Path(__file__).resolve().parents[3] / ".pytest_cache" / "traces"
# the folder `.plans/playbooks/mutate.py` reads the JS lines each webtest ran from
JS_COVERAGE = "MUTATE_JS_COVERAGE"
_waits = itertools.count()


@functools.cache
def _browser():
    """The test process's one browser, Playwright's headless shell (ticket 30: it
    asks Windows nothing, so a run fails no sign-in), closed when the process
    exits."""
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
        cls.playwright_browser = _browser()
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

    def open_at(self, path: str, width: int):
        self.page.set_viewport_size({"width": width, "height": HEIGHT})
        self.open(path)

    def open(self, path: str):
        self.page.goto(f"{self.live_server_url}{path}")
        self.wait_until_idle()

    def reload_the_tab(self):
        """What a save's `reload` event does to the open tab."""
        self.page.evaluate("() => htmx.trigger(document.body, 'reload')")
        self.wait_until_idle()
        self.wait_two_frames()

    def click_tab(self, name: str):
        self.page.locator(f"#tab-{name}").click()
        self.wait_until_idle()

    def focus_tip(self, selector: str, inline: str = "nearest"):
        """The tip centred in the window and focused, as a Tab to it opens it."""
        self.page.evaluate(
            "([selector, inline]) => {"
            + FIND_TIP
            + " tip.scrollIntoView({block: 'center', inline: inline});"
            " tip.focus({preventScroll: true}); }",
            [selector, inline],
        )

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

    def skin(self, name: str, prop: str = "color") -> str:
        # `getPropertyValue("--skin-ink")` is the declared `#16222b`, which no computed
        # colour equals: a probe wearing the token gives Chrome's computed form
        return self._probe(name, prop, "'var(--skin-' + name + ')'")

    def faded(self, name: str) -> str:
        # the page's own `paperFaded`, from chart_paper.js: a page that loads it
        return self._probe(name, "color", "paperFaded('var(--skin-' + name + ')')")

    def _probe(self, name: str, prop: str, paint: str) -> str:
        read = self.page.evaluate(
            "([name, prop]) => {"
            " const root = getComputedStyle(document.documentElement);"
            " if (!root.getPropertyValue('--skin-' + name).trim()) return null;"
            " const probe = document.body.appendChild(document.createElement('span'));"
            f" probe.style[prop] = {paint};"
            " const read = getComputedStyle(probe)[prop];"
            " probe.remove();"
            " return read; }",
            [name, prop],
        )
        # a typo must not compare equal to Chrome's fallback for an unset property
        if read is None:
            raise KeyError(f"--skin-{name} is not set on :root")
        return read

    def style_of(self, selector: str, prop: str) -> str:
        """The computed `prop` of the first element `selector` finds."""
        return self.page.evaluate(
            "([selector, prop]) => getComputedStyle(document.querySelector(selector))"
            "[prop]",
            [selector, prop],
        )

    def px_of(self, selector: str, prop: str) -> float:
        """`style_of` for a length, in px: a keyword (`normal`, `auto`) raises."""
        return float(self.style_of(selector, prop).removesuffix("px"))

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
            f"() => {LIVE_CHARTS}"
            ".every(c => c.chartWidth === parseInt(getComputedStyle(c.renderTo).width))",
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

    def search_help_on_load(self, path: str) -> tuple[str, list[bool]]:
        """(the Search help Switch's `aria-checked`, whether its fold and its note
        show, in that order) on `path`."""
        self.open(path)
        return (
            self._search_switch().get_attribute("aria-checked"),
            [
                part.is_visible()
                for part in self.page.locator(
                    "#search-form .search-help__fold, #search-form .search-help__note"
                ).all()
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
        self.page.locator(
            f"xpath=//button[contains(@class, 'search-help__example')][.='{example}']"
        ).click()
        self.wait_until_idle()
        # found again: a search that swaps the whole tab draws a new Switch
        return (
            self.page.locator("#id_search").input_value(),
            self._search_switch().get_attribute("aria-checked"),
        )

    def rect_of(self, selector: str) -> dict[str, float]:
        # a DOMRect's fields are getters, which no evaluate hands back: its toJSON
        return self.page.evaluate(
            "(selector) => document.querySelector(selector)"
            ".getBoundingClientRect().toJSON()",
            selector,
        )

    def _search_switch(self):
        return self.page.locator("#search-form .switch")

    def listed_rows(self, columns: tuple[str, ...]) -> list[dict[str, str]]:
        cells = self.page.locator("#data tbody tr").evaluate_all(
            "rows => rows.map(tr =>"
            " [...tr.querySelectorAll('td')].map(td => td.innerText.trim()))"
        )
        return [dict(zip(columns, row)) for row in cells]

    def _charts_drawn_in(self, container: str) -> int:
        return self.page.locator(f"#{container} svg.highcharts-root").count()
