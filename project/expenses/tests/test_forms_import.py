import re
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from ...accounts.tests.factories import AccountFactory
from ...core.tests.utils import (
    INVALID_CHOICE,
    MONEY_TOO_LARGE,
    OPTIONS,
    PICK,
    RECEIPT_TOO_LARGE,
    RECEIPT_TOO_MANY,
    REQUIRED,
    account_closed,
    at_least,
    at_most,
    too_long,
)
from ..forms_import import (
    ReceiptUploadForm,
    ReviewFormSet,
    ReviewLineForm,
    ReviewReceiptForm,
)
from ..receipts.receipt import Receipt, ReceiptLine
from ..services.model_services import ExpenseKeywordModelService
from ..services.receipt_import import ReviewedLine
from .factories import ExpenseKeywordFactory, ExpenseNameFactory, ExpenseTypeFactory
from .import_posts import REQUIRED_FIELDS, line_data, management_data, row_data

pytestmark = pytest.mark.django_db

TODAY = date(2000, 1, 1)


def test_upload_form_date_initial(main_user):
    main_user.year = 2005

    form = ReceiptUploadForm(user=main_user, today=date(1974, 3, 4)).as_p()

    assert '<input type="text" name="date" value="2005-03-04"' in form


def _upload_form(user, account, on="1999-01-01", pdf_name="lydrastis.pdf"):
    pdf = SimpleUploadedFile(pdf_name, b"%PDF-1.4", content_type="application/pdf")
    return ReceiptUploadForm(
        user=user,
        today=TODAY,
        data={"date": on, "account": account.pk},
        files={"pdf": pdf},
    )


def _review_form(user, account, on="1999-01-01", **changes):
    return ReviewReceiptForm(
        user=user,
        today=TODAY,
        data={
            "date": on,
            "account": account.pk,
            "total": 100,
            "shop_money": 0,
            "shop_money_line": 0,
            **changes,
        },
    )


def test_upload_form_uppercase_pdf_accepted(main_user):
    form = _upload_form(main_user, AccountFactory(), pdf_name="lydrastis.PDF")

    assert form.is_valid(), form.errors


_both_forms = pytest.mark.parametrize(
    "build", [_upload_form, _review_form], ids=["upload", "review"]
)


@_both_forms
def test_a_form_refuses_another_journals_account(main_user, second_user, build):
    form = build(main_user, AccountFactory(journal=second_user.journal))

    assert form.errors == {"account": [INVALID_CHOICE]}


@_both_forms
@pytest.mark.parametrize(
    "on, errors, beside",
    [
        pytest.param("1998-06-01", {}, [("", "Iki 1998")], id="open_on_its_date"),
        pytest.param(
            "1999-06-01",
            {"date": [account_closed("Kasa", 1998)]},
            [],
            id="closed_on_its_date",
        ),
    ],
)
def test_a_form_keeps_an_account_closed_before_the_selected_year(
    main_user, build, on, errors, beside
):
    main_user.year = 1999
    for year in (1997, 1998):
        AccountFactory(title=f"Iki {year}", closed=year)

    form = build(main_user, AccountFactory(title="Kasa", closed=1998), on)

    assert form.errors == errors
    chosen = [option[1:] for option in OPTIONS.findall(str(form["account"]))]
    assert chosen == [("", PICK), *beside, (" selected", "Kasa")]


@_both_forms
@pytest.mark.parametrize(
    "closed, on, errors",
    [
        pytest.param(1999, "1999-12-31", {}, id="closing_year"),
        pytest.param(
            1999,
            "2000-01-01",
            {"date": [account_closed("Kasa", 1999)]},
            id="after_closing_year",
        ),
        pytest.param(None, "2001-12-31", {}, id="latest_year"),
        pytest.param(
            None,
            "2002-01-01",
            {"date": ["Metai negali būti vėlesni nei 2001"]},
            id="after_latest_year",
        ),
        pytest.param(
            1999,
            "2002-01-01",
            {"date": ["Metai negali būti vėlesni nei 2001"]},
            id="after_both",
        ),
    ],
)
def test_a_form_takes_a_date_up_to_its_last_year(main_user, build, closed, on, errors):
    main_user.year = 1999

    form = build(main_user, AccountFactory(title="Kasa", closed=closed), on)

    assert form.errors == errors


@pytest.mark.parametrize(
    "field, cents, errors",
    [
        pytest.param("total", 1000000000, {}, id="total_at_the_top"),
        pytest.param(
            "total", 1000000001, {"total": [at_most(1000000000)]}, id="total_too_large"
        ),
        pytest.param("total", -1000000000, {}, id="total_at_the_bottom"),
        pytest.param(
            "total", -1000000001, {"total": [at_least(-1000000000)]}, id="total_too_low"
        ),
        pytest.param("shop_money", 1000000000, {}, id="shop_money_at_the_top"),
        pytest.param(
            "shop_money",
            1000000001,
            {"shop_money": [at_most(1000000000)]},
            id="shop_money_too_large",
        ),
    ],
)
def test_review_receipt_form_bounds_its_hidden_money(main_user, field, cents, errors):
    form = _review_form(main_user, AccountFactory(), **{field: cents})

    assert form.errors == errors


@pytest.mark.parametrize(
    "shop_money, shop_money_line",
    [
        pytest.param(6, 1, id="most_expensive_line"),
        pytest.param(0, 0, id="no_shop_money"),
        pytest.param(-6, 0, id="below_zero"),
    ],
)
def test_review_receipt_form_initial_from_a_receipt(shop_money, shop_money_line):
    a = AccountFactory()
    receipt = Receipt(
        lines=(
            ReceiptLine(title="A", amount=1, price=100, is_deposit=False),
            ReceiptLine(title="B", amount=1, price=300, is_deposit=False),
            ReceiptLine(title="C", amount=1, price=300, is_deposit=False),
        ),
        total=594,
        shop_money=shop_money,
    )

    initial = ReviewReceiptForm.initial_from(receipt, date(1999, 1, 1), a)

    assert initial == {
        "date": date(1999, 1, 1),
        "account": a,
        "total": 594,
        "shop_money": shop_money,
        "shop_money_line": shop_money_line,
    }


def test_line_form_names_offered_for_import_year(main_user):
    t = ExpenseTypeFactory()
    ExpenseNameFactory(title="N-2005", parent=t, valid_for=2005)
    ExpenseNameFactory(title="N-1999", parent=t, valid_for=1999)

    form = ReviewLineForm(user=main_user, year=2005, initial={"expense_type": t.pk})

    offered = re.findall(
        r'<option value="\d+">([^<]+)</option>', str(form["expense_name"])
    )
    assert offered == ["N-2005"]


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        (
            {
                "title": "",
                "amount": "",
                "price": "abc",
                "expense_type": "",
                "expense_name": "",
                "keyword": "",
                "skip": "on",
            },
            {},
        ),
        ({"keyword": "jog"}, {}),
        ({"title": "a" * 100, "keyword": "a" * 100}, {}),
        ({"price": "10000000"}, {}),
        ({"amount": "2147483647"}, {}),
        (
            {"title": ""},
            {
                "title": [REQUIRED],
                "keyword": ["Raktažodis turi būti prekės pavadinime."],
            },
        ),
        (
            dict.fromkeys(REQUIRED_FIELDS, ""),
            dict.fromkeys(REQUIRED_FIELDS, [REQUIRED]),
        ),
        (
            {"expense_type": ""},
            {"expense_type": [REQUIRED], "expense_name": [INVALID_CHOICE]},
        ),
        ({"price": "0"}, {"price": ["Kaina turi būti didesnė už nulį."]}),
        ({"amount": "0"}, {"amount": ["Kiekis turi būti didesnis už nulį."]}),
        ({"keyword": "jo"}, {"keyword": ["Raktažodis turi būti bent 3 simbolių."]}),
        ({"title": "a" * 101, "keyword": "a" * 101}, {"keyword": [too_long(100, 101)]}),
        # normalised, each letter is two
        (
            {"title": "ß" * 51, "keyword": "ß" * 51},
            {"keyword": [too_long(100, 102)]},
        ),
        ({"price": "10000000,01"}, {"price": [MONEY_TOO_LARGE]}),
        ({"amount": "2147483648"}, {"amount": [at_most(2147483647)]}),
        (
            {"title": "Bananai", "keyword": "obuoliai"},
            {"keyword": ["Raktažodis turi būti prekės pavadinime."]},
        ),
    ],
    ids=[
        "skipped_row_blank",
        "shortest_keyword",
        "longest_keyword",
        "largest_price",
        "largest_amount",
        "title",
        "line_blank",
        "expense_type",
        "price_of_zero",
        "amount_of_zero",
        "keyword_too_short",
        "keyword_too_long",
        "keyword_too_long_once_normalised",
        "price_past_the_limit",
        "amount_past_the_column",
        "keyword_not_in_title",
    ],
)
def test_line_form_refuses_only_a_wrong_value(main_user, changes, errors):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")

    data = line_data(expense_type=t.pk, expense_name=n.pk, keyword="jogurt")

    form = ReviewLineForm(user=main_user, year=1999, data=data | changes)

    assert form.errors == errors


def test_line_form_keyword_stored_normalised(main_user):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")

    data = line_data(
        title="Naturalus Jogurtas VILVI",
        expense_type=t.pk,
        expense_name=n.pk,
        keyword="  Jogurt ",
    )

    form = ReviewLineForm(user=main_user, year=1999, data=data)

    assert form.is_valid(), form.errors
    assert form.cleaned_data["keyword"] == "jogurt"


def test_line_form_refuses_a_name_of_another_type(main_user):
    t1 = ExpenseTypeFactory(title="T1")
    n = ExpenseNameFactory(title="N", parent=ExpenseTypeFactory(title="T2"))

    data = line_data(expense_type=t1.pk, expense_name=n.pk, keyword="jogurt")

    form = ReviewLineForm(user=main_user, year=1999, data=data)

    assert form.errors == {"expense_name": [INVALID_CHOICE]}


def _formset(data, main_user, shop_money=0, shop_money_line=0):
    return ReviewFormSet(
        data=data,
        shop_money=shop_money,
        shop_money_line=shop_money_line,
        form_kwargs={"user": main_user, "year": 1999},
    )


_KEYWORD_TWICE = {
    "keyword": ["Tas pats raktažodis naudojamas skirtingiems išlaidų pavadinimams."]
}


@pytest.mark.parametrize(
    "second_name, price, errors, receipt_errors",
    [
        pytest.param("N2", "5", [_KEYWORD_TWICE] * 2, [], id="two_names"),
        pytest.param("N1", "5", [{}, {}], [], id="one_name"),
        pytest.param(
            "N2",
            "10000000",
            [_KEYWORD_TWICE] * 2,
            [RECEIPT_TOO_LARGE],
            id="two_names_past_the_limit",
        ),
    ],
)
def test_formset_a_keyword_goes_to_one_name(
    main_user, second_name, price, errors, receipt_errors
):
    t = ExpenseTypeFactory()
    n1 = ExpenseNameFactory(title="N1", parent=t)
    # the factory returns n1 itself when the titles match
    n2 = ExpenseNameFactory(title=second_name, parent=t)

    data = management_data(2)
    data |= row_data(0, expense_type=t.pk, expense_name=n1.pk, keyword="jogurt")
    data |= row_data(
        1, expense_type=t.pk, expense_name=n2.pk, keyword="jogurt", price=price
    )

    formset = _formset(data, main_user)

    assert (formset.errors, formset.non_form_errors()) == (errors, receipt_errors)


def test_formset_shop_money_line_before_the_first_is_refused(main_user):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")

    data = management_data(1)
    data |= row_data(0, expense_type=t.pk, expense_name=n.pk, keyword="jogurt")

    formset = _formset(data, main_user, shop_money=1, shop_money_line=-1)

    assert not formset.is_valid()
    msg = "Parduotuvės pinigų eilutės šiame čekyje nėra."
    assert formset.non_form_errors() == [msg]


def test_formset_reads_no_shop_money_line_without_shop_money(main_user):
    data = management_data(1) | row_data(0, skip="on")

    formset = _formset(data, main_user, shop_money=0, shop_money_line=1)

    assert formset.is_valid(), formset.non_form_errors()


@pytest.mark.parametrize(
    "second, errors",
    [
        pytest.param({"price": "0,01", "amount": "1"}, [], id="at_both_limits"),
        pytest.param(
            {"price": "0,02", "amount": "1"}, [RECEIPT_TOO_LARGE], id="sum_past"
        ),
        pytest.param(
            {"price": "0,01", "amount": "2"}, [RECEIPT_TOO_MANY], id="quantity_past"
        ),
        pytest.param(
            {"price": "0,02", "amount": "2"},
            [RECEIPT_TOO_LARGE, RECEIPT_TOO_MANY],
            id="both_past",
        ),
        pytest.param(
            {"price": "0,02", "amount": "2", "skip": "on"}, [], id="skipped_line"
        ),
        # a Deposit line adds its price, never its amount
        pytest.param(
            {"price": "0,02", "amount": "2", "is_deposit": "on"},
            [RECEIPT_TOO_LARGE],
            id="deposit_line",
        ),
    ],
)
def test_formset_limits_what_the_lines_add_up_to(main_user, second, errors):
    t = ExpenseTypeFactory()
    n1 = ExpenseNameFactory(title="N1", parent=t)
    n2 = ExpenseNameFactory(title="N2", parent=t)
    first = {"price": "9999999,99", "amount": "2147483646", "keyword": "jogurt"}

    data = management_data(2)
    data |= row_data(0, expense_type=t.pk, expense_name=n1.pk, **first)
    data |= row_data(
        1, expense_type=t.pk, expense_name=n2.pk, keyword="vilvi", **second
    )

    # Shop money is not taken off the sum first
    formset = _formset(data, main_user, shop_money=1)

    assert (formset.errors, formset.non_form_errors()) == ([{}, {}], errors)


def test_formset_lines_total_sums_the_prices_typed(main_user):
    data = management_data(3)
    data |= row_data(0, price="5,00") | row_data(1, price="3,00")
    # a price left blank counts as nought
    data |= row_data(2, title="", amount="", price="")

    formset = _formset(data, main_user)

    # a row's price is read once the formset is validated
    assert not formset.is_valid()
    assert formset.lines_total() == 800


_PRICE_GONE = "Parduotuvės pinigai šią kainą padarytų nulinę arba neigiamą."


@pytest.mark.parametrize(
    "shop_money, errors",
    [
        pytest.param(99, {}, id="one_cent_left"),
        pytest.param(100, {"price": [_PRICE_GONE]}, id="zero"),
        pytest.param(150, {"price": [_PRICE_GONE]}, id="below"),
    ],
)
def test_formset_shop_money_leaves_a_price_above_zero(main_user, shop_money, errors):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")

    data = management_data(1)
    data |= row_data(
        0,
        price="1,00",
        expense_type=t.pk,
        expense_name=n.pk,
        keyword="jogurt",
    )

    formset = _formset(data, main_user, shop_money=shop_money, shop_money_line=0)

    assert formset.errors == [errors]


@pytest.mark.parametrize(
    "shop_money_line, carries",
    [(0, (True, False)), (2, (False, True))],
    ids=["first_line", "line_after_a_skipped_one"],
)
def test_formset_reviewed_lines(main_user, shop_money_line, carries):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")
    named = {"expense_type": t.pk, "expense_name": n.pk}

    data = management_data(3)
    data |= row_data(
        0,
        title="Užstatas",
        amount="4",
        price="2,00",
        keyword="užstat",
        is_deposit="on",
        **named,
    )
    # a skipped row's keyword conflicts with none
    data |= row_data(1, skip="on", keyword="jogurt")
    data |= row_data(
        2,
        title="Graikiškas jogurtas",
        amount="3",
        price="7,00",
        keyword="jogurt",
        **named,
    )

    formset = _formset(data, main_user, shop_money=100, shop_money_line=shop_money_line)

    assert formset.is_valid(), formset.errors
    assert formset.reviewed_lines() == (
        ReviewedLine(
            line=ReceiptLine(title="Užstatas", amount=4, price=200, is_deposit=True),
            expense_name=n,
            keyword="užstat",
            carries_shop_money=carries[0],
        ),
        ReviewedLine(
            line=ReceiptLine(
                title="Graikiškas jogurtas", amount=3, price=700, is_deposit=False
            ),
            expense_name=n,
            keyword="jogurt",
            carries_shop_money=carries[1],
        ),
    )


def test_formset_initial_from_prefills_a_matched_row_alone(main_user):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(title="Pieno produktai", parent=t)
    ExpenseKeywordFactory(journal=main_user.journal, keyword="jogurt", expense_name=n)

    receipt = Receipt(
        lines=(
            ReceiptLine(
                title="Naturalus jogurtas VILVI", amount=1, price=100, is_deposit=False
            ),
            ReceiptLine(title="Užstatas", amount=6, price=250, is_deposit=True),
        ),
        total=350,
    )
    keywords = ExpenseKeywordModelService(main_user).year(1999)

    initial = ReviewFormSet.initial_from(receipt, keywords)

    assert initial == [
        {
            "title": "Naturalus jogurtas VILVI",
            "amount": 1,
            "price": 1.0,
            "is_deposit": False,
            "expense_type": t,
            "expense_name": n,
            "keyword": "jogurt",
        },
        {"title": "Užstatas", "amount": 6, "price": 2.5, "is_deposit": True},
    ]
