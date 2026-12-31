from datetime import date
from urllib.parse import urlsplit

import pytest
import time_machine
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.browser import CHART_ARRIVALS, TOOLTIP_SPAN, Browser
from .factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


# book_list.html's cells, the No. its Lead cell
COLUMNS = ("nr", "author", "title", "remark", "started", "ended")
# the Goal's figure, a series of its own, and its rule, the bullet's target
GOAL_FIGURE = "return c.series[1].visible;"
GOAL_RULE = "return !!c.series[0].points[0].targetGraphic;"


@pytest.mark.webtest
class Books(Browser):
    # only #data swaps, so the form stands and the example's click closes the card
    @parameterized.expand(
        [
            ("box", "-r dovana"),
            ("rows", ["dovana"]),
            ("card", False),
            ("focus", True),
        ]
    )
    @time_machine.travel("1999-1-1")
    def test_a_search_example_clicked_shows_its_search_under_a_closed_help(
        self, part, expected
    ):
        BookFactory(remark="dovana")
        BookFactory(remark="kita")
        path = reverse("books:tab_data", kwargs={"scope": "year"})

        box, card, focus = self.click_a_search_example(path, "-r dovana")
        rows = [book["remark"] for book in self.listed_rows(COLUMNS)]

        assert {"box": box, "rows": rows, "card": card, "focus": focus}[
            part
        ] == expected

    @parameterized.expand(CHART_ARRIVALS)
    def test_the_overview_chart_draws(self, _, tabs):
        assert (
            self.overview_charts_drawn(
                reverse("books:index"), "chart-finished-container", tabs
            )
            == 1
        )

    # the Goal's figure printed only on a wide chart, its rule, the bullet's own, at
    # every width
    @parameterized.expand(
        [
            ("figure_wide", 1280, GOAL_FIGURE, True),
            ("figure_phone", 360, GOAL_FIGURE, False),
            ("rule_wide", 1280, GOAL_RULE, True),
            ("rule_phone", 360, GOAL_RULE, True),
        ]
    )
    def test_the_goal_draws_at_each_width(self, _, width, read, expected):
        self._open_a_year_against_its_goal(width)

        assert self.read_chart("chart-finished-container", read) == expected

    def _open_a_year_against_its_goal(self, width):
        BookFactory(ended=date(1999, 1, 31))
        BookTargetFactory(year=1999, quantity=1)
        self.open_at(reverse("books:index"), width)

    # a year with no Goal names none
    @parameterized.expand(
        [
            ("wide", 1280, 1999, ""),
            ("phone_no_goal", 360, 1998, "1998Perskaitytos: 1"),
            ("phone_goal", 360, 1999, "1999Perskaitytos: 1Tikslas: 5"),
        ]
    )
    def test_tooltip_names_the_goal_only_on_a_phone(self, _, width, year, expected):
        BookFactory(ended=date(1998, 1, 31))
        BookFactory(ended=date(1999, 1, 31))
        BookTargetFactory(year=1999, quantity=5)
        self.open_at(reverse("books:index"), width)
        bar = (
            self.page.locator(
                "#chart-finished-container .highcharts-bullet-series .highcharts-point"
            )
            .nth(year - 1998)
            .element_handle()
        )
        tip = self.read_chart(
            "chart-finished-container",
            "const r = args[0].getBoundingClientRect();"
            "const at = {bubbles: true, clientX: r.x + r.width / 2,"
            "  clientY: r.y + r.height / 2};"
            "args[0].dispatchEvent(new MouseEvent('mouseover', at));"
            "args[0].dispatchEvent(new MouseEvent('mousemove', at));"
            "return c.tooltip.isHidden === false"
            f"  ? {TOOLTIP_SPAN}"
            "    .textContent : '';",
            bar,
        )

        assert tip == expected


# the day every Reading shelf test finishes its books on; the user's year is 1999
FINISH_DAY = date(1999, 6, 15)
NOTE = ".reading-shelf__note"
UNDO = f"{NOTE} button"
TAB_DATA = "/books/data/year/"
FAILURE = "Nepavyko išsaugoti. Bandykite dar kartą."
# a request the server never answers well: it answers 500, or the connection drops
FAILED_REQUESTS = [
    ("answered_500", lambda route: route.fulfill(status=500)),
    ("connection_lost", lambda route: route.abort()),
]


# what an undo is read by: the Book's end date and the shelf, or the focus
def the_book_and_shelf(test, book):
    return test._ended(book), test._shelf()


def the_focus(test, book):
    return test._focused()


@pytest.mark.webtest
@time_machine.travel(FINISH_DAY)
class ReadingShelf(Browser):
    # the Book list Tab as a user reaches it, swapped in by the subnav; a reload of
    # the page opens its own url
    def _open_the_shelf(self, *titles, by_url=False):
        books = [BookFactory(title=title) for title in titles]
        # before the page, so its six seconds are the clock's, not the wall's
        self.page.clock.install()
        if by_url:
            self.open(reverse("books:tab_data", kwargs={"scope": "year"}))
        else:
            self.open(reverse("books:index"))
            self.click_tab("data")
        return books

    def _settle(self):
        self.wait_until_idle()
        self.wait_two_frames()

    def _finish(self, title):
        spine = self.page.locator(".reading-shelf__spine", has_text=title)
        spine.get_by_role("button", name="Perskaičiau").click()
        self._settle()

    def _undo(self):
        self.page.locator(UNDO).click()
        self._settle()

    # the first request `act` sends to `url`, unanswered; any later one is let through
    def _hold_the_first(self, url, act):
        route = self.hold_request(url, act)
        self.page.route(f"**{url}", lambda route: route.continue_())
        return route

    # the note's undo out and unanswered while `title` is finished
    def _hold_the_undo_and_finish(self, title):
        route = self._hold_the_first("/undo/", self.page.locator(UNDO).click)
        spine = self.page.locator(".reading-shelf__spine", has_text=title)
        with self.page.expect_response("**/books/finish/*/"):
            spine.get_by_role("button", name="Perskaičiau").click()
        self.page.locator(NOTE, has_text=title).wait_for()
        self.wait_two_frames()
        return route

    def _run_for(self, milliseconds):
        self.page.clock.run_for(milliseconds)
        self._settle()

    def _shelf(self):
        # the shown spines: a finished one stays in the page, hidden, until the reload
        return self.page.locator(".reading-shelf__book").evaluate_all(
            "books => books.filter(b => b.checkVisibility()).map(b => b.innerText)"
        )

    def _note(self):
        note = self.page.locator(NOTE)
        if not note.count() or not note.is_visible():
            return ""
        return note.locator("span").first.inner_text()

    def _ended(self, book):
        book.refresh_from_db()
        return book.ended

    def _focused(self):
        return self.page.evaluate("() => document.activeElement.id")

    @parameterized.expand(
        [
            (
                "takes_its_spine_off_the_shelf",
                lambda t, book: (
                    t._shelf(),
                    t.page.locator(".reading-shelf .panel__aside").inner_text(),
                ),
                (["„Antra”"], "1"),
            ),
            (
                "names_its_book_in_the_note",
                lambda t, book: t._note(),
                "„<b>Pirma</b>” perskaityta.",
            ),
            (
                "hands_focus_to_the_undo",
                lambda t, book: t.page.evaluate(
                    f"() => document.activeElement.matches('{UNDO}')"
                ),
                True,
            ),
            (
                "ends_its_book_that_day",
                lambda t, book: t._ended(book),
                FINISH_DAY,
            ),
        ]
    )
    def test_a_finish(self, _, read, expected):
        # a title is the user's own text: the note shows its markup as text
        first = self._open_the_shelf("<b>Pirma</b>", "Antra")[0]

        self._finish("<b>Pirma</b>")

        assert read(self, first) == expected

    # a second click while the finish is posting is dropped: the count drops by one
    def test_a_double_click_finishes_its_book_once(self):
        self._open_the_shelf("Pirma", "Antra")
        spine = self.page.locator(".reading-shelf__spine", has_text="Pirma")

        spine.get_by_role("button", name="Perskaičiau").dblclick()
        self._settle()

        assert (
            self._shelf(),
            self.page.locator(".reading-shelf .panel__aside").inner_text(),
        ) == (["„Antra”"], "1")

    # the Tab redraws from the database: the finished book's row ends that day, and
    # the shelf is gone when no Open book is left
    @parameterized.expand(
        [
            ("another_open_book", ["Pirma", "Antra"], ["„Antra”"]),
            ("the_last_open_book", ["Pirma"], []),
        ]
    )
    def test_the_tab_reloads_when_the_six_seconds_end(self, _, titles, shelf):
        self._open_the_shelf(*titles)
        self._finish("Pirma")

        self._run_for(6000)

        rows = {row["title"]: row for row in self.listed_rows(COLUMNS)}
        assert (self._shelf(), rows["„Pirma”"]["ended"]) == (
            shelf,
            FINISH_DAY.isoformat(),
        )

    # a focus left on the shelf goes to the search, as the Tab redraws the shelf away;
    # one elsewhere stays
    @parameterized.expand(
        [
            ("on_the_undo", UNDO, "id_search"),
            ("on_the_subnav", "#tab-data", "tab-data"),
        ]
    )
    def test_the_six_seconds_end_moves_only_a_focus_on_the_shelf(
        self, _, focused, expected
    ):
        self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        self.page.locator(focused).focus()

        self._run_for(6000)

        assert self._focused() == expected

    # htmx binds the undo whether the shelf came with the page or with a swap
    @parameterized.expand(
        [
            (
                "reopens_its_book",
                False,
                the_book_and_shelf,
                (None, ["„Antra”", "„Pirma”"]),
            ),
            (
                "reopens_its_book_on_a_page_opened_by_its_url",
                True,
                the_book_and_shelf,
                (None, ["„Antra”", "„Pirma”"]),
            ),
            ("hands_focus_to_the_search", False, the_focus, "id_search"),
        ]
    )
    def test_an_undo(self, _, by_url, read, expected):
        first = self._open_the_shelf("Pirma", "Antra", by_url=by_url)[0]
        self._finish("Pirma")

        self._undo()

        assert read(self, first) == expected

    # a second click while the undo is posting is dropped: one post, one Tab reload
    def test_a_double_click_undoes_its_book_once(self):
        first = self._open_the_shelf("Pirma", "Antra")[0]
        self._finish("Pirma")
        requests = []
        self.page.on(
            "request",
            lambda request: requests.append(
                (request.method, urlsplit(request.url).path)
            ),
        )
        route = self._hold_the_first("/undo/", self.page.locator(UNDO).dblclick)

        route.continue_()
        self._settle()

        assert (requests, self._ended(first)) == (
            [
                ("POST", reverse("books:finish_undo", args=[first.pk])),
                ("GET", TAB_DATA),
            ],
            None,
        )

    # the undo is answered and the Tab not yet drawn: a second click there posts nothing
    def test_a_click_after_an_answered_undo_posts_nothing(self):
        first = self._open_the_shelf("Pirma", "Antra")[0]
        self._finish("Pirma")
        posts = []
        self.page.on(
            "request",
            lambda request: (
                request.method == "POST" and posts.append(urlsplit(request.url).path)
            ),
        )
        box = self.page.locator(UNDO).bounding_box()
        reload = self._hold_the_first(TAB_DATA, self.page.locator(UNDO).click)
        self.wait_two_frames()

        self.page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        reload.continue_()
        self._settle()

        assert posts == [reverse("books:finish_undo", args=[first.pk])]

    # a Book finished while another's undo was out keeps its own once that is answered
    def test_an_answered_undo_leaves_the_undo_of_a_book_finished_since(self):
        books = self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        route = self._hold_the_undo_and_finish("Antra")
        reload = self._hold_the_first(TAB_DATA, route.continue_)
        self.wait_two_frames()

        undo = self.page.locator(UNDO)
        kept = undo.is_visible(), undo.get_attribute("hx-post")
        reload.continue_()
        self._settle()

        assert kept == (True, reverse("books:finish_undo", args=[books[1].pk]))

    # one button undoes every Book: a second Book's undo is not the first's second click
    def test_an_undo_pressed_during_another_books_undo_is_posted(self):
        books = self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        route = self._hold_the_undo_and_finish("Antra")
        held = reverse("books:finish_undo", args=[books[0].pk])

        self.page.locator(UNDO).click()
        # the second's reload takes the button away, and the page reads as idle
        with self.page.expect_response(f"**{held}"):
            route.continue_()
        self._settle()

        assert [self._ended(book) for book in books] == [None, None]

    # the failed undo's Atšaukti tries its own Book again, not the one finished since
    @parameterized.expand(FAILED_REQUESTS)
    def test_an_undo_failing_after_another_finish_is_tried_again(self, _, fail):
        books = self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        route = self._hold_the_undo_and_finish("Antra")
        fail(route)
        self._settle()

        self._undo()

        assert [self._ended(book) for book in books] == [None, FINISH_DAY]

    # the undo's answer comes once the drawn Tab has taken its button off the page
    def test_a_tab_drawn_during_an_undo_shows_the_book_unfinished(self):
        self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        route = self.hold_request("/undo/", self.page.locator(UNDO).click)
        self.page.locator("#tab-data").evaluate("tab => tab.click()")
        self.page.locator(".reading-shelf__spine", has_text="Pirma").wait_for(
            state="detached"
        )

        with self.page.expect_response("**/undo/"):
            route.continue_()
        self._settle()

        assert self._shelf() == ["„Antra”", "„Pirma”"]

    # three seconds in, a second finish takes the note and restarts the six: 8 s after
    # the first, 5 s after the second, its note stands; 1.5 s more and the Tab reloaded
    @parameterized.expand(
        [
            ("inside_the_second_window", 5000, "„Antra” perskaityta."),
            ("past_it", 6500, ""),
        ]
    )
    def test_a_second_finish_restarts_the_six_seconds(self, _, milliseconds, note):
        self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        self._run_for(3000)
        self._finish("Antra")

        self._run_for(milliseconds)

        assert self._note() == note

    # the Tab left inside the window: its reload no longer fires
    def test_a_tab_left_inside_the_window_is_not_reloaded(self):
        self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        self.click_tab("index")
        requests = []
        self.page.on("request", lambda request: requests.append(request.url))

        self._run_for(6000)

        assert requests == []

    # the request never reaches the server, so the spine and the note say it
    @parameterized.expand(FAILED_REQUESTS)
    def test_a_failed_finish_is_said_on_the_shelf(self, _, fail):
        self._open_the_shelf("Pirma")
        self.page.route("**/books/finish/*/", fail)

        self._finish("Pirma")

        assert (self._shelf(), self._note()) == (["„Pirma”"], FAILURE)

    # Q07.4: a finish failing inside an earlier finish's window says only the failure,
    # and the earlier window still ends in the reload, whose table ends the first book
    @parameterized.expand(
        [
            (
                "the_note",
                0,
                lambda t: (t._note(), t.page.locator(UNDO).is_visible()),
                (FAILURE, False),
            ),
            (
                "the_reload",
                6000,
                lambda t: {
                    row["title"]: row["ended"] for row in t.listed_rows(COLUMNS)
                },
                {"„Pirma”": FINISH_DAY.isoformat(), "„Antra”": "skaitoma"},
            ),
        ]
    )
    def test_a_finish_failing_inside_a_window_drops_the_undo_not_the_window(
        self, _, milliseconds, read, expected
    ):
        self._open_the_shelf("Pirma", "Antra")
        self._finish("Pirma")
        self.page.route("**/books/finish/*/", lambda route: route.fulfill(status=500))
        self._finish("Antra")

        self._run_for(milliseconds)

        assert read(self) == expected

    # the note and its Atšaukti stay, so the undo is pressed again
    @parameterized.expand(FAILED_REQUESTS)
    def test_a_failed_undo_can_be_pressed_again(self, _, fail):
        (book,) = self._open_the_shelf("Pirma")
        self._finish("Pirma")
        self.page.route("**/books/finish/*/undo/", fail)
        self._undo()
        self.page.unroute("**/books/finish/*/undo/")

        self._undo()

        book.refresh_from_db()
        assert (book.ended, self._shelf()) == (None, ["„Pirma”"])

    # the note says the undo failed and keeps its Atšaukti; the spine stays off
    @parameterized.expand(FAILED_REQUESTS)
    def test_a_failed_undo_is_said_on_the_shelf(self, _, fail):
        self._open_the_shelf("Pirma")
        self._finish("Pirma")
        self.page.route("**/books/finish/*/undo/", fail)

        self._undo()

        assert (
            self._shelf(),
            self._note(),
            self.page.locator(UNDO).is_visible(),
        ) == ([], FAILURE, True)
