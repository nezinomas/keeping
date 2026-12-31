import re
from datetime import date
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import translation
from PIL import Image

from ...accounts.tests.factories import AccountFactory
from ...core.tests.utils import (
    ENTER_THE_PRICE,
    EXPANDS,
    INVALID_CHOICE,
    MONEY_TOO_LARGE,
    NO_LATIN_LETTER_OR_DIGIT,
    OPTIONS,
    PICK,
    PRICE_NOT_ADDED,
    REQUIRED,
    account_closed,
    hook,
    slug_taken,
    too_long,
    too_short,
)
from ..forms import ExpenseForm, ExpenseNameForm, ExpenseTypeForm
from ..forms_import import ReceiptUploadForm, ReviewLineForm
from .factories import ExpenseFactory, ExpenseNameFactory, ExpenseTypeFactory

pytestmark = pytest.mark.django_db

TODAY = date(2000, 1, 1)


one_pixel_gif = (
    b"\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x00\x00\x00\x21\xf9\x04"
    b"\x01\x0a\x00\x01\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02"
    b"\x02\x4c\x01\x00\x3b"
)


@pytest.fixture
def account():
    return AccountFactory()


@pytest.fixture
def expense_name():
    return ExpenseNameFactory(parent=ExpenseTypeFactory())


def _expense_data(account, expense_name, **overrides):
    """Valid ExpenseForm data; the type is the name's parent."""
    return {
        "date": "1999-01-01",
        "price": 112,
        "quantity": 1,
        "expense_type": expense_name.parent.pk,
        "expense_name": expense_name.pk,
        "account": account.pk,
        "remark": "",
        **overrides,
    }


def _expense_form(user, **kwargs):
    return ExpenseForm(user=user, today=TODAY, **kwargs)


def _saved_with_title(form_class, title, parent):
    """The type, or the name under `parent`, that `form_class` creates."""
    if form_class is ExpenseNameForm:
        return ExpenseNameFactory(title=title, parent=parent)
    return ExpenseTypeFactory(title=title)


@pytest.mark.parametrize(
    "field, mark",
    [
        pytest.param("date", hook("date-picker"), id="date_picks_a_day"),
        pytest.param("total_sum", 'inputmode="decimal"', id="price_typed_in_decimals"),
        pytest.param("price", "readonly[ >]", id="full_price_not_typed"),
    ],
)
def test_expense_form_gives_its_inputs_their_attributes(main_user, field, mark):
    form = _expense_form(main_user)

    named = rf'<input type="text" name="(\w+)"[^>]* {mark}'
    assert re.findall(named, str(form[field])) == [field]


@pytest.mark.parametrize(
    "form_class, field",
    [(ExpenseForm, "expense_type"), (ExpenseNameForm, "parent")],
    ids=["ExpenseForm", "ExpenseNameForm"],
)
def test_form_offers_only_the_current_users_expense_types(
    main_user, second_user, form_class, field
):
    t1 = ExpenseTypeFactory(title="T1")
    ExpenseTypeFactory(title="T2", journal=second_user.journal)

    form = form_class(user=main_user, today=TODAY)

    assert (OPTIONS.findall(str(form[field])), "T2" in form.as_p()) == (
        [("", " selected", PICK), (str(t1.pk), "", "T1")],
        False,
    )


@pytest.mark.parametrize(
    "form_class", [ExpenseForm, ReceiptUploadForm], ids=["expense", "upload"]
)
def test_expense_select_first_account(main_user, second_user, form_class):
    main_user.year = 1999
    AccountFactory(title="A0", closed=1998)
    AccountFactory(title="A1", journal=second_user.journal)
    a3 = AccountFactory(title="A3")
    a2 = AccountFactory(title="A2")

    form = form_class(user=main_user, today=TODAY)

    assert OPTIONS.findall(str(form["account"])) == [
        ("", "", PICK),
        (str(a2.pk), " selected", "A2"),
        (str(a3.pk), "", "A3"),
    ]


def test_expense_edit_offers_the_account_open_in_the_expense_year(
    main_user, expense_name
):
    main_user.year = 1999
    account = AccountFactory(closed=1998)
    expense = ExpenseFactory(
        date=date(1998, 6, 1),
        account=account,
        expense_type=expense_name.parent,
        expense_name=expense_name,
    )

    form = _expense_form(main_user, instance=expense)

    assert list(form.fields["account"].queryset) == [account]


def _expense_data_dated(expense, posted_date):
    return _expense_data(expense.account, expense.expense_name, date=posted_date)


@pytest.mark.parametrize(
    ("kwargs_of", "offered"),
    [
        pytest.param(
            lambda expense: {"instance": expense}, (" selected", "N-1998"), id="opened"
        ),
        pytest.param(
            lambda expense: {
                "instance": expense,
                "data": _expense_data_dated(expense, "01.06.1997"),
            },
            ("", "N-1997"),
            id="date_moved",
        ),
        pytest.param(
            lambda expense: {
                "instance": expense,
                "data": _expense_data_dated(expense, ""),
            },
            (" selected", "N-1998"),
            id="date_missing",
        ),
        pytest.param(
            lambda expense: {
                "instance": expense,
                "data": _expense_data_dated(expense, "x"),
            },
            (" selected", "N-1998"),
            id="date_unreadable",
        ),
        pytest.param(
            lambda expense: {"data": _expense_data_dated(expense, "1997-06-01")},
            ("", "N-1997"),
            id="new_dated",
        ),
        pytest.param(
            lambda expense: {"data": _expense_data_dated(expense, "")},
            ("", "N-1999"),
            id="new_date_missing",
        ),
    ],
)
def test_expense_form_offers_only_the_names_of_its_year(main_user, kwargs_of, offered):
    main_user.year = 1999
    parent = ExpenseTypeFactory()
    names = {
        year: ExpenseNameFactory(title=f"N-{year}", parent=parent, valid_for=year)
        for year in (1997, 1998, 1999)
    }
    expense = ExpenseFactory(
        date=date(1998, 6, 1), expense_type=parent, expense_name=names[1998]
    )

    form = _expense_form(main_user, **kwargs_of(expense))

    options = OPTIONS.findall(str(form["expense_name"]))
    assert [option[1:] for option in options] == [("", PICK), offered]


@pytest.mark.parametrize(
    ("edited", "posted_date", "offered"),
    [
        pytest.param(
            True,
            "1997-06-01",
            ["Iki 1997", "Iki 1998", "Iki 1999", "Kasa"],
            id="date_moved",
        ),
        pytest.param(True, "", ["Iki 1998", "Iki 1999", "Kasa"], id="date_missing"),
        pytest.param(
            False,
            "1998-06-01",
            ["Iki 1998", "Iki 1999", "Kasa"],
            id="new_dated",
        ),
        pytest.param(False, "", ["Iki 1999", "Kasa"], id="new_date_missing"),
    ],
)
def test_a_posted_expense_form_offers_the_accounts_open_in_its_year(
    main_user, edited, posted_date, offered
):
    main_user.year = 1999
    for year in (1997, 1998, 1999):
        AccountFactory(title=f"Iki {year}", closed=year)
    expense = ExpenseFactory(
        date=date(1998, 6, 1), account=AccountFactory(title="Kasa")
    )
    kwargs = {"instance": expense} if edited else {}

    form = _expense_form(
        main_user, data=_expense_data_dated(expense, posted_date), **kwargs
    )

    options = OPTIONS.findall(str(form["account"]))
    assert [label for _, _, label in options] == [PICK, *offered]


@pytest.mark.parametrize(
    ("journal", "errors", "options"),
    [
        pytest.param(
            "own",
            {"date": [account_closed("Uždaryta", 1999)]},
            [("", PICK), ("", "Kasa"), (" selected", "Uždaryta")],
            id="own",
        ),
        pytest.param(
            "other",
            {"account": [INVALID_CHOICE]},
            [("", PICK), ("", "Kasa")],
            id="other_journal",
        ),
    ],
)
def test_a_closed_account_just_posted_stays_chosen_in_its_own_journal(
    main_user, second_user, expense_name, journal, errors, options
):
    main_user.year = 1999
    AccountFactory(title="Kasa")
    owner = {"own": main_user, "other": second_user}[journal]
    closed = AccountFactory(title="Uždaryta", closed=1999, journal=owner.journal)

    form = _expense_form(
        main_user, data=_expense_data(closed, expense_name, date="2000-06-01")
    )

    offered = OPTIONS.findall(str(form["account"]))
    assert (form.errors, [option[1:] for option in offered]) == (errors, options)


def test_expense_edit_form_looks_up_no_default_account(
    main_user, django_assert_num_queries
):
    expense = ExpenseFactory()

    with django_assert_num_queries(0):
        _expense_form(main_user, instance=expense)


def test_expense_form_reads_a_decimal_comma(main_user, account, expense_name):
    form = _expense_form(
        main_user,
        data=_expense_data(account, expense_name, price="12,1", quantity=2),
    )

    assert form.errors == {}

    e = form.save()
    assert (
        e.date,
        e.price,
        e.expense_type,
        e.expense_name,
        e.account,
        e.quantity,
    ) == (date(1999, 1, 1), 1210, expense_name.parent, expense_name, account, 2)


@pytest.mark.parametrize(
    ("posted", "errors"),
    [
        ("1999-06-01", {}),
        ("", {"date": [REQUIRED]}),
        (
            "2000-06-01",
            {"date": [account_closed("Kasa", 1999)]},
        ),
    ],
)
def test_expense_date_is_valid_up_to_the_accounts_closed_year(
    main_user, expense_name, posted, errors
):
    main_user.year = 1999
    form = _expense_form(
        main_user,
        data=_expense_data(
            AccountFactory(title="Kasa", closed=1999), expense_name, date=posted
        ),
    )

    assert form.errors == errors


def test_expense_form_leaves_a_sum_in_its_box_out_of_the_price(
    main_user, account, expense_name
):
    data = _expense_data(account, expense_name, price="5.00", total_sum="12,80")
    form = _expense_form(main_user, data=data)

    assert form.errors == {}
    assert form.save().price == 500


def test_expense_form_draws_the_full_price_right_after_the_price(main_user):
    form = _expense_form(main_user)

    assert [field.name for field in form] == [
        "date",
        "account",
        "expense_type",
        "expense_name",
        "total_sum",
        "price",
        "quantity",
        "remark",
        "attachment",
        "exception",
    ]


@pytest.mark.parametrize(
    "posted",
    [
        {"price": "0.00"},
        {"price": "-5"},
        {"price": "0.00", "total_sum": ""},
        {"price": "0.00", "total_sum": "  "},
    ],
)
def test_expense_form_asks_for_the_price_when_the_full_price_is_not_above_zero(
    main_user, account, expense_name, posted
):
    data = _expense_data(account, expense_name, **posted)
    form = _expense_form(main_user, data=data)

    assert form.errors == {"price": [ENTER_THE_PRICE]}


@pytest.mark.parametrize(
    ("lang", "price", "total_sum", "error"),
    [
        ("lt", "0.00", "12,80", PRICE_NOT_ADDED),
        ("lt", "-5", "12,80", PRICE_NOT_ADDED),
        ("lt", "", "12,80", PRICE_NOT_ADDED),
        ("lt", "0.00", "abc", PRICE_NOT_ADDED),
        ("en", "0.00", "12.80", 'The price is not added: press "Add".'),
        ("lt", "10000001", "12,80", MONEY_TOO_LARGE),
    ],
)
def test_expense_form_names_a_price_typed_and_not_added(
    main_user, account, expense_name, lang, price, total_sum, error
):
    data = _expense_data(account, expense_name, price=price, total_sum=total_sum)

    with translation.override(lang):
        form = _expense_form(main_user, data=data)
        errors = form.errors

    assert errors == {"price": [error]}


def test_expense_form_quantity_starts_at_one(main_user):
    form = _expense_form(main_user)

    assert form["quantity"].value() == 1


QUANTITY_UNDER_ONE = {
    "quantity": ["Įsitikinkite, kad reikšmė yra didesnė arba lygi 1."]
}


@pytest.mark.parametrize(
    "quantity, errors",
    [(0, QUANTITY_UNDER_ONE), (1, {})],
)
def test_expense_form_quantity_is_at_least_one(
    main_user, account, expense_name, quantity, errors
):
    form = _expense_form(
        main_user,
        data=_expense_data(account, expense_name, price=0.01, quantity=quantity),
    )

    assert form.errors == errors


NOT_AN_IMAGE = {
    "attachment": [
        "Atsiųskite tinkamą paveiksliuką. Failas, kurį siuntėte nebuvo paveiksliukas, "
        "arba buvo sugadintas."
    ]
}


@pytest.mark.parametrize(
    "content, ext, errors",
    [
        pytest.param(one_pixel_gif, "gif", {}, id="gif"),
        pytest.param(one_pixel_gif, "jpeg", {}, id="jpeg"),
        pytest.param(one_pixel_gif, "png", {}, id="png"),
        pytest.param(b"x", "pdf", NOT_AN_IMAGE, id="pdf"),
    ],
)
def test_expenses_form_filefield(
    main_user, account, expense_name, content, ext, errors
):
    attachment = SimpleUploadedFile(f"x.{ext}", content, content_type=f"image/{ext}")

    form = _expense_form(
        main_user,
        data=_expense_data(account, expense_name),
        files={"attachment": attachment},
    )

    assert form.errors == errors


@pytest.mark.parametrize(
    "pixels_per_side, errors",
    [
        # the largest square RGB bmp within 4 MiB, and the next one
        pytest.param(1182, {}, id="within_the_limit"),
        pytest.param(
            1183,
            {"attachment": ["Per didelis vaizdo failas ( > 4Mb)"]},
            id="over_the_limit",
        ),
    ],
)
def test_expense_form_attachment_is_at_most_4_mib(
    main_user, account, expense_name, pixels_per_side, errors
):
    buffer = BytesIO()
    Image.new("RGB", (pixels_per_side, pixels_per_side)).save(buffer, "bmp")
    image = SimpleUploadedFile("test.bmp", buffer.getvalue(), content_type="image/bmp")

    form = _expense_form(
        main_user,
        data=_expense_data(account, expense_name),
        files={"attachment": image},
    )

    assert form.errors == errors


def test_an_expense_whose_attachment_file_is_gone_is_valid(
    main_user, account, expense_name
):
    form = _expense_form(
        main_user,
        instance=ExpenseFactory(attachment="gone.gif"),
        data=_expense_data(account, expense_name),
    )

    assert form.errors == {}


@pytest.mark.parametrize(
    "necessary, overrides, expect",
    [
        pytest.param(
            True,
            {},
            (
                {
                    "exception": [
                        "Būstas yra 'Būtina', todėl ji negali būti pažymėta kaip "
                        "'Išimtis'"
                    ]
                },
                None,
            ),
            id="necessary_type",
        ),
        pytest.param(
            True,
            {"expense_type": ""},
            (
                {
                    "expense_type": [REQUIRED],
                    "expense_name": [INVALID_CHOICE],
                },
                True,
            ),
            id="no_type",
        ),
        pytest.param(False, {}, ({}, True), id="not_necessary_type"),
    ],
)
def test_expense_form_refuses_an_exception_only_on_a_necessary_type(
    main_user, account, necessary, overrides, expect
):
    expense_type = ExpenseTypeFactory(title="Būstas", necessary=necessary)
    expense_name = ExpenseNameFactory(parent=expense_type)

    form = _expense_form(
        main_user,
        data=_expense_data(account, expense_name, exception=True, **overrides),
    )

    assert (form.errors, form.cleaned_data.get("exception")) == expect


@pytest.mark.parametrize(
    ("form_of", "query", "target"),
    [
        (_expense_form, "", "id_expense_name"),
        (
            lambda user: _expense_form(user, prefix="form-3"),
            "?prefix=form-3",
            "id_form-3-expense_name",
        ),
        (
            lambda user: _expense_form(
                user, instance=ExpenseFactory(date=date(1998, 6, 1))
            ),
            "?year=1998",
            "id_expense_name",
        ),
        (
            lambda user: _expense_form(
                user,
                instance=ExpenseFactory(date=date(1999, 6, 1)),
                prefix="form-3",
                data={"form-3-date": "1997-06-01"},
            ),
            "?prefix=form-3&amp;year=1997",
            "id_form-3-expense_name",
        ),
        (
            lambda user: ReviewLineForm(user=user, year=2005, prefix="form-3"),
            "?prefix=form-3&amp;year=2005",
            "id_form-3-expense_name",
        ),
    ],
    ids=[
        "default",
        "prefix",
        "expense_of_another_year",
        "date_moved_under_a_prefix",
        "review_line",
    ],
)
def test_an_expense_type_asks_for_the_names_of_the_forms_year(
    main_user, form_of, query, target
):
    main_user.year = 1999
    form = form_of(main_user).as_p()

    select = re.search(r'<select name="[^"]*expense_type"[^>]*>', form)[0]
    url = reverse("expenses:load_expense_name")
    assert dict(re.findall(r'(hx-[a-z]+)="([^"]*)"', select)) == {
        "hx-get": f"{url}{query}",
        "hx-target": f"#{target}",
        "hx-trigger": "change",
    }


def test_expense_name_choices_mixin_keeps_translated_name_label(main_user):
    form = _expense_form(main_user).as_p()

    assert '<label for="id_expense_name">Išlaidų pavadinimas:</label>' in form


@pytest.mark.parametrize(
    ("form_kwargs", "expect"),
    [
        pytest.param(
            lambda t1, t2: {"initial": {"expense_type": t1.pk}}, "N1", id="initial"
        ),
        pytest.param(
            lambda t1, t2: {
                "initial": {"expense_type": t1.pk},
                "data": {"expense_type": t2.pk},
            },
            "N2",
            id="posted_overrides_initial",
        ),
        pytest.param(
            lambda t1, t2: {"instance": ExpenseFactory(expense_type=t2)},
            "N2",
            id="instance",
        ),
    ],
)
def test_expense_name_choices_mixin_type_fills_names(main_user, form_kwargs, expect):
    t1 = ExpenseTypeFactory(title="T1")
    t2 = ExpenseTypeFactory(title="T2")
    names = {
        "N1": ExpenseNameFactory(title="N1", parent=t1),
        "N2": ExpenseNameFactory(title="N2", parent=t2),
    }

    form = _expense_form(main_user, **form_kwargs(t1, t2))

    assert list(form.fields["expense_name"].queryset) == [names[expect]]


@pytest.mark.parametrize(
    ("form_class", "field", "label"),
    [
        pytest.param(ExpenseTypeForm, "title", "Pavadinimas", id="type-title"),
        pytest.param(ExpenseTypeForm, "necessary", "Būtina", id="type-necessary"),
        pytest.param(ExpenseNameForm, "parent", "Išlaidų rūšis", id="name-parent"),
        pytest.param(ExpenseNameForm, "title", "Išlaidų pavadinimas", id="name-title"),
        pytest.param(ExpenseNameForm, "valid_for", "Galioja", id="name-valid_for"),
    ],
)
def test_expense_type_and_name_form_labels(main_user, form_class, field, label):
    form = form_class(user=main_user, today=TODAY)

    assert form[field].label == label


@pytest.mark.parametrize(
    "form_class, errors",
    [
        pytest.param(
            ExpenseForm,
            {
                "date": [REQUIRED],
                "price": [ENTER_THE_PRICE],
                "quantity": [REQUIRED],
                "expense_type": [REQUIRED],
                "expense_name": [REQUIRED],
                "account": [REQUIRED],
            },
            id="expense",
        ),
        pytest.param(ExpenseTypeForm, {"title": [REQUIRED]}, id="type"),
        pytest.param(
            ExpenseNameForm, {"parent": [REQUIRED], "title": [REQUIRED]}, id="name"
        ),
    ],
)
def test_form_blank_data_requires(main_user, form_class, errors):
    form = form_class(user=main_user, today=TODAY, data={})

    assert form.errors == errors


# Posted to both forms: ExpenseTypeForm has no `parent` field and ignores it.
@pytest.mark.parametrize(
    "form_class, existing, title, message",
    [
        pytest.param(
            ExpenseTypeForm, [], "aa", too_short(3, 2), id="type-title_too_short"
        ),
        pytest.param(
            ExpenseTypeForm, [], "a" * 255, too_long(100, 255), id="type-title_too_long"
        ),
        pytest.param(
            ExpenseNameForm, [], "x", too_short(3, 1), id="name-title_too_short"
        ),
        pytest.param(
            ExpenseNameForm, [], "a" * 255, too_long(254, 255), id="name-title_too_long"
        ),
        pytest.param(
            ExpenseTypeForm, [], "...", NO_LATIN_LETTER_OR_DIGIT, id="type-no_latin"
        ),
        pytest.param(
            ExpenseNameForm, [], "...", NO_LATIN_LETTER_OR_DIGIT, id="name-no_latin"
        ),
        pytest.param(
            ExpenseNameForm,
            [],
            "Pienas ½ l",
            EXPANDS,
            id="name-expanding_character",
        ),
        pytest.param(
            ExpenseTypeForm,
            ["Būstas"],
            "Būstas",
            "„Būstas“ jau yra.",
            id="type-identical",
        ),
        pytest.param(
            ExpenseNameForm,
            ["Pienas"],
            "Pienas",
            "„Pienas“ jau yra.",
            id="name-identical",
        ),
        pytest.param(
            ExpenseTypeForm,
            ["Būstas"],
            "Bustas",
            slug_taken("Būstas"),
            id="type-slug_taken",
        ),
        pytest.param(
            ExpenseNameForm,
            ["Pienas"],
            "PIENAS ",
            slug_taken("Pienas"),
            id="name-slug_taken",
        ),
    ],
)
def test_form_rejects_a_bad_title(main_user, form_class, existing, title, message):
    parent = ExpenseTypeFactory(title="Maistas")
    for existing_title in existing:
        _saved_with_title(form_class, existing_title, parent)

    form = form_class(
        user=main_user, today=TODAY, data={"title": title, "parent": parent.pk}
    )

    assert form.errors == {"title": [message]}


RESERVED_TITLE = {"title": ["Šis pavadinimas rezervuotas."]}


@pytest.mark.parametrize(
    "title, errors",
    [
        pytest.param("savings", RESERVED_TITLE, id="savings"),
        pytest.param("total", RESERVED_TITLE, id="total"),
        pytest.param("date", RESERVED_TITLE, id="date"),
        pytest.param("Savings", {}, id="case_differs"),
    ],
)
def test_expense_type_form_reserves_the_month_table_keys(main_user, title, errors):
    form = ExpenseTypeForm(user=main_user, today=TODAY, data={"title": title})

    assert form.errors == errors


@pytest.mark.parametrize(
    "journal, edited",
    [
        pytest.param("other", False, id="taken_in_another_journal"),
        pytest.param("own", True, id="its_own"),
    ],
)
def test_expense_type_slug_is_free(main_user, second_user, journal, edited):
    owner = {"own": main_user, "other": second_user}[journal]
    taken = ExpenseTypeFactory(title="Būstas", journal=owner.journal)
    kwargs = {"instance": taken} if edited else {}

    form = ExpenseTypeForm(
        user=main_user, today=TODAY, data={"title": "Bustas"}, **kwargs
    )

    assert form.errors == {}


@pytest.mark.parametrize("edit", [False, True], ids=["create", "edit"])
def test_expense_type_is_stored_as_posted_in_its_own_journal(
    main_user, second_user, edit
):
    kwargs = {}
    if edit:
        kwargs["instance"] = ExpenseTypeFactory(title="Old", journal=main_user.journal)

    form = ExpenseTypeForm(
        user=main_user,
        today=TODAY,
        **kwargs,
        data={"journal": second_user.journal.pk, "title": "Mine", "necessary": True},
    )

    assert form.errors == {}

    saved = form.save()
    saved.refresh_from_db()

    assert (saved.title, saved.necessary, saved.journal) == (
        "Mine",
        True,
        main_user.journal,
    )


@pytest.mark.parametrize(
    "posted, refused",
    [
        ("account", ["account"]),
        # a type refused leaves its name no parent to belong to
        ("expense_type", ["expense_type", "expense_name"]),
        ("expense_name", ["expense_type", "expense_name"]),
        ("unreadable_account", ["account"]),
        ("unreadable_type", ["expense_type", "expense_name"]),
    ],
    ids=["account", "type", "name", "unreadable_account", "unreadable_type"],
)
def test_expense_refuses_an_account_type_or_name_it_never_offered(
    main_user, second_user, posted, refused
):
    mine_type = ExpenseTypeFactory(title="Mine", journal=main_user.journal)
    theirs_type = ExpenseTypeFactory(title="Theirs", journal=second_user.journal)
    data = _expense_data(
        AccountFactory(title="Mine", journal=main_user.journal),
        ExpenseNameFactory(title="Mine", parent=mine_type),
    )
    theirs_name = ExpenseNameFactory(title="Theirs", parent=theirs_type)
    # a foreign name comes with its own type, or the parent filter rejects it first
    never_offered = {
        "account": {
            "account": AccountFactory(title="Theirs", journal=second_user.journal).pk
        },
        "expense_type": {"expense_type": theirs_type.pk},
        "expense_name": {
            "expense_type": theirs_type.pk,
            "expense_name": theirs_name.pk,
        },
        "unreadable_account": {"account": "abc"},
        "unreadable_type": {"expense_type": "abc"},
    }

    form = _expense_form(main_user, data=data | never_offered[posted])

    assert form.errors == {name: [INVALID_CHOICE] for name in refused}
