from datetime import date
from urllib.parse import urlparse

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...accounts.tests.factories import AccountFactory
from ...core.tests.browser import Browser
from ...expenses.tests.receipts.pdfs import FIXTURES
from ...journals.models import Journal
from ...users.models import User
from ..models import CountType
from .factories import CountFactory, CountTypeFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db


def _links(test, selector):
    """(url, label) of each link `selector` finds."""
    return [
        (link.get_attribute("href"), link.text_content().strip())
        for link in test.page.locator(selector).all()
    ]


def _open_the_new_counter_form(test):
    """The new Counter's form, from the launcher's list."""
    test.page.keyboard.press("Control+k")
    test.page.locator(
        f"#launcher button[hx-get='{reverse('counts:type_new')}']"
    ).click()
    test.wait_until_idle()


# the quick-add bar's Counter menu and the pill that opens it
MENU_PILL = ".quick-add__bar .dropdown__btn"
COUNTER_MENU = ".quick-add__bar .dropdown__menu"


def _open_the_delete_form(test):
    """The open Counter's delete form, from the Counter menu."""
    test.page.locator(MENU_PILL).click()
    test.wait_until_idle()

    test.page.locator(f"{COUNTER_MENU} button[hx-get*='/counts/type/delete/']").click()
    test.wait_until_idle()


# the Counters each menu links: the quick-add bar's and the navbar's own, not *Daugiau*
QUICK_ADD_MENU = f"{COUNTER_MENU} a"
NAVBAR_MENU = "nav#main-nav #menu-counts a[href^='/counts/']"
# the Counters' column of *Daugiau*
MORE_COLUMN = "#menu-more .nav-more > div:has(> a[href='/counts/']) a"


def _store_a_counter(test, title):
    """The open new Counter's form, typed and sent, its dialog closed."""
    test.page.locator("#id_title").fill(title)
    test.page.locator("#_close").click()
    test.wait_until_idle()


@pytest.mark.webtest
class CountsIntegrationTests(Browser):
    def test_a_deleted_counter_hands_over_to_the_counter_left(self):
        kept = CountTypeFactory(title="-AAA-")

        self.open("/counts/")

        _open_the_new_counter_form(self)

        self.page.locator("#id_title").fill("-XXX-")
        self.page.locator("#_close").click()
        self.wait_until_idle()

        _open_the_delete_form(self)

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

    @parameterized.expand(
        [
            (
                "first_counter",
                lambda: counter_url("counts:index", CountTypeFactory(title="-AAA-")),
                "-AAA- | Apžvalga",
                [("-AAA-", True)],
            ),
            ("no_counter", lambda: reverse("counts:empty"), "-JOURNAL-", []),
        ]
    )
    def test_a_tab_of_a_counter_deleted_elsewhere_leaves_its_page(
        self, _, landing, title, named
    ):
        # the page of none is titled by the journal
        Journal.objects.update(title="-JOURNAL-")
        url = landing()
        gone = CountTypeFactory(title="-XXX-")
        self.open(counter_url("counts:index", gone))
        gone.delete()

        self.click_tab("history")

        # the Counter menu's pill is the page's own name for its Counter
        assert (
            self.page.title(),
            urlparse(self.page.url).path,
            [
                (pill.inner_text().strip(), pill.is_visible())
                for pill in self.page.locator(MENU_PILL).all()
            ],
        ) == (title, url, named)

    def test_a_counter_added_elsewhere_leaves_the_page_open(self):
        AccountFactory()
        self.open("/expenses/import/")
        self.page.locator("#id_receipt_pdf").set_input_files(FIXTURES / "maxima.pdf")
        self.page.locator("#upload button").click()
        self.wait_until_idle()
        price = self.page.locator('[name="form-0-price"]')
        price.fill("12,34")
        # gone once the page is loaded again
        self.page.evaluate("() => { window.sameLoad = true; }")

        # by script: the button sits in the launcher's closed list
        self.page.locator(
            f"button[hx-get='{reverse('counts:type_new')}']"
        ).first.evaluate("button => button.click()")
        self.wait_until_idle()
        _store_a_counter(self, "-XXX-")

        assert (
            urlparse(self.page.url).path,
            self.page.evaluate("() => window.sameLoad === true"),
            self.page.locator("#mainModalContainer").is_visible(),
            list(CountType.objects.values_list("title", flat=True)),
            price.input_value(),
        ) == ("/expenses/import/", True, False, ["-XXX-"], "12,34")

    # *Kiek* stands last, so at 800 the bar has no room for it; with no Counter its item
    # has no chevron
    @parameterized.expand(
        [
            ("the_bar", 1500, "counts", NAVBAR_MENU, ["-AAA-"], ["-AAA-", "-XXX-"]),
            ("the_first_one", 1500, "counts", NAVBAR_MENU, [], ["-XXX-"]),
            (
                "daugiau",
                800,
                "more",
                MORE_COLUMN,
                ["-AAA-"],
                ["Kiek", "-AAA-", "-XXX-"],
            ),
        ]
    )
    def test_a_counter_added_elsewhere_is_in_the_menu_at_once(
        self, _, width, menu, links, kept, listed
    ):
        for title in kept:
            CountTypeFactory(title=title)
        User.objects.update(menu_sometimes=["counts"])
        errors = self.watch_page_errors()
        self.open_at("/incomes/", width)

        _open_the_new_counter_form(self)
        _store_a_counter(self, "-XXX-")
        self.page.locator(f"#main-nav [popovertarget='menu-{menu}']").click()
        self.wait_two_frames()

        assert (
            urlparse(self.page.url).path,
            [
                link.inner_text().strip()
                for link in self.page.locator(links).all()
                if link.is_visible()
            ],
            errors,
        ) == ("/incomes/", listed, [])

    # the first answer, read before the later saves, never lands last
    def test_counters_added_while_the_menu_loads_are_all_in_it(self):
        self.open_at("/incomes/", 1500)
        _open_the_new_counter_form(self)
        self.page.locator("#id_title").fill("-AAA-")
        held = []

        # no times=1: as a page's only route goes, a request sent just then hangs
        def hold_the_first(route):
            if held:
                route.fallback()
            else:
                held.append((route, route.fetch()))

        self.page.route(f"**{reverse('counts:menu')}", hold_the_first)
        with self.page.expect_request(f"**{reverse('counts:menu')}"):
            self.page.locator("#_close").click()

        for title in ("-BBB-", "-CCC-"):
            # no wait_until_idle: the held load keeps the page busy
            self.page.keyboard.press("Control+k")
            self.page.locator(
                f"#launcher button[hx-get='{reverse('counts:type_new')}']"
            ).click()
            self.page.locator("#id_title").fill(title)
            self.page.locator("#_close").click()
            self.page.locator("#mainModal form").wait_for(state="detached")
        [(route, answer)] = held
        route.fulfill(response=answer)
        self.wait_until_idle()

        assert [title for _, title in _links(self, NAVBAR_MENU)] == [
            "-AAA-",
            "-BBB-",
            "-CCC-",
        ]

    # the row may be stored all the same
    def test_a_counter_whose_save_got_no_answer_is_in_the_menu(self):
        self.open_at("/incomes/", 1500)
        _open_the_new_counter_form(self)
        CountTypeFactory(title="-XXX-")
        # no times=1: as a page's only route goes, a request sent just then hangs
        self.page.route(f"**{reverse('counts:type_new')}", lambda route: route.abort())

        _store_a_counter(self, "-XXX-")
        self.page.keyboard.press("Escape")
        # the menu loads on the dialog's close event, which waits for a frame
        self.page.locator("#mainModal .modal-form").wait_for(state="detached")
        self.wait_until_idle()

        assert _links(self, NAVBAR_MENU) == [
            (counter_url("counts:index", CountType.objects.get()), "-XXX-")
        ]

    # stored, it would open; its page unopened, the menu alone can show it
    def test_a_counters_page_lists_one_whose_save_got_no_answer(self):
        self.open_at(counter_url("counts:index", CountTypeFactory(title="-AAA-")), 1500)
        _open_the_new_counter_form(self)
        CountTypeFactory(title="-XXX-")
        self.page.route(f"**{reverse('counts:type_new')}", lambda route: route.abort())
        self.page.locator("#id_title").fill("-XXX-")
        self.page.locator("#_close").click()
        self.wait_until_idle()

        self.page.keyboard.press("Escape")
        # the menu loads on the dialog's close event, which waits for a frame
        self.page.locator("#mainModal .modal-form").wait_for(state="detached")
        self.wait_until_idle()

        assert [title for _, title in _links(self, NAVBAR_MENU)] == ["-AAA-", "-XXX-"]

    def test_the_delete_button_waits_for_the_counter_s_title(self):
        CountTypeFactory(title="-XXX-")
        self.open("/counts/")
        _open_the_delete_form(self)
        delete = self.page.locator("#_close")
        untyped = delete.is_disabled()

        self.page.locator("#delete-confirm").fill("-XX")
        wrong = delete.is_disabled()

        self.page.locator("#delete-confirm").fill("-XXX-")

        assert (untyped, wrong, delete.is_disabled()) == (True, True, False)

    def test_a_delete_form_that_waits_for_a_title_holds_the_focus(self):
        CountTypeFactory(title="-XXX-")
        self.focus_dialogs_as_firefox()
        self.open("/counts/")

        _open_the_delete_form(self)

        assert self.page.evaluate("() => document.activeElement.id") == "delete-form"

    def test_a_closed_delete_form_gives_the_focus_to_the_shut_menus_button(self):
        CountTypeFactory(title="-XXX-")
        self.open("/counts/")
        _open_the_delete_form(self)

        self.page.keyboard.press("Escape")
        self.page.locator("#mainModal .modal-form").wait_for(state="detached")

        assert (
            self.page.locator(COUNTER_MENU).is_visible(),
            self.page.evaluate(
                "() => document.activeElement.getAttribute('popovertarget')"
            ),
        ) == (False, "counter-menu")

    @time_machine.travel("1999-06-15")
    def test_a_tab_drawn_during_a_save_shows_the_record(self):
        counter = CountTypeFactory(title="-XXX-")
        self.open(counter_url("counts:index", counter))
        form = counter_url("counts:new", counter)
        self.page.locator(f'.quick-add__bar button[hx-get="{form}"]').click()
        self.page.locator("#id_quantity").fill("7")
        route = self.hold_request(form, self.page.locator("#_close").click)

        # by script: the open dialog takes a real click
        self.page.locator("#tab-data").evaluate("tab => tab.click()")
        data = counter_url("counts:tab_data", counter)
        self.page.locator(f'#tab-reload[hx-get="{data}"]').wait_for(state="attached")
        route.continue_()
        self.page.locator("#mainModalContainer").wait_for(state="hidden")
        self.wait_until_idle()

        assert (
            self.page.locator("#tab_content td.main__figure").all_text_contents(),
            urlparse(self.page.url).path,
        ) == (["7,0"], data)


# each category a chart draws and the figure shown over it; a chart its script never
# drew reads None, so the page's error is the one shown
FIGURES = """return c && c.series[0].points.map(p => {
    const label = p.dataLabel?.element;
    const shown = label && getComputedStyle(label).visibility !== 'hidden';
    return [p.category, shown ? label.textContent : ''];
});"""
# 1 and 8 January 1999 are Fridays, 1 February a Monday
TWO_FRIDAYS_AND_A_MONDAY = (date(1999, 1, 1), date(1999, 1, 8), date(1999, 2, 1))


@pytest.mark.webtest
class CountsPeriodicityCharts(Browser):
    @parameterized.expand(
        [
            ("no_gaps", (), "histogram", [["0", ""]]),
            (
                "weekdays",
                TWO_FRIDAYS_AND_A_MONDAY,
                "weekdays",
                [
                    ["Pr", "1"],
                    ["A", ""],
                    ["Tr", ""],
                    ["K", ""],
                    ["Pn", "2"],
                    ["Š", ""],
                    ["Sk", ""],
                ],
            ),
            (
                "months",
                TWO_FRIDAYS_AND_A_MONDAY,
                "months",
                [
                    ["Saus.", "2"],
                    ["Vas.", "1"],
                    ["Kov.", ""],
                    ["Bal.", ""],
                    ["Geg.", ""],
                    ["Birž.", ""],
                    ["Liep.", ""],
                    ["Rugp.", ""],
                    ["Rugs.", ""],
                    ["Spal.", ""],
                    ["Lapkr.", ""],
                    ["Gruod.", ""],
                ],
            ),
        ]
    )
    def test_an_empty_category_draws_no_figure(self, _, dates, chart, expected):
        counter = CountTypeFactory()
        for day in dates:
            CountFactory(count_type=counter, date=day, quantity=1)
        errors = self.watch_page_errors()
        self.open(counter_url("counts:index", counter))
        self.click_tab("periodicity")

        figures = self.read_chart(f"chart-{chart}-container", FIGURES)

        assert (errors, figures) == ([], expected)


# the figure over each bar and its hover text, a bar of 0 left out
LABEL_AND_HOVER = """return c.series[0].points.filter(p => p.y).map(p => {
    c.tooltip.refresh(p);
    return [p.dataLabel.element.textContent, c.tooltip.label.text.element.textContent];
});"""
# in floats January 1999 sums to 0.44999999999999996 and 1997, the last Record first,
# to 0.9999999999999999; 1996's figure is what 330 Records of 500.1 sum to
FRACTIONS_AND_WHOLES = (
    (date(1999, 1, 1), 0.1),
    (date(1999, 1, 8), 0.35),
    (date(1994, 3, 1), 1200.5),
    (date(1998, 2, 2), 4.75),
    (date(1997, 4, 3), 0.1),
    (date(1997, 4, 10), 0.2),
    (date(1997, 4, 17), 0.7),
    (date(1996, 5, 1), 165033.00000000102),
    (date(1995, 6, 3), 1.000001),
)


@pytest.mark.webtest
class CountsChartFigures(Browser):
    @parameterized.expand(
        [
            (
                "lt",
                "years",
                "history",
                {
                    "1994": "1200,5",
                    "1995": "1,0",
                    "1996": "165033",
                    "1997": "1",
                    "1998": "4,8",
                    "1999": "0,5",
                },
            ),
            (
                "lt",
                "weekdays",
                "periodicity",
                {
                    "Pr": "4,8",
                    "A": "1200,5",
                    "Tr": "165033",
                    "K": "1",
                    "Pn": "0,5",
                    "Š": "1,0",
                },
            ),
            (
                "lt",
                "months",
                "periodicity",
                {
                    "Saus.": "0,5",
                    "Vas.": "4,8",
                    "Kov.": "1200,5",
                    "Bal.": "1",
                    "Geg.": "165033",
                    "Birž.": "1,0",
                },
            ),
            (
                "en",
                "weekdays",
                "periodicity",
                {
                    "Mon": "4.8",
                    "Tue": "1200.5",
                    "Wed": "165033",
                    "Thu": "1",
                    "Fri": "0.5",
                    "Sat": "1.0",
                },
            ),
        ]
    )
    def test_a_bar_reads_one_decimal_only_for_a_fraction(
        self, lang, chart, tab, figures
    ):
        counter = CountTypeFactory()
        for day, quantity in FRACTIONS_AND_WHOLES:
            CountFactory(count_type=counter, date=day, quantity=quantity)
        # after the factories, which write the journal's language
        Journal.objects.update(lang=lang)
        self.open(counter_url("counts:index", counter))
        self.click_tab(tab)

        assert self.read_chart(f"chart-{chart}-container", LABEL_AND_HOVER) == [
            [figure, f"{category}: {figure}"] for category, figure in figures.items()
        ]


# the charts Highcharts holds, those on the page, and the hover boxes: each box is put
# on `body`, outside the tab a swap takes away
HELD_DRAWN_AND_BOXES = """() => [
    Highcharts.charts.filter(c => c).length,
    document.querySelectorAll("#tab_content .highcharts-root").length,
    document.querySelectorAll("body > .highcharts-tooltip-container").length,
];"""


@pytest.mark.webtest
class CountsChartsLeftBySwaps(Browser):
    def test_a_swap_keeps_no_chart_or_hover_box_it_took_out(self):
        counter = CountTypeFactory()
        for day in TWO_FRIDAYS_AND_A_MONDAY:
            CountFactory(count_type=counter, date=day, quantity=1)
        errors = self.watch_page_errors()
        self.open(counter_url("counts:index", counter))

        left, boxes = {}, []
        for step, swap in (
            ("history", lambda: self.click_tab("history")),
            ("a save's reload", self.reload_the_tab),
            ("periodicity", lambda: self.click_tab("periodicity")),
            ("data", lambda: self.click_tab("data")),
        ):
            swap()
            left[step] = self.page.evaluate(HELD_DRAWN_AND_BOXES)
            # a hover box open on the last chart drawn as the next swap comes
            self.page.evaluate(
                "() => Highcharts.charts.filter(c => c).slice(-1)"
                ".forEach(c => c.tooltip.refresh(c.series[0].points[0]))"
            )
            boxes.append(self.page.evaluate(HELD_DRAWN_AND_BOXES)[2])

        assert (errors, boxes, left) == (
            [],
            [1, 1, 1, 0],
            {
                "history": [1, 1, 0],
                "a save's reload": [1, 1, 0],
                "periodicity": [3, 3, 0],
                "data": [0, 0, 0],
            },
        )
