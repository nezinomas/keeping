from datetime import date

import pytest

from ...services.search import search_books
from ..factories import BookFactory


def _book(started, author, title, remark):
    return {"started": started, "author": author, "title": title, "remark": remark}


JANUARY = _book(date(1999, 1, 1), "Author", "Book Title", "Remark")
# the rows' words miss it: only a date finds it
JANUARY_OTHER = _book(date(1999, 1, 2), "Jonė", "Upė", "Vėjuje")
# JANUARY's author and title, out by the month alone, then by the year alone
FEBRUARY = _book(date(1999, 2, 1), "Author", "Book Title", "Miške")
LATER = _book(date(3333, 1, 1), "Author", "Book Title", "ZZZ")
# the other field holds each word: only a plain word or the other flag finds it
CROSSED = _book(date(2222, 1, 1), "Remark", "Remark", "Author, title")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "_search, books",
    [
        ("1999", [FEBRUARY, JANUARY_OTHER, JANUARY]),
        ("-y1999", [FEBRUARY, JANUARY_OTHER, JANUARY]),
        ("1999.1", [JANUARY_OTHER, JANUARY]),
        ("1999-1", [JANUARY_OTHER, JANUARY]),
        ("-y 1999 -m 1", [JANUARY_OTHER, JANUARY]),
        ("-m 1", [LATER, CROSSED, JANUARY_OTHER, JANUARY]),
        ("2000", []),
        ("-y 2000", []),
        ("a", []),
        ("oo", []),
        ("auth", [LATER, CROSSED, FEBRUARY, JANUARY]),
        ("-c auth", [LATER, FEBRUARY, JANUARY]),
        ("titl", [LATER, CROSSED, FEBRUARY, JANUARY]),
        ("-c titl", [LATER, FEBRUARY, JANUARY]),
        ("remark", [CROSSED, JANUARY]),
        ("-r remark", [JANUARY]),
        ("-r auth", [CROSSED]),
        ("1999.1 auth", [JANUARY]),
        ("1999-1 auth", [JANUARY]),
        ("-r 1999 -m 1 -c auth", []),
        ("-y 1999 -m 1 -c auth", [JANUARY]),
        ("1999.1 titl", [JANUARY]),
        ("1999-1 titl", [JANUARY]),
        ("-y 1999 -m 1 -c titl", [JANUARY]),
    ],
)
def test_books_search(main_user, second_user, _search, books):
    for book in (JANUARY, JANUARY_OTHER, LATER, CROSSED):
        BookFactory(**book)
    # started is the date searched: "2000" finds no Book by its end
    BookFactory(**FEBRUARY, ended=date(2000, 3, 1))
    BookFactory(**JANUARY, user=second_user)

    actual = [
        {name: row[name] for name in JANUARY}
        for row in search_books(main_user, _search)
    ]

    assert actual == books


@pytest.mark.django_db
@pytest.mark.parametrize(
    "_search, years",
    [
        pytest.param("-y 1", [1], id="first"),
        pytest.param("-y 9999", [9999], id="last"),
        pytest.param("-y 0 -c auth", [9999, 1999, 1], id="zero_is_no_year"),
        # nor the nearest end's row
        pytest.param("-y -5", [], id="below_the_first"),
        pytest.param("-y 10000", [], id="above_the_last"),
    ],
)
def test_books_search_reads_the_years_at_the_ends(main_user, _search, years):
    for year in (1, 1999, 9999):
        BookFactory(started=date(year, 1, 1), author="Author")

    actual = [row["started"].year for row in search_books(main_user, _search)]

    assert actual == years


@pytest.mark.django_db
def test_books_search_lists_a_day_newest_first(main_user):
    older = BookFactory(author="Author 1", title="Title 1")
    middle = BookFactory(author="Author 3", title="Title 3")
    newest = BookFactory(author="Author 2", title="Title 2")

    actual = [row["id"] for row in search_books(main_user, "remark")]

    assert actual == [newest.pk, middle.pk, older.pk]
