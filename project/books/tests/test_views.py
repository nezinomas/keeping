import json
import re
from datetime import date
from functools import partial

import pytest
from django.urls import reverse, reverse_lazy

from ...core.mixins.kwargs import TodayMixin
from ...core.tests.utils import (
    BIN_HEAD,
    MAIN_NAV,
    NOTHING_FOUND,
    OPEN_TAB,
    PAGE_TITLE,
    PAPER_PARTS,
    PAPER_TABLE_HOOKS,
    REQUIRED,
    SEARCH_FORM,
    acts_both_ways,
    at_least,
    both_ways,
    count_queries,
    element,
    field_errors,
    field_value,
    form_posts_to,
    head_cells,
    hook,
    hooks_of,
    lead_cell_forms,
    lead_text,
    nav_tabs,
    page_links,
    paper_page_parts,
    parts_in_order,
    quick_add_pills,
    select_year,
    split_class,
    stat_card_edit_urls,
    stat_cards,
    table_shells,
    view_for,
)
from .. import models, views
from ..forms import BookTargetForm
from .factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("url_name", "kwargs", "reloaded_kwargs", "tab"),
    [
        ("books:tab_index", {}, {}, "index"),
        ("books:tab_data", {"scope": "all"}, {"scope": "all"}, "data"),
        ("books:tab_data", {"scope": "bogus"}, {"scope": "year"}, "data"),
    ],
    ids=["index", "data_all", "data_junk_reloads_the_year"],
)
def test_only_the_open_tab_reloads_on_a_saved_book_or_goal(
    client_logged, url_name, kwargs, reloaded_kwargs, tab
):
    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, headers={"HX-Request": "true"}).content.decode(
        "utf-8"
    )

    reload_url = reverse(url_name, kwargs=reloaded_kwargs)
    listener = (
        f'<div hx-get="{reload_url}" hx-target="#tab_content" '
        'hx-trigger="reload from:body" hx-sync="#tab_content:replace" '
        f'id="tab-reload" data-tab="{tab}"></div>'
    )
    assert re.findall(r"<[^>]*reload from:body[^>]*>(?:</div>)?", content) == [listener]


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
    r"<td\b[^>]*>([^<]*)</td>\s*" + lead_text("text-left", "„([^<]*)”") + r"\s*"
    r"<td\b[^>]*>([^<]*)</td>\s*"
    rf"<td {hook('main__date')}>([^<]*)</td>\s*"
    rf"<td {hook('main__date')}>([^<]*)</td>"
)
# an Open book's passed-in names, and the row it draws (a page's rows alike)
PAGED = {"author": "Ona", "title": "Pasaka", "remark": "Pastaba", "ended": None}
PAGED_ROW = ("Ona", "Pasaka", "Pastaba", "1999-01-01", "skaitoma")
THIS_YEAR = ("Ona", "This Year", "Pastaba", "1999-01-01", "skaitoma")
OLD_BOOK = ("Jonas", "Old Book", "Senoji", "1974-01-01", "1974-01-31")
# a Book table row's started cell, then its end cell's classes and text
END_CELL = re.compile(
    rf"<td {hook('main__date')}>[^<]*</td>\s*<td class=\"([^\"]*)\">([^<]*)</td>"
)
# the Reading shelf's title and count; each spine's update url, title, author,
# start and finish url (the finish button is named by itself and the title, Q07.11)
SHELF_TITLE = re.compile(
    rf"<h2 {hook('panel__title')}>\s*Skaitomos\s*"
    rf"<span {hook('panel__aside')}[^>]*>([^<]*)</span>"
)
SHELF_SPINE = re.compile(
    element("div", "reading-shelf__spine")
    + r"[^>]*>\s*"
    + element("button", "reading-shelf__edit")
    + r'(?=[^>]*\btype="button")(?=[^>]*\bhx-target="#mainModal")'
    + r'(?=[^>]*\bhx-sync="this:drop")'
    + r'[^>]*\bhx-get="(?P<update>[^"]*)"[^>]*>\s*'
    + element("span", "reading-shelf__book")
    + r'[^>]*\bid="(?P<title_id>[^"]*)"[^>]*>„(?P<title>[^<]*)”</span>\s*'
    + element("span", "reading-shelf__author")
    + r"[^>]*>(?P<author>[^<]*)</span>\s*</button>\s*"
    + element("div", "reading-shelf__foot")
    + r"[^>]*>\s*"
    + rf"<span {hook('reading-shelf__since')}>nuo\s*"
    + rf"<span {hook('reading-shelf__date')}>(?P<started>[^<]*)</span>\s*</span>\s*"
    + element("button", "ink-act", "reading-shelf__finish")
    + r'(?=[^>]*\btype="button")(?=[^>]*\bid="(?P<finish_id>[^"]+)")'
    + r'(?=[^>]*\baria-labelledby="(?P=finish_id) (?P=title_id)")'
    + r"""(?=[^>]*\bhx-headers='\{"X-CSRFToken":"[^"]+"\}')"""
    + r'[^>]*\bhx-post="(?P<finish>[^"]*)"[^>]*>\s*Perskaičiau\s*</button>'
)
SPINE_PARTS = (
    "update",
    "title_id",
    "title",
    "author",
    "started",
    "finish_id",
    "finish",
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


@pytest.mark.parametrize(
    "make_url", [_new_goal_url, _update_goal_url], ids=["new", "update"]
)
def test_overview_goal_pencil_opens_the_goal_form(client_logged, main_user, make_url):
    select_year(main_user, 1999)
    link = make_url()

    content = client_logged.get(reverse("books:index")).content.decode("utf-8")

    assert stat_card_edit_urls(content) == [link]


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

    spines = [m.group(*SPINE_PARTS) for m in SHELF_SPINE.finditer(content)]
    assert (SHELF_TITLE.findall(content), spines) == (
        ["2"],
        [
            (
                f"/books/update/{newer.pk}/",
                f"spine-{newer.pk}",
                "Žemjūrės burtininkas",
                "Le Guin",
                "1999-11-02",
                f"finish-{newer.pk}",
                f"/books/finish/{newer.pk}/",
            ),
            (
                f"/books/update/{older.pk}/",
                f"spine-{older.pk}",
                "Karas ir taika",
                "Tolstojus",
                "1998-03-14",
                f"finish-{older.pk}",
                f"/books/finish/{older.pk}/",
            ),
        ],
    )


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


def _seed_two_pages(user):
    models.Book.objects.bulk_create(
        BookFactory.build_batch(51, user=user, started=date(1999, 1, 1), **PAGED)
    )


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
    _seed_two_pages(main_user)

    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, params).content.decode("utf-8")

    link_url = reverse(link[0], kwargs=link[1])
    # the other page's number and the next or previous arrow, as (title, label)
    assert [
        (drawn["url"], drawn["target"], drawn["title"], drawn["text"])
        for drawn in page_links(content)
    ] == [(f"{link_url}?{query}", "#data", title, text) for title, text in links]


@pytest.mark.parametrize(
    ("url_name", "kwargs", "params", "rows", "notices"),
    [
        ("books:list", {"scope": "year"}, {}, [THIS_YEAR], 0),
        ("books:list", {"scope": "all"}, {}, [THIS_YEAR, OLD_BOOK], 0),
        ("books:list", {"scope": "bogus"}, {}, [THIS_YEAR], 0),
        ("books:search", {}, {"search": "Old Book"}, [OLD_BOOK], 0),
        ("books:search", {}, {"search": "1999 year"}, [THIS_YEAR], 0),
        ("books:search", {}, {"search": "xxx"}, [], 1),
        ("books:search", {}, {"search": "-y -5"}, [], 1),
        ("books:search", {}, {"search": "-y 10000"}, [], 1),
        # flags combine by and: the word alone would find a Book
        ("books:search", {}, {"search": "-y 99999 -c Ona"}, [], 1),
    ],
    ids=[
        "list",
        "list_all",
        "list_junk",
        "search",
        "search_year",
        "search_none",
        "search_below_the_first_year",
        "search_above_the_last_year",
        "search_impossible_year_and_a_word",
    ],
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


def test_the_reading_shelf_lists_alike_books_newest_first(main_user, client_logged):
    select_year(main_user, 1999)
    for title in ("Title 1", "Title 3", "Title 2"):
        BookFactory(started=date(1999, 1, 1), author="Ona", title=title)

    url = reverse("books:tab_data", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    actual = [spine["title"] for spine in SHELF_SPINE.finditer(content)]
    assert actual == ["Title 2", "Title 3", "Title 1"]


@pytest.mark.parametrize("scope", ["year", "all"])
def test_the_book_table_lists_alike_books_newest_first(main_user, client_logged, scope):
    select_year(main_user, 1999)
    day = date(1999, 1, 1)
    BookFactory(started=day, author="Ada", title="Another Author")
    BookFactory(started=date(1999, 1, 2), author="Zita", title="Next Day")
    BookFactory(started=day, author="Ona", title="Title 1")
    BookFactory(started=day, author="Ona", title="Title 3", ended=day)
    BookFactory(started=day, author="Ona", title="Title 2")

    url = reverse("books:list", kwargs={"scope": scope})
    actual = client_logged.get(url).content.decode("utf-8")

    assert [row[1] for row in ROW.findall(actual)] == [
        "Next Day",
        "Another Author",
        "Title 2",
        "Title 3",
        "Title 1",
    ]


@pytest.mark.parametrize(
    ("ended", "end_cell"),
    [(None, (("open-book",), "skaitoma")), (date(1999, 1, 31), ((), "1999-01-31"))],
    ids=["open_book_is_marked", "finished_book_is_not"],
)
def test_a_book_row_marks_its_end_cell_only_while_open(client_logged, ended, end_cell):
    BookFactory(ended=ended)

    url = reverse("books:list", kwargs={"scope": "year"})
    actual = client_logged.get(url).content.decode("utf-8")

    rows = re.findall(r'<tr hx-get="[^"]*"([^>]*)>', actual)
    assert (
        [
            (hooks_of(classes, "open-book"), text)
            for classes, text in END_CELL.findall(actual)
        ],
        [split_class(attrs, "open-book")[0] for attrs in rows],
    ) == ([end_cell], [()])


@pytest.mark.parametrize(
    ("scope", "notice"),
    [
        ("year", "2001 metais įrašų nėra."),
        ("all", "Įrašų nėra"),
    ],
    ids=["this_year_names_the_year", "all_books_names_no_year"],
)
def test_an_empty_listing_names_the_reading_year_only_in_its_scope(
    client_logged, main_user, scope, notice
):
    select_year(main_user, 2001)

    url = reverse("books:list", kwargs={"scope": scope})
    actual = client_logged.get(url).content.decode("utf-8")

    assert re.findall(rf"\A\s*<div {hook('alert')}>\s*(.*?)\s*</div>\s*\Z", actual) == [
        notice
    ]


def _new_book_url():
    return reverse("books:new")


def _update_book_url(started=date(1999, 2, 3), remark="Pastaba"):
    book = BookFactory(started=started, author="Ona", title="Pasaka", remark=remark)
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

    assert form_posts_to(actual, form_id) == url
    assert [pattern for pattern in expected if not re.search(pattern, actual)] == []


def _saved_goal_url():
    pk = models.BookTarget.objects.get().pk
    return reverse("books:target_update", kwargs={"pk": pk})


def _reading_years_list():
    return reverse("books:list", kwargs={"scope": "year"})


# a Book's fields in its table row's order
BOOK_CELLS = ("author", "title", "remark", "started", "ended")
GOAL_SAVED = (
    {"year": 1999, "quantity": 66},
    models.BookTarget,
    ("year", "quantity"),
    (1999, 66),
    _saved_goal_url,
    [],
)


# a Book's row stands in the Reading year's table while open or ended in it; a Goal's
# page draws no Book table
@pytest.mark.parametrize(
    ("make_url", "data", "model", "fields", "saved", "lands", "table"),
    [
        (
            _new_book_url,
            {"started": "1999-01-01", "author": "AAA", "title": "TTT"},
            models.Book,
            ("started", "author", "title"),
            (date(1999, 1, 1), "AAA", "TTT"),
            _reading_years_list,
            [("AAA", "TTT", "", "1999-01-01", "skaitoma")],
        ),
        (
            partial(_update_book_url, date(1999, 1, 5)),
            {
                "started": "1999-01-01",
                "ended": "1999-01-31",
                "author": "AAA",
                "title": "TTT",
            },
            models.Book,
            BOOK_CELLS,
            ("AAA", "TTT", "", date(1999, 1, 1), date(1999, 1, 31)),
            _reading_years_list,
            [("AAA", "TTT", "", "1999-01-01", "1999-01-31")],
        ),
        (
            partial(_update_book_url, date(1999, 1, 1), remark="Senoji"),
            {
                "started": "1999-12-31",
                "ended": "2010-12-31",
                "author": "BBB",
                "title": "UUU",
                "remark": "Pastaba",
            },
            models.Book,
            BOOK_CELLS,
            ("BBB", "UUU", "Pastaba", date(1999, 12, 31), date(2010, 12, 31)),
            _reading_years_list,
            [],
        ),
        (
            partial(_update_book_url, date(1974, 12, 12)),
            {"started": "1999-03-03", "author": "XXX", "title": "YYY", "remark": "ZZZ"},
            models.Book,
            BOOK_CELLS,
            ("XXX", "YYY", "ZZZ", date(1999, 3, 3), None),
            _reading_years_list,
            [("XXX", "YYY", "ZZZ", "1999-03-03", "skaitoma")],
        ),
        (_new_goal_url, *GOAL_SAVED),
        (_update_goal_url, *GOAL_SAVED),
    ],
    ids=[
        "book",
        "book_update_same_year",
        "book_update_another_year",
        "book_update_started_long_ago",
        "goal_new",
        "goal_update",
    ],
)
def test_a_saved_form_lands_its_row(
    client_logged, main_user, make_url, data, model, fields, saved, lands, table
):
    response = client_logged.post(make_url(), data, follow=True)

    assert (
        response.redirect_chain,
        list(model.objects.values_list("user", *fields)),
        ROW.findall(response.content.decode("utf-8")),
    ) == ([(lands(), 302)], [(main_user.pk, *saved)], table)


@pytest.mark.parametrize(
    ("make_url", "data", "field", "message"),
    [
        (
            _new_book_url,
            {"started": "", "author": "AAA", "title": "TT"},
            "started",
            REQUIRED,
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
            REQUIRED,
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


@pytest.fixture
def finish_day(monkeypatch):
    # a travel would move date.today() too, so a view reading the clock would pass
    monkeypatch.setattr(TodayMixin, "today", date(2026, 12, 1))


RELOAD = ['{"reload": {}}']


@pytest.mark.usefixtures("finish_day")
@pytest.mark.parametrize(
    ("url_name", "ended", "triggers", "expected"),
    [
        ("books:finish", None, [], date(2026, 12, 1)),
        ("books:finish", date(2026, 11, 20), [], date(2026, 11, 20)),
        ("books:finish_undo", date(2026, 12, 1), RELOAD, None),
        ("books:finish_undo", date(2026, 11, 20), RELOAD, date(2026, 11, 20)),
    ],
    ids=[
        "finish_an_open_book",
        "finish_a_finished_book",
        "undo_todays_finish",
        "undo_another_days_finish",
    ],
)
def test_a_finish_or_its_reloading_undo_moves_the_end_only_where_it_may(
    client_logged, url_name, ended, triggers, expected
):
    book = BookFactory(ended=ended)

    response = client_logged.post(reverse(url_name, kwargs={"pk": book.pk}))

    book.refresh_from_db()
    sent = [v for name, v in response.headers.items() if name.lower() == "hx-trigger"]
    assert (response.status_code, sent, book.ended) == (204, triggers, expected)


@pytest.mark.usefixtures("finish_day")
@pytest.mark.parametrize(
    ("url_name", "ended"),
    [("books:finish", None), ("books:finish_undo", date(2026, 12, 1))],
    ids=["finish", "undo"],
)
@pytest.mark.parametrize(
    ("act", "owner", "status"),
    [
        (lambda client, url: client.post(url), lambda mine, theirs: theirs, 404),
        (lambda client, url: client.get(url), lambda mine, theirs: mine, 405),
        (lambda client, url: client.options(url), lambda mine, theirs: mine, 405),
    ],
    ids=["another_users_book", "get", "options"],
)
def test_a_finish_or_its_undo_refused_changes_nothing(
    client_logged, main_user, second_user, url_name, ended, act, owner, status
):
    book = BookFactory(ended=ended, user=owner(main_user, second_user))

    response = act(client_logged, reverse(url_name, kwargs={"pk": book.pk}))

    book.refresh_from_db()
    assert (response.status_code, book.ended) == (status, ended)


# a Book finished in a later year is no longer the started year's, and is today's;
# a Book that ended in the started year stays there
@pytest.mark.usefixtures("finish_day")
@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2025, [("Jonas", "Liko", "Kita", "2025-01-05", "2025-02-02")]),
        (2026, [("Ona", "Pasaka", "Pastaba", "2025-03-03", "2026-12-01")]),
    ],
    ids=["started_year", "ended_year"],
)
def test_a_finish_moves_a_book_to_the_reading_year_it_ends_in(
    client_logged, main_user, year, expected
):
    BookFactory(
        started=date(2025, 1, 5),
        ended=date(2025, 2, 2),
        author="Jonas",
        title="Liko",
        remark="Kita",
    )
    book = BookFactory(
        started=date(2025, 3, 3), author="Ona", title="Pasaka", remark="Pastaba"
    )
    client_logged.post(reverse("books:finish", kwargs={"pk": book.pk}))
    select_year(main_user, year)

    url = reverse("books:list", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    assert ROW.findall(content) == expected


# the note's words and role, each by the element that carries it; SHELF_SPINE
# reads the finish button's, the failed-finish webtest the failure's
@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        pytest.param(
            r'<button\b[^>]*\bx-ref="undo"[^>]*>\s*([^<]*?)\s*</button>',
            "Atšaukti",
            id="undo_button",
        ),
        pytest.param(
            element("button", "reading-shelf__finish") + r'[^>]*\bdata-note="([^"]*)"',
            "„Pasaka” perskaityta.",
            id="note",
        ),
        # a screen reader reads the note out as it changes: a finish, its failure
        pytest.param(
            r'<div\b[^>]*\brole="([^"]*)"[^>]*>\s*'
            + element("div", "reading-shelf__note"),
            "status",
            id="status",
        ),
    ],
)
def test_the_finish_note_reads_by_its_element(client_logged, pattern, expected):
    BookFactory(title="Pasaka")

    url = reverse("books:tab_data", kwargs={"scope": "year"})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.findall(pattern, content) == [expected]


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
    _seed_two_pages(main_user)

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


@pytest.mark.parametrize(
    ("make_url", "data"),
    [
        (_new_goal_url, {"year": 1999, "quantity": 66}),
        (_update_goal_url, {"year": 1999, "quantity": 67}),
        (_new_book_url, {"started": "1999-01-01", "author": "AAA", "title": "TTT"}),
        (_update_book_url, {"started": "1999-03-03", "author": "BBB", "title": "UUU"}),
    ],
    ids=["goal_new", "goal_update", "book_new", "book_update"],
)
def test_a_saved_book_or_goal_triggers_reload(client_logged, make_url, data):
    response = client_logged.post(make_url(), data, headers={"HX-Request": "true"})

    assert response.headers.get("HX-Trigger") == '{"reload": {}}'


RESET_BUTTON = re.compile(
    element("button", "button-secondary") + r'[^>]*hx-get="([^"]*)"'
)
TABLE_HOOKS = ("book-table", *PAPER_TABLE_HOOKS)


def _whole_paper_page(content):
    return {
        **paper_page_parts(content),
        "skin": bool(re.search(rf"<div {hook('paper-skin')}", content)),
    }


def _quick_adds(content):
    """The attributes besides its class of each quick-add."""
    return [
        attrs.strip()
        for attrs in re.findall(rf"<div {hook('quick-add')}([^>]*)>", content)
    ]


def _navbar_links(url):
    def read(content):
        return re.findall(
            rf'<a href="({url})">([^<]*)</a>', MAIN_NAV.search(content)[1]
        )

    return read


def _text_left_heads(content):
    headers = re.findall(r'<th class="([^"]*)">([^<]*)</th>', content)
    return [label for classes, label in headers if "text-left" in classes.split()]


def _text_left_cells(content):
    cells = re.findall(r'<td class="([^"]*)">', content)
    return [hooks_of(classes, "text-left") for classes in cells]


# a Book row's double click, its title's edit link and its bin
BOOK_ACTS = lead_cell_forms("books:update", "books:delete")


def _paged_book(ended):
    return lambda: BookFactory(started=date(1999, 1, 1), **(PAGED | {"ended": ended}))


def _no_books():
    return ()


INDEX = reverse_lazy("books:index")
DATA = reverse_lazy("books:tab_data", kwargs={"scope": "year"})
LIST = reverse_lazy("books:list", kwargs={"scope": "year"})
TEXT_LEFT = ("text-left",)
# a Book table's header labels, its No. first
HEADS = [
    "Nr.",
    "Autorius",
    "Pavadinimas",
    "Pastaba",
    "Pradėta skaityti",
    "Baigta skaityti",
]


def _a_book():
    return BookFactory(started=date(1999, 1, 1))


# what a Books response draws, by the request it answers and the books it holds; the
# shelf is the tab's alone: a listing swaps #data under it
@pytest.mark.parametrize(
    "url, seed, read, expected_of",
    [
        pytest.param(
            reverse_lazy("books:tab_index"),
            _no_books,
            _whole_paper_page,
            lambda _: {
                **dict.fromkeys(PAPER_PARTS, True),
                "skin": True,
            },
            id="index_is_the_whole_paper_page",
        ),
        pytest.param(
            INDEX,
            _no_books,
            nav_tabs,
            lambda _: [
                ("index", reverse("books:tab_index"), "Apžvalga"),
                (
                    "data",
                    reverse("books:tab_data", kwargs={"scope": "year"}),
                    "Knygų sąrašas",
                ),
            ],
            id="nav_offers_every_tab",
        ),
        pytest.param(
            INDEX,
            _no_books,
            lambda content: re.findall(
                rf"<h1 {hook('visually-hidden')}>([^<]*)</h1>", content
            ),
            lambda _: ["Knygos"],
            id="index_heading",
        ),
        pytest.param(
            INDEX,
            _no_books,
            lambda content: re.findall(
                r'<script[^>]*src="([^"]*js/chart_paper\.js)"', content
            ),
            lambda _: ["/static/js/chart_paper.js"],
            id="index_chart_theme",
        ),
        pytest.param(
            INDEX,
            _no_books,
            lambda content: re.findall(
                rf"<h2 {hook('panel__title')}>([^<]*)</h2>", content
            ),
            lambda _: ["Perskaitytos knygos"],
            id="index_finished_panel",
        ),
        pytest.param(
            INDEX, _no_books, _quick_adds, lambda _: [""], id="index_one_quick_add"
        ),
        pytest.param(
            INDEX,
            _no_books,
            quick_add_pills,
            lambda _: [
                ("button", "", f'hx-get="{reverse("books:new")}"', "Pridėti knygą")
            ],
            id="index_adds_a_book_from_its_foot",
        ),
        pytest.param(
            INDEX,
            _no_books,
            _navbar_links("/books/data/all/"),
            lambda _: [("/books/data/all/", "Visi įrašai")],
            id="navbar_all_records_opens_the_data_tab_on_every_year",
        ),
        pytest.param(
            INDEX,
            _a_book,
            lambda content: parts_in_order(content, PAGE_PARTS),
            lambda _: ["cards", "chart"],
            id="index_draws_its_cards_then_its_chart_alone",
        ),
        pytest.param(
            DATA,
            _no_books,
            OPEN_TAB.findall,
            lambda _: ["data"],
            id="nav_selects_the_open_tab",
        ),
        pytest.param(
            DATA,
            _no_books,
            PAGE_TITLE.findall,
            lambda _: ["Knygos | Knygų sąrašas"],
            id="browser_title_names_the_open_tab",
        ),
        pytest.param(
            DATA,
            _no_books,
            RESET_BUTTON.findall,
            lambda _: [reverse("books:list", kwargs={"scope": "year"})],
            id="search_reset_year",
        ),
        pytest.param(
            reverse_lazy("books:tab_data", kwargs={"scope": "all"}),
            _no_books,
            RESET_BUTTON.findall,
            lambda _: [reverse("books:list", kwargs={"scope": "all"})],
            id="search_reset_all_records",
        ),
        pytest.param(
            reverse_lazy("books:tab_data", kwargs={"scope": "bogus"}),
            _no_books,
            RESET_BUTTON.findall,
            lambda _: [reverse("books:list", kwargs={"scope": "year"})],
            id="search_reset_junk_resets_to_the_year",
        ),
        pytest.param(
            DATA,
            _paged_book(date(1999, 1, 31)),
            lambda content: parts_in_order(content, PAGE_PARTS),
            lambda _: ["search", "search input", "table"],
            id="no_open_book_no_shelf",
        ),
        pytest.param(
            DATA,
            _paged_book(None),
            lambda content: parts_in_order(content, PAGE_PARTS),
            lambda _: ["shelf", "search", "search input", "table"],
            id="shelf_above_the_search",
        ),
        pytest.param(
            LIST,
            _paged_book(None),
            lambda content: parts_in_order(content, PAGE_PARTS),
            lambda _: [],
            id="listing_draws_no_shelf",
        ),
        pytest.param(
            DATA,
            _paged_book(date(1999, 1, 31)),
            ROW.findall,
            lambda _: [("Ona", "Pasaka", "Pastaba", "1999-01-01", "1999-01-31")],
            id="data_tab_lists_a_finished_book",
        ),
        pytest.param(
            DATA,
            _paged_book(None),
            ROW.findall,
            lambda _: [PAGED_ROW],
            id="data_tab_lists_an_open_book",
        ),
        pytest.param(
            LIST,
            _a_book,
            _text_left_heads,
            lambda _: ["Nr.", "Autorius", "Pavadinimas", "Pastaba"],
            id="table_heads_its_text_columns_left",
        ),
        # a row's names read left, as their headers do: the skin's cells read right
        pytest.param(
            LIST,
            _a_book,
            _text_left_cells,
            lambda _: [TEXT_LEFT] * 4 + [()] * 3,
            id="table_row_reads_its_names_left",
        ),
        pytest.param(
            LIST,
            _a_book,
            head_cells,
            lambda _: [*[((), label) for label in HEADS], BIN_HEAD],
            id="table_heads_its_six_columns_and_its_bins",
        ),
        pytest.param(
            LIST,
            _a_book,
            lambda content: acts_both_ways(content, lead=2),
            lambda book: both_ways(BOOK_ACTS(book.pk)),
            id="table_row_title_and_bin_open_its_own_forms",
        ),
        pytest.param(
            LIST,
            _a_book,
            table_shells(*TABLE_HOOKS),
            lambda _: [(TABLE_HOOKS, "")],
            id="table_draws_its_shell",
        ),
        pytest.param(
            DATA,
            _a_book,
            SEARCH_FORM.findall,
            lambda _: [("/books/search/", "#data", "search")],
            id="tab_data_searches_into_its_list",
        ),
    ],
)
def test_a_books_response_draws(client_logged, main_user, url, seed, read, expected_of):
    # the Data Tab lists the selected year's books; the seeds are dated 1999
    select_year(main_user, 1999)
    seeded = seed()

    content = client_logged.get(url).content.decode("utf-8")

    assert read(content) == expected_of(seeded)
