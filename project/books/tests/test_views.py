import json
import re
from datetime import date

import pytest
from django.urls import reverse

from ...core.tests.utils import (
    PAPER_PARTS,
    at_least,
    count_queries,
    element,
    field_errors,
    field_value,
    hook,
    hooks_of,
    nav_tabs,
    paper_page_parts,
    parts_in_order,
    quick_add_pills,
    row_forms,
    select_year,
    split_class,
    stat_card_edit_urls,
    stat_cards,
    view_for,
)
from .. import models, views
from ..forms import BookTargetForm
from .factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


def test_a_plain_visit_returns_the_whole_paper_page(client_logged):
    content = client_logged.get(reverse("books:tab_index")).content.decode("utf-8")

    assert {
        **paper_page_parts(content),
        "legacy bundle": bool(re.search(r"<link[^>]*css/main\.min\.css", content)),
        "skin": bool(re.search(rf"<div {hook('paper-skin')}", content)),
    } == {**dict.fromkeys(PAPER_PARTS, True), "legacy bundle": False, "skin": True}


@pytest.mark.parametrize(
    ("url_name", "kwargs", "reloaded_kwargs"),
    [
        ("books:tab_index", {}, {}),
        ("books:tab_data", {"scope": "all"}, {"scope": "all"}),
        ("books:tab_data", {"scope": "bogus"}, {"scope": "year"}),
    ],
    ids=["index", "data_all", "data_junk_reloads_the_year"],
)
def test_only_the_open_tab_reloads_on_a_saved_book_or_goal(
    client_logged, url_name, kwargs, reloaded_kwargs
):
    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, headers={"HX-Request": "true"}).content.decode(
        "utf-8"
    )

    reload_url = reverse(url_name, kwargs=reloaded_kwargs)
    listener = (
        f'<div hx-get="{reload_url}" hx-target="#tab_content" '
        'hx-trigger="reload from:body"></div>'
    )
    assert re.findall(r"<[^>]*reload from:body[^>]*>(?:</div>)?", content) == [listener]


def test_nav_offers_every_tab(client_logged):
    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    assert nav_tabs(content) == [
        ("index", reverse("books:tab_index"), "Apžvalga"),
        ("data", reverse("books:tab_data", kwargs={"scope": "year"}), "Knygų sąrašas"),
    ]


def test_nav_selects_the_open_tab(client_logged):
    url = reverse("books:tab_data", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.findall(r'id="tab-(\w+)"[^>]*aria-selected="true"', content) == ["data"]


def test_browser_title_names_the_open_tab(client_logged):
    url = reverse("books:tab_data", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    assert "<title>Knygos | Knygų sąrašas</title>" in content


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        pytest.param(
            rf"<h1 {hook('visually-hidden')}>([^<]*)</h1>", ["Knygos"], id="heading"
        ),
        pytest.param(
            r'<script[^>]*src="([^"]*js/chart_paper\.js)"',
            ["/static/js/chart_paper.js"],
            id="chart_theme",
        ),
        pytest.param(
            rf"<h2 {hook('panel__title')}>([^<]*)</h2>",
            ["Perskaitytos knygos"],
            id="finished_panel",
        ),
    ],
)
def test_books_index_shows_its_heading_chart_theme_and_finished_panel(
    client_logged, pattern, expected
):
    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    assert re.findall(pattern, content) == expected


def test_books_adds_a_book_from_the_foot_of_the_page(client_logged):
    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    # one quick-add, its other attributes none
    assert (
        [
            attrs.strip()
            for attrs in re.findall(rf"<div {hook('quick-add')}([^>]*)>", content)
        ],
        quick_add_pills(content),
    ) == (
        [""],
        [("button", "", f'hx-get="{reverse("books:new")}"', "Pridėti knygą")],
    )


# the Index chart counts every year's finished books; the lists show 1999's alone
@pytest.mark.parametrize(
    ("url_name", "kwargs", "other_years"),
    [
        ("books:tab_index", {}, (1997, 1998)),
        ("books:tab_data", {"scope": "year"}, ()),
        ("books:list", {"scope": "year"}, ()),
    ],
    ids=["index", "data", "list"],
)
def test_page_query_count_does_not_grow_with_the_books(
    client_logged, url_name, kwargs, other_years
):
    url = reverse(url_name, kwargs=kwargs)
    BookFactory()
    BookFactory(ended=date(1999, 2, 1))
    two = count_queries(lambda: client_logged.get(url))

    BookFactory.create_batch(2)
    BookFactory.create_batch(2, ended=date(1999, 3, 1))
    for year in other_years:
        BookFactory(started=date(year, 1, 1), ended=date(year, 2, 1))
    six = count_queries(lambda: client_logged.get(url))

    assert six == two


# a Book table row's author, title, remark, started and ended cells
ROW = re.compile(
    r"<td\b[^>]*>([^<]*)</td>\s*"
    r"<td\b[^>]*>„([^<]*)”</td>\s*"
    r"<td\b[^>]*>([^<]*)</td>\s*"
    rf"<td {hook('main__date')}>([^<]*)</td>\s*"
    rf"<td {hook('main__date')}>([^<]*)</td>"
)
# an Open book's passed-in names, and the row it draws (a page's rows alike)
PAGED = {"author": "Ona", "title": "Pasaka", "remark": "Pastaba", "ended": None}
PAGED_ROW = ("Ona", "Pasaka", "Pastaba", "1999-01-01", "skaitoma")
THIS_YEAR = ("Ona", "This Year", "Pastaba", "1999-01-01", "skaitoma")
OLD_BOOK = ("Jonas", "Old Book", "Senoji", "1974-01-01", "1974-01-31")
# an Open book's marks, none of which its row may carry: the old one and the cell's
ROW_MARKS = ("currently-reading-book", "open-book")
# a Book table row's started cell, then its end cell's classes and text
END_CELL = re.compile(
    rf"<td {hook('main__date')}>[^<]*</td>\s*<td class=\"([^\"]*)\">([^<]*)</td>"
)
# the Reading shelf's title and count; each spine's update url, title, author and start
SHELF_TITLE = re.compile(
    rf"<h2 {hook('panel__title')}>\s*Skaitomos\s*"
    rf"<span {hook('panel__aside')}>([^<]*)</span>"
)
SHELF_SPINE = re.compile(
    element("button", "reading-shelf__spine")
    + r'(?=[^>]*\btype="button")(?=[^>]*\bhx-target="#mainModal")'
    + r'[^>]*\bhx-get="([^"]*)"[^>]*>\s*'
    rf"<span {hook('reading-shelf__book')}>„([^<]*)”</span>\s*"
    rf"<span {hook('reading-shelf__author')}>([^<]*)</span>\s*"
    rf"<span {hook('reading-shelf__since')}>nuo\s*"
    rf"<span {hook('reading-shelf__date')}>([^<]*)</span>"
)
# each part of a Books page, by what marks it
PAGE_PARTS = {
    "cards": element("div", "stat-cards"),
    "shelf": element("section", "reading-shelf"),
    "chart": 'id="chart-finished-container"',
    "search": r'<form\s[^>]*\bid="search-form"',
    "search input": r'<input type="search" name="search"\s+id="id_search"',
    "table": 'id="data"',
}


def test_overview_draws_its_cards_then_its_chart_alone(client_logged):
    BookFactory()

    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    assert parts_in_order(content, PAGE_PARTS) == ["cards", "chart"]


def test_overview_carries_the_chart_data(client_logged):
    BookFactory(ended=date(1999, 1, 1))
    BookTargetFactory(year=1999, quantity=5)

    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    carried = re.search(
        r'<script id="chart-finished-data" type="application/json">(.*?)</script>',
        content,
    )
    assert json.loads(carried[1]) == {
        "categories": [1999],
        "data": [{"y": 1, "target": 5}],
        "targets": [5],
        "text": {"finished": "Perskaitytos", "goal": "Tikslas"},
    }


NO_FINISHED = ("Perskaitytos", "&mdash;", "Įrašų nėra")
NO_OPEN = ("Skaitomos", "&mdash;", "Įrašų nėra")
EMPTY_CARDS = [NO_FINISHED, NO_OPEN, ("Tikslas", "&mdash;", "Neįvestas tikslas")]


# each row's books as (started, ended), and the years of its goals
@pytest.mark.parametrize(
    ("books", "goals", "expected"),
    [
        (
            [
                (date(1999, 1, 1), None),
                (date(1998, 1, 1), None),
                (date(1999, 1, 1), date(1999, 2, 1)),
            ],
            [1999],
            [("Perskaitytos", "1", ""), ("Skaitomos", "2", ""), ("Tikslas", "5", "")],
        ),
        ([], [], EMPTY_CARDS),
        (
            [(date(1999, 1, 1), date(1999, 2, 1))],
            [1999],
            [("Perskaitytos", "1", ""), NO_OPEN, ("Tikslas", "5", "")],
        ),
        (
            [(date(1999, 1, 1), None)],
            [1999],
            [NO_FINISHED, ("Skaitomos", "1", ""), ("Tikslas", "5", "")],
        ),
        (
            [(date(2000, 1, 1), None), (date(1998, 1, 1), date(1998, 2, 1))],
            [1998],
            EMPTY_CARDS,
        ),
    ],
    ids=[
        "cards",
        "cards_no_data",
        "none_open",
        "none_finished",
        "other_years_count_nowhere",
    ],
)
def test_overview_cards(client_logged, books, goals, expected):
    for started, ended in books:
        BookFactory(started=started, ended=ended)
    for year in goals:
        BookTargetFactory(year=year, quantity=5)

    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    assert stat_cards(content) == expected


def _new_goal_url():
    return reverse("books:target_new")


def _update_goal_url():
    target = BookTargetFactory(year=1999, quantity=12)
    return reverse("books:target_update", kwargs={"pk": target.pk})


GOAL_URL = pytest.mark.parametrize(
    "make_url", [_new_goal_url, _update_goal_url], ids=["new", "update"]
)


@GOAL_URL
def test_overview_goal_pencil_opens_the_goal_form(client_logged, make_url):
    link = make_url()

    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    assert stat_card_edit_urls(content) == [link]


# the shelf is the tab's alone: a listing swaps #data under it
@pytest.mark.parametrize(
    ("url_name", "ended", "parts", "end_cell"),
    [
        (
            "books:tab_data",
            date(1999, 1, 31),
            ["search", "search input", "table"],
            "1999-01-31",
        ),
        (
            "books:tab_data",
            None,
            ["shelf", "search", "search input", "table"],
            "skaitoma",
        ),
        ("books:list", None, [], "skaitoma"),
    ],
    ids=["no_open_book_no_shelf", "shelf_above_the_search", "listing_draws_no_shelf"],
)
def test_the_shelf_stands_above_the_search_on_the_tab_alone(
    client_logged, url_name, ended, parts, end_cell
):
    BookFactory(started=date(1999, 1, 1), **(PAGED | {"ended": ended}))

    url = reverse(url_name, kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    assert (parts_in_order(content, PAGE_PARTS), ROW.findall(content)) == (
        parts,
        [("Ona", "Pasaka", "Pastaba", "1999-01-01", end_cell)],
    )


# All records widens the table, not the shelf
@pytest.mark.parametrize("scope", ["year", "all"], ids=["year", "all_records"])
def test_the_reading_shelf_holds_the_open_books_of_the_reading_year(
    client_logged, second_user, scope
):
    older = BookFactory(
        started=date(1998, 3, 14), author="Tolstojus", title="Karas ir taika"
    )
    newer = BookFactory(
        started=date(1999, 11, 2), author="Le Guin", title="Žemjūrės burtininkas"
    )
    BookFactory(started=date(1999, 1, 5), ended=date(1999, 2, 1), title="Finished")
    BookFactory(started=date(2000, 1, 1), title="Next Year")
    BookFactory(user=second_user, title="Theirs")

    url = reverse("books:tab_data", kwargs={"scope": scope})
    content = client_logged.get(url).content.decode("utf-8")

    assert (SHELF_TITLE.findall(content), SHELF_SPINE.findall(content)) == (
        ["2"],
        [
            (
                f"/books/update/{newer.pk}/",
                "Žemjūrės burtininkas",
                "Le Guin",
                "1999-11-02",
            ),
            (f"/books/update/{older.pk}/", "Karas ir taika", "Tolstojus", "1998-03-14"),
        ],
    )


def test_navbar_all_records_opens_the_data_tab_on_every_year(client_logged):
    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    url = reverse("books:tab_data", kwargs={"scope": "all"})
    assert f'<a href="{url}">Visi įrašai</a>' in content


@pytest.mark.parametrize(
    "url",
    ["/books/data/", "/books/lists/", "/books/lists/year/"],
    ids=["bare_data", "bare_lists", "lists_with_scope"],
)
def test_the_old_spellings_are_gone(client_logged, url):
    response = client_logged.get(url, {"scope": "all"})

    assert response.status_code == 404


# a page's links to the next: the page's number, then the arrow
NEXT_LINKS = [("", "2"), ("Kitas puslapis", "")]
LIST_ALL = ("books:list", {"scope": "all"})
SEARCH = ("books:search", {})
SEARCHED = "search=Pasaka%20%26%20Ona"


def _link_row(url_name, kwargs, params, link, query="page=2", links=NEXT_LINKS):
    return (url_name, kwargs, params, link, query, links)


@pytest.mark.parametrize(
    ("url_name", "kwargs", "params", "link", "query", "links"),
    [
        _link_row(*LIST_ALL, {}, LIST_ALL),
        _link_row(
            "books:list", {"scope": "bogus"}, {}, ("books:list", {"scope": "year"})
        ),
        _link_row("books:tab_data", {"scope": "all"}, {}, LIST_ALL),
        _link_row(*SEARCH, {"search": "Pasaka & Ona"}, SEARCH, f"page=2&{SEARCHED}"),
        _link_row(
            *SEARCH,
            {"search": "Pasaka & Ona", "page": 2},
            SEARCH,
            f"page=1&{SEARCHED}",
            [("Ankstesnis puslapis", ""), ("", "1")],
        ),
    ],
    ids=[
        "all_records",
        "list_junk",
        "data_all_records",
        "search_encoded",
        "search_encoded_back",
    ],
)
def test_page_links_keep_their_query(
    client_logged, main_user, url_name, kwargs, params, link, query, links
):
    models.Book.objects.bulk_create(
        BookFactory.build_batch(51, user=main_user, started=date(1999, 1, 1), **PAGED)
    )

    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, params).content.decode("utf-8")

    link_url = reverse(link[0], kwargs=link[1])
    # the other page's number and the next or previous arrow, as (title, label)
    page_link = (
        r'<a role="button"(?=(?:[^>]* title="([^"]*)")?)'
        rf'[^>]* hx-get="{re.escape(f"{link_url}?{query}")}" hx-target="#data"'
        r"[^>]*>([^<]*)<"
    )
    assert re.findall(page_link, content) == links


def test_the_list_heads_its_text_columns_left(client_logged):
    BookFactory()

    url = reverse("books:list", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    headers = re.findall(r'<th class="([^"]*)">([^<]*)</th>', content)
    left = [label for classes, label in headers if "text-left" in classes.split()]
    assert left == ["Nr.", "Autorius", "Pavadinimas", "Pastaba"]


# a row's names read left, as their headers do: the skin's cells read right
def test_a_book_row_reads_its_names_left(client_logged):
    BookFactory()

    url = reverse("books:list", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    cells = re.findall(r'<td class="([^"]*)">', content)
    assert [hooks_of(classes, "text-left") for classes in cells] == [
        ("text-left",),
        ("text-left",),
        ("text-left",),
        ("text-left",),
        (),
        (),
        (),
        (),
    ]


NOTHING_FOUND = rf"<div {hook('alert')}>\s*Nieko nerasta\s*</div>"


@pytest.mark.parametrize(
    ("url_name", "kwargs", "params", "rows", "notices"),
    [
        ("books:list", {"scope": "year"}, {}, [THIS_YEAR], 0),
        ("books:list", {"scope": "all"}, {}, [THIS_YEAR, OLD_BOOK], 0),
        ("books:list", {"scope": "bogus"}, {}, [THIS_YEAR], 0),
        ("books:search", {}, {"search": "Old Book"}, [OLD_BOOK], 0),
        ("books:search", {}, {"search": "1999 year"}, [THIS_YEAR], 0),
        ("books:search", {}, {"search": "xxx"}, [], 1),
    ],
    ids=["list", "list_all", "list_junk", "search", "search_year", "search_none"],
)
def test_a_listing_shows_the_books_of_its_scope(
    client_logged, url_name, kwargs, params, rows, notices
):
    BookFactory(
        started=date(1999, 1, 1), author="Ona", title="This Year", remark="Pastaba"
    )
    BookFactory(
        started=date(1974, 1, 1),
        ended=date(1974, 1, 31),
        author="Jonas",
        title="Old Book",
        remark="Senoji",
    )

    url = reverse(url_name, kwargs=kwargs)
    actual = client_logged.get(url, params).content.decode("utf-8")

    assert (ROW.findall(actual), len(re.findall(NOTHING_FOUND, actual))) == (
        rows,
        notices,
    )


def test_a_book_row_opens_its_own_forms(client_logged):
    book = BookFactory()

    url = reverse("books:list", kwargs={"scope": "year"})
    actual = client_logged.get(url).content.decode("utf-8")

    update = f"/books/update/{book.pk}/"
    assert row_forms(actual) == [
        (update, [("edit-col", update), ("delete-col", f"/books/delete/{book.pk}/")])
    ]


@pytest.mark.parametrize(
    ("ended", "end_cell"),
    [(None, (("open-book",), "skaitoma")), (date(1999, 1, 31), ((), "1999-01-31"))],
    ids=["open_book_is_marked", "finished_book_is_not"],
)
def test_a_book_row_marks_a_book_still_being_read(client_logged, ended, end_cell):
    BookFactory(ended=ended)

    url = reverse("books:list", kwargs={"scope": "year"})
    actual = client_logged.get(url).content.decode("utf-8")

    # the mark moved from the row (its old `currently-reading-book`) to its end cell
    rows = re.findall(r'<tr hx-get="[^"]*"([^>]*)>', actual)
    assert (
        [
            (hooks_of(classes, "open-book"), text)
            for classes, text in END_CELL.findall(actual)
        ],
        [split_class(attrs, *ROW_MARKS)[0] for attrs in rows],
    ) == ([end_cell], [()])


@pytest.mark.parametrize(
    ("scope", "notice"),
    [
        ("year", "2001 metais įrašų nėra."),
        ("all", "Įrašų nėra"),
    ],
    ids=["this_year_names_the_year", "all_books_names_no_year"],
)
def test_list_empty_state(client_logged, main_user, scope, notice):
    select_year(main_user, 2001)

    url = reverse("books:list", kwargs={"scope": scope})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.fullmatch(
        rf"\s*<div {hook('alert')}>\s*{re.escape(notice)}\s*</div>\s*",
        actual,
    )


def _new_book_url():
    return reverse("books:new")


def _update_book_url():
    book = BookFactory(
        started=date(1999, 2, 3), author="Ona", title="Pasaka", remark="Pastaba"
    )
    return reverse("books:update", kwargs={"pk": book.pk})


def _delete_book_url():
    return reverse("books:delete", kwargs={"pk": BookFactory(title="Pasaka").pk})


@pytest.mark.parametrize(
    "make_url, form_id, expected",
    [
        (_new_book_url, "generic-form", []),
        (
            _update_book_url,
            "generic-form",
            [
                '<input type="text" name="started" value="1999-02-03"',
                '<input type="text" name="author" value="Ona"',
                '<input type="text" name="title" value="Pasaka"',
                r'<textarea name="remark"[^>]*>\s*Pastaba</textarea>',
            ],
        ),
        (
            _delete_book_url,
            "delete-form",
            [r"Ar tikrai norite ištrinti: <strong>Pasaka</strong>\?"],
        ),
        (
            _new_goal_url,
            "generic-form",
            ['<input type="text" name="year" value="2001"'],
        ),
        (
            _update_goal_url,
            "generic-form",
            [
                '<input type="text" name="year" value="1999"',
                '<input type="number" name="quantity" value="12"',
            ],
        ),
    ],
    ids=["new", "update", "delete", "goal_new", "goal_update"],
)
def test_books_load_form(client_logged, main_user, make_url, form_id, expected):
    select_year(main_user, 2001)
    url = make_url()

    actual = client_logged.get(url).content.decode("utf-8")

    posts_to = rf'<form method="POST" id="{form_id}"[^>]* hx-post="([^"]*)"'
    assert (
        re.findall(posts_to, actual),
        [pattern for pattern in expected if not re.search(pattern, actual)],
    ) == ([url], [])


def _saved_goal_url():
    pk = models.BookTarget.objects.get().pk
    return reverse("books:target_update", kwargs={"pk": pk})


@pytest.mark.parametrize(
    ("make_url", "data", "model", "fields", "saved", "lands"),
    [
        (
            _new_book_url,
            {"started": "1999-01-01", "author": "AAA", "title": "TTT"},
            models.Book,
            ("started", "author", "title"),
            (date(1999, 1, 1), "AAA", "TTT"),
            lambda: reverse("books:list", kwargs={"scope": "year"}),
        ),
        (
            _new_goal_url,
            {"year": 1999, "quantity": 66},
            models.BookTarget,
            ("year", "quantity"),
            (1999, 66),
            _saved_goal_url,
        ),
        (
            _update_goal_url,
            {"year": 1999, "quantity": 66},
            models.BookTarget,
            ("year", "quantity"),
            (1999, 66),
            _saved_goal_url,
        ),
    ],
    ids=["book", "goal_new", "goal_update"],
)
def test_a_saved_form_lands_its_row(
    client_logged, main_user, make_url, data, model, fields, saved, lands
):
    response = client_logged.post(make_url(), data, follow=True)

    assert (
        response.redirect_chain,
        list(model.objects.values_list("user", *fields)),
    ) == ([(lands(), 302)], [(main_user.pk, *saved)])


@pytest.mark.parametrize(
    ("make_url", "data", "field", "message"),
    [
        (
            _new_book_url,
            {"started": "", "author": "AAA", "title": "TT"},
            "started",
            "Šis laukas yra privalomas.",
        ),
        (
            _update_book_url,
            {
                "started": "",
                "ended": "2010-12-31",
                "author": "Author",
                "title": "Book Title",
                "remark": "Pastaba",
            },
            "started",
            "Šis laukas yra privalomas.",
        ),
        (
            _new_goal_url,
            {"year": -2, "quantity": 5},
            "year",
            at_least(0),
        ),
    ],
    ids=["book", "book_update", "goal"],
)
def test_an_invalid_post_returns_the_form_with_its_error(
    client_logged, make_url, data, field, message
):
    response = client_logged.post(make_url(), data)

    actual = response.content.decode("utf-8")
    marked = [
        re.search(r'\sname="([\w-]+)"', tag)[1]
        for tag in re.findall(r"<input\b[^>]*>", actual)
        if re.search(hook("is-invalid"), tag)
    ]
    assert (field_errors(actual), field_value(actual, field), marked) == (
        [(field, message)],
        str(data[field]),
        [field],
    )


@pytest.mark.parametrize(
    ("started", "data", "rows", "saved"),
    [
        (
            date(1999, 1, 1),
            {
                "started": "1999-01-01",
                "ended": "1999-01-31",
                "author": "AAA",
                "title": "TTT",
            },
            [("AAA", "TTT", "", "1999-01-01", "1999-01-31")],
            (date(1999, 1, 1), date(1999, 1, 31), "AAA", "TTT", ""),
        ),
        (
            date(1999, 1, 1),
            {
                "started": "1999-12-31",
                "ended": "2010-12-31",
                "author": "BBB",
                "title": "UUU",
                "remark": "Pastaba",
            },
            [],
            (date(1999, 12, 31), date(2010, 12, 31), "BBB", "UUU", "Pastaba"),
        ),
        (
            date(1974, 12, 12),
            {
                "started": "1999-03-03",
                "author": "XXX",
                "title": "YYY",
                "remark": "ZZZ",
            },
            [("XXX", "YYY", "ZZZ", "1999-03-03", "skaitoma")],
            (date(1999, 3, 3), None, "XXX", "YYY", "ZZZ"),
        ),
    ],
    ids=["same_year", "another_year", "past_record"],
)
def test_books_update(client_logged, started, data, rows, saved):
    book = BookFactory(started=started)
    url = reverse("books:update", kwargs={"pk": book.pk})

    response = client_logged.post(url, data, follow=True)

    assert ROW.findall(response.content.decode("utf-8")) == rows
    assert (
        models.Book.objects.filter(pk=book.pk)
        .values_list("started", "ended", "author", "title", "remark")
        .get()
    ) == saved


@pytest.mark.parametrize(
    "url_name", ["books:update", "books:delete"], ids=["update", "delete"]
)
def test_books_form_of_another_users_book_is_not_found(
    client_logged, second_user, url_name
):
    obj = BookFactory(author="xxx", title="yyy", user=second_user)

    response = client_logged.get(reverse(url_name, kwargs={"pk": obj.pk}))

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("deleted", "remaining"),
    [("Mine", ["Kept", "Theirs"]), ("Theirs", ["Kept", "Mine", "Theirs"])],
    ids=["own_book", "other_user"],
)
def test_books_delete(client_logged, second_user, deleted, remaining):
    books = {
        "Mine": BookFactory(title="Mine"),
        "Kept": BookFactory(title="Kept"),
        "Theirs": BookFactory(title="Theirs", user=second_user),
    }
    url = reverse("books:delete", kwargs={"pk": books[deleted].pk})

    client_logged.post(url, {}, follow=True)

    titles = models.Book.objects.order_by("title").values_list("title", flat=True)
    assert list(titles) == remaining


@pytest.mark.parametrize(
    ("scope", "reset"),
    [("year", "year"), ("all", "all"), ("bogus", "year")],
    ids=["year", "all_records", "junk_resets_to_the_year"],
)
def test_search_reset_returns_to_the_open_scope(client_logged, scope, reset):
    url = reverse("books:tab_data", kwargs={"scope": scope})
    data = client_logged.get(url).content.decode("utf-8")

    reset_url = reverse("books:list", kwargs={"scope": reset})
    reset_button = element("button", "button-secondary") + r'[^>]*hx-get="([^"]*)"'
    assert re.findall(reset_button, data) == [reset_url]


@pytest.mark.parametrize(
    ("name", "kwargs", "params", "rows", "numbers"),
    [
        (
            "books:search",
            {},
            {"search": "Pasaka"},
            50,
            [str(n) for n in range(1, 51)],
        ),
        ("books:search", {}, {"page": 2, "search": "Ona"}, 1, ["51"]),
        (
            "books:list",
            {"scope": "all"},
            {},
            50,
            [str(n) for n in range(51, 1, -1)],
        ),
        ("books:list", {"scope": "all"}, {"page": 2}, 1, ["1"]),
        ("books:list", {"scope": "all"}, {"page": 10**30}, 0, []),
    ],
    ids=[
        "search_first_page",
        "search_second_page",
        "list_first_page",
        "list_second_page",
        "list_page_past_any_offset",
    ],
)
def test_pagination(client_logged, main_user, name, kwargs, params, rows, numbers):
    models.Book.objects.bulk_create(
        BookFactory.build_batch(51, user=main_user, started=date(1999, 1, 1), **PAGED)
    )

    response = client_logged.get(reverse(name, kwargs=kwargs), params)
    actual = response.content.decode("utf-8")

    assert (
        ROW.findall(actual),
        re.findall(rf"<td {hook('main__figure')}>(\d+)</td>", actual),
    ) == ([PAGED_ROW] * rows, numbers)


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, views.TabIndex).get_context_data(), id="index"
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, views.Lists, scope="year").get_queryset(),
            id="list",
        ),
        pytest.param(
            lambda rf, u: BookTargetForm(user=u, today=date(2000, 2, 2)),
            id="goal_form",
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)


@GOAL_URL
def test_a_saved_goal_triggers_reload(client_logged, make_url):
    response = client_logged.post(
        make_url(), {"year": 1999, "quantity": 66}, headers={"HX-Request": "true"}
    )

    assert response.headers["HX-Trigger"] == '{"reload": {}}'


def test_list_draws_its_table_shell(client_logged):
    BookFactory()
    url = reverse("books:list", kwargs={"scope": "year"})

    actual = client_logged.get(url).content.decode("utf-8")

    hooks = ("book-table", "hover", "main", "sticky-table", "striped")
    tables = re.findall(r"<table\b([^>]*)>", actual)
    assert [split_class(attrs, *hooks) for attrs in tables] == [(hooks, "")]
