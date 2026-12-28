from datetime import date

import pytest
from django.core.validators import ValidationError
from django.db import IntegrityError

from ...core.tests.utils import at_least, at_most
from ..services.model_services import BookModelService, BookTargetModelService
from .factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


def _book(year, user):
    return BookFactory(started=date(year, 1, 1), user=user)


def _goal(year, user):
    return BookTargetFactory(year=year, user=user)


@pytest.mark.parametrize(
    ("make", "service", "read", "expected"),
    [
        (_book, BookModelService, lambda service: service.objects, [2000, 1999]),
        (_book, BookModelService, lambda service: service.items(), [2000, 1999]),
        (_goal, BookTargetModelService, lambda service: service.objects, [2000, 1999]),
        (_goal, BookTargetModelService, lambda service: service.items(), [2000, 1999]),
        (_goal, BookTargetModelService, lambda service: service.year(1999), [1999]),
    ],
    ids=["books", "book_items", "goals", "goal_items", "goal_year"],
)
def test_a_service_reads_its_users_rows_newest_first(
    main_user, second_user, make, service, read, expected
):
    mine = {year: make(year, main_user) for year in (1999, 2000)}
    make(1999, second_user)

    actual = read(service(main_user))

    assert list(actual) == [mine[year] for year in expected]


def test_book_year(main_user, second_user):
    open_book = BookFactory(title="x1", started=date(1999, 2, 1))
    finished = BookFactory(title="x2", started=date(1999, 1, 1), ended=date(1999, 1, 2))
    BookFactory(started=date(2000, 1, 1))
    BookFactory(started=date(1999, 1, 1), ended=date(2000, 1, 1))
    BookFactory(started=date(1999, 1, 1), user=second_user)

    actual = BookModelService(main_user).year(1999)

    assert list(actual) == [open_book, finished]


SEEDED = [
    (date(1999, 1, 1), None),
    (date(1999, 1, 1), date(1999, 1, 31)),
    (date(1999, 1, 1), date(1999, 12, 31)),
    (date(1998, 1, 1), date(1998, 1, 31)),
]


@pytest.mark.parametrize(
    ("books", "read", "expected"),
    [
        (
            SEEDED,
            lambda service: list(service.finished()),
            [{"year": 1998, "cnt": 1}, {"year": 1999, "cnt": 2}],
        ),
        (SEEDED, lambda service: service.finished_in(1999), 2),
        ([], lambda service: list(service.finished()), []),
        ([], lambda service: service.finished_in(1999), 0),
    ],
    ids=["every_year", "one_year", "every_year_no_data", "one_year_no_data"],
)
def test_book_finished(main_user, second_user, books, read, expected):
    for started, ended in books:
        BookFactory(started=started, ended=ended)
    BookFactory(started=date(1999, 1, 1), ended=date(1999, 3, 1), user=second_user)

    actual = read(BookModelService(main_user))

    assert actual == expected


def test_book_open_count(main_user, second_user):
    BookFactory(started=date(1999, 1, 1))
    BookFactory(started=date(1000, 1, 1))
    BookFactory(started=date(2000, 1, 1))
    BookFactory(started=date(3000, 1, 1))
    BookFactory(started=date(1999, 1, 1), ended=date(2000, 1, 31))
    BookFactory(started=date(1999, 1, 1), user=second_user)

    actual = BookModelService(main_user).open_count(1999)

    assert actual == 2


def test_book_target_str():
    actual = BookTargetFactory.build(year=1999, quantity=12)

    assert str(actual) == "1999: 12"


@pytest.mark.parametrize(
    "year, message",
    [
        pytest.param(1973, at_least(1974), id="1973"),
        pytest.param(2051, at_most(2050), id="2051"),
    ],
)
def test_book_target_year_is_refused_outside_its_range(year, message, main_user):
    actual = BookTargetFactory.build(year=year, user=main_user)

    with pytest.raises(ValidationError) as error:
        actual.full_clean()

    assert error.value.message_dict == {"year": [message]}


def test_book_target_year_unique(main_user):
    BookTargetFactory(year=1999, user=main_user)

    with pytest.raises(
        IntegrityError,
        match=r"^UNIQUE constraint failed: books_booktarget\.year, "
        r"books_booktarget\.user_id$",
    ):
        BookTargetFactory(year=1999, user=main_user)
