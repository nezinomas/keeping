from datetime import date

import pytest

from ...services.search import search_books
from ..factories import BookFactory


def _book(started, author, title, remark):
    return {"started": started, "author": author, "title": title, "remark": remark}


JANUARY = _book(date(1999, 1, 1), "Author", "Book Title", "Remark")
# the rows' words match neither: only a date finds them
JANUARY_OTHER = _book(date(1999, 1, 2), "Jonė", "Upė", "Vėjuje")
FEBRUARY = _book(date(1999, 2, 1), "Ignė", "Ruduo", "Miške")
# the rows' dates miss it: only a word finds it
LATER = _book(date(3333, 1, 1), "Author", "Book Title", "ZZZ")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "_search, books",
    [
        ("1999", [FEBRUARY, JANUARY_OTHER, JANUARY]),
        ("-y1999", [FEBRUARY, JANUARY_OTHER, JANUARY]),
        ("1999.1", [JANUARY_OTHER, JANUARY]),
        ("1999-1", [JANUARY_OTHER, JANUARY]),
        ("-y 1999 -m 1", [JANUARY_OTHER, JANUARY]),
        ("2000", []),
        ("-y 2000", []),
        ("a", []),
        ("ab", []),
        ("auth", [LATER, JANUARY]),
        ("-c auth", [LATER, JANUARY]),
        ("titl", [LATER, JANUARY]),
        ("-c titl", [LATER, JANUARY]),
        ("remark", [JANUARY]),
        ("-r remark", [JANUARY]),
        ("1999.1 auth", [JANUARY]),
        ("1999-1 auth", [JANUARY]),
        ("-r 1999 -m 1 -c auth", []),
        ("-y 1999 -m 1 -c auth", [JANUARY]),
        ("1999.1 titl", [JANUARY]),
        ("1999-1 titl", [JANUARY]),
        ("-y 1999 -m 1 -c titl", [JANUARY]),
    ],
)
def test_books_search(main_user, _search, books):
    for book in (JANUARY, JANUARY_OTHER, FEBRUARY, LATER):
        BookFactory(**book)

    actual = [
        {name: row[name] for name in JANUARY}
        for row in search_books(main_user, _search)
    ]

    assert actual == books
