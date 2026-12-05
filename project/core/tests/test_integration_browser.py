import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized
from playwright.sync_api import BrowserContext
from playwright.sync_api._generated import Tracing  # no public import

from ...bookkeeping.tabs import INDEX_TABS
from ...expenses.tests.factories import ExpenseFactory
from ...incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ...plans.tests.factories import IncomePlanFactory
from . import browser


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
        # a skinned page: on a blank one every token is missing
        self.open("/")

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
class IdleWait(browser.Browser):
    # a request that starts 60 ms after the page went quiet, as a swap's follow-up
    # load does; the wait reads the page only once it has ended
    FOLLOW_UP = """() => setTimeout(() => {
        const request = document.createElement('i');
        request.className = 'htmx-request';
        document.body.append(request);
        setTimeout(() => { request.remove(); window.followUpDone = true; }, 100);
    }, 60)"""

    def test_the_wait_outlasts_a_60_ms_pause_before_a_follow_up_request(self):
        # quiet first: a blank page's first wait polls late, inside the follow-up,
        # hiding the gap
        self.wait_until_idle()
        self.page.evaluate(self.FOLLOW_UP)
        self.wait_until_idle()

        assert self.page.evaluate("() => window.followUpDone === true")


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
    # the call that raises, after the context is made: only a cleanup added at once
    # closes it
    RAISES: tuple[type, str]

    def setUp(self):
        error = RuntimeError("setUp raises once its context is open")
        with mock.patch.object(*self.RAISES, side_effect=error):
            super().setUp()

    def nothing(self):
        pass


class RaisesInNewPage(RaisesInSetUp):
    __test__ = False
    RAISES = (BrowserContext, "new_page")


class RaisesInTracingStart(RaisesInSetUp):
    __test__ = False
    RAISES = (Tracing, "start")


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

    @parameterized.expand(
        [("new_page", RaisesInNewPage), ("tracing_start", RaisesInTracingStart)]
    )
    def test_a_raise_in_setup_leaves_no_context_open(self, _, helper):
        test = helper("nothing")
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


# a script of keeping's own whose top level runs and skips one block
PROBE_JS = "if (window.never) {\n  never();\n}\n"


def _serves(body: str):
    """A route handler serving <body> as a script; Playwright reads its arity, so a
    default argument would be handed the request."""
    return lambda route: route.fulfill(body=body, content_type="application/javascript")


class LoadsAProbeJs(browser.Browser):
    __test__ = False
    SCRIPTS = {"js/probe.js": PROBE_JS, "vendor/v.js": "var v = 1;\n"}

    def loaded(self):
        # beside it a vendor script, outside static/js/, which coverage leaves out
        self._load(["js/probe.js", "vendor/v.js"])

    def loaded_twice(self):
        # Chrome compiles a URL once however often a page names it: a query gives
        # the second load its own, on the same path
        self._load(["js/probe.js", "js/probe.js?again"])

    def _load(self, sources: list[str]):
        for path in {source.partition("?")[0] for source in sources}:
            self.page.route(f"**/static/{path}*", _serves(self.SCRIPTS[path]))
        self.page.set_content(
            "".join(
                f'<script src="{self.live_server_url}/static/{source}"></script>'
                for source in sources
            )
        )


# the variable mutate.py sets, spelled out: browser.JS_COVERAGE must stay this name
COVERAGE_VARIABLE = "MUTATE_JS_COVERAGE"
PROBE_ID = "p/t.py::T::test_x[a b]"
# its one load: the top level's range, then the block's, never run
PROBE_RANGES = [
    [0, len(PROBE_JS), 1],
    [PROBE_JS.index("{"), PROBE_JS.index("}") + 1, 0],
]
PROBE_LINE = {PROBE_ID: {"static:js/probe.js": [PROBE_RANGES]}}


def _asked(folder):
    return {COVERAGE_VARIABLE: folder}


@pytest.mark.webtest
class JsCoverage(browser.Browser):
    # every run under mutate.py's baseline inherits the folder's name; the probe runs
    # in the folder, so a file written under an empty name lands there too
    @parameterized.expand(
        [
            ("asked", _asked, ["loaded"], [PROBE_LINE]),
            ("named empty", lambda folder: {COVERAGE_VARIABLE: ""}, ["loaded"], []),
            ("not named", lambda folder: {}, ["loaded"], []),
            (
                "loaded twice in a test",
                _asked,
                ["loaded_twice"],
                [{PROBE_ID: {"static:js/probe.js": [PROBE_RANGES, PROBE_RANGES]}}],
            ),
            # one process: both lines go to one file
            ("two tests", _asked, ["loaded", "loaded"], [PROBE_LINE, PROBE_LINE]),
        ]
    )
    def test_the_js_ranges_a_test_ran_are_written_only_when_asked(
        self, _, env, methods, want
    ):
        others = {k: v for k, v in os.environ.items() if k != COVERAGE_VARIABLE}
        with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
            with mock.patch.dict(os.environ, others | env(folder), clear=True):
                outcomes = [run_alone(self._probe(method)) for method in methods]
            written = [
                json.loads(line)
                for path in Path(folder).glob("*.jsonl")
                for line in path.read_text(encoding="utf-8").splitlines()
            ]

        assert (outcomes, written) == ([(1, [], [])] * len(methods), want)

    def _probe(self, method: str) -> LoadsAProbeJs:
        probe = LoadsAProbeJs(method)
        probe.pytest_id = PROBE_ID
        return probe

    def test_a_webtest_knows_its_pytest_id(self):
        assert self.pytest_id == (
            "project/core/tests/test_integration_browser.py"
            "::JsCoverage::test_a_webtest_knows_its_pytest_id"
        )
