from datetime import date

import pytest

from ...core.tests.utils import CONTROL, REQUIRED, too_long, too_short
from ..forms import BookForm, BookTargetForm
from .factories import BookTargetFactory

TODAY = date(2000, 2, 2)
BOOK = {"author": "Author", "title": "Title"}

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("form_class", "controls"),
    [
        (
            BookForm,
            [
                ("input", "text", "started"),
                ("input", "text", "ended"),
                ("input", "text", "author"),
                ("input", "text", "title"),
                ("textarea", "", "remark"),
                ("input", "hidden", "user"),
            ],
        ),
        (
            BookTargetForm,
            [
                ("input", "text", "year"),
                ("input", "number", "quantity"),
                ("input", "hidden", "user"),
            ],
        ),
    ],
    ids=["book", "book_target"],
)
def test_form_init_fields(main_user, form_class, controls):
    form = form_class(user=main_user, today=TODAY).as_p()

    assert CONTROL.findall(form) == controls


@pytest.mark.parametrize(
    ("form_class", "expected"),
    [
        (BookForm, '<input type="text" name="started" value="1999-01-01"'),
        (BookTargetForm, '<input type="text" name="year" value="1999"'),
    ],
    ids=["book_year", "book_target_year"],
)
def test_form_year_initial_value(main_user, form_class, expected):
    form = form_class(user=main_user, today=date(1974, 1, 1)).as_p()

    assert expected in form


@pytest.mark.parametrize("field", ["started", "ended"])
def test_book_date_widgets(main_user, field):
    form = BookForm(user=main_user, today=TODAY)

    assert form[field].widget_type == "datepicker"


OUT_OF_YEARS = "Metai turi būti tarp 1997 ir 2000"
IN_THE_FUTURE = "Data negali būti ateityje"


@pytest.mark.parametrize(
    ("data", "errors"),
    [
        ({"started": "1996-1-1"}, {"started": [OUT_OF_YEARS]}),
        ({"started": "2001-1-1"}, {"started": [OUT_OF_YEARS, IN_THE_FUTURE]}),
        ({"started": "2000-2-3"}, {"started": [IN_THE_FUTURE]}),
        ({"started": "1999-1-1", "ended": "2000-2-3"}, {"ended": [IN_THE_FUTURE]}),
        (
            {"started": "1999-1-2", "ended": "1999-1-1"},
            {"ended": ["Baigta skaityti negali būti anksčiau nei pradėta skaityti."]},
        ),
    ],
    ids=[
        "invalid_start_year_1996",
        "invalid_start_year_2001",
        "invalid_start_date",
        "invalid_end_date",
        "end_date_earlier_than_start_date",
    ],
)
def test_book_refuses_a_date(main_user, data, errors):
    main_user.journal.first_record = date(1997, 1, 1)
    main_user.journal.save()
    form = BookForm(
        user=main_user, today=TODAY, data={"author": "Author", "title": "Title", **data}
    )

    assert form.errors == errors


@pytest.mark.parametrize(
    ("form_class", "fields"),
    [
        (BookForm, ["started", "author", "title"]),
        (BookTargetForm, ["year", "quantity"]),
    ],
    ids=["book", "book_target"],
)
def test_blank_data(main_user, form_class, fields):
    form = form_class(user=main_user, today=TODAY, data={})

    assert form.errors == {field: [REQUIRED] for field in fields}


def _too_long(field, length):
    return {field: [too_long(254, length)]}


def _too_short(field, minimum, length):
    return {field: [too_short(minimum, length)]}


@pytest.mark.parametrize(
    ("field", "value", "errors"),
    [
        ("author", "AA", _too_short("author", 3, 2)),
        ("title", "T", _too_short("title", 2, 1)),
        ("author", "A" * 254, {}),
        ("title", "T" * 254, {}),
        ("author", "A" * 255, _too_long("author", 255)),
        ("title", "T" * 255, _too_long("title", 255)),
    ],
    ids=[
        "author_too_short",
        "title_too_short",
        "author_at_max_length",
        "title_at_max_length",
        "author_one_over_max_length",
        "title_one_over_max_length",
    ],
)
def test_book_text_length(main_user, field, value, errors):
    data = {
        "started": "1999-01-01",
        "ended": "1999-01-31",
        "author": "Author",
        "title": "Title",
        field: value,
    }

    form = BookForm(user=main_user, today=TODAY, data=data)

    assert form.errors == errors


@pytest.mark.parametrize(
    ("form_class", "data", "saved"),
    [
        pytest.param(
            BookForm,
            {"started": "1999-01-01", "ended": "1999-01-31", **BOOK},
            {"started": date(1999, 1, 1), "ended": date(1999, 1, 31), **BOOK},
            id="book_ended_after_started",
        ),
        pytest.param(
            BookForm,
            {"started": "1999-01-01", "ended": "1999-01-01", **BOOK},
            {"started": date(1999, 1, 1), "ended": date(1999, 1, 1), **BOOK},
            id="book_ended_on_started",
        ),
        pytest.param(
            BookTargetForm,
            {"year": "2000", "quantity": 1.0},
            {"year": 2000, "quantity": 1.0},
            id="book_target_text",
        ),
        pytest.param(
            BookTargetForm,
            {"year": 2000, "quantity": 1.0},
            {"year": 2000, "quantity": 1.0},
            id="book_target_number",
        ),
    ],
)
def test_a_valid_form_saves_its_row(main_user, form_class, data, saved):
    form = form_class(user=main_user, today=TODAY, data=data)

    assert form.is_valid()

    row = form.save()

    assert {name: getattr(row, name) for name in saved} == saved
    assert row.user == main_user


def test_book_target_year_validation(main_user):
    BookTargetFactory()

    form = BookTargetForm(
        user=main_user, today=TODAY, data={"year": 1999, "quantity": 200}
    )

    assert not form.is_valid()

    assert form.errors == {"year": ["1999 metai jau turi tikslą."]}


@pytest.mark.parametrize(
    ("form_class", "data"),
    [
        (BookForm, {"started": "1999-01-01", "author": "Author", "title": "Title"}),
        (BookTargetForm, {"year": 2000, "quantity": 1}),
    ],
    ids=["book", "book_target"],
)
def test_a_posted_user_is_ignored(main_user, second_user, form_class, data):
    form = form_class(
        user=main_user, today=TODAY, data={**data, "user": second_user.pk}
    )

    assert form.is_valid()

    assert form.save().user == main_user
