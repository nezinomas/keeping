import re
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...core.tests.utils import ACCOUNT_CLOSED, INVALID_CHOICE, REQUIRED, too_long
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
from .import_posts import line_data, management_data, row_data

pytestmark = pytest.mark.django_db

TODAY = date(2000, 1, 1)


def _pdf(name="lydrastis.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4", content_type="application/pdf")


def test_upload_form_uppercase_pdf_accepted(main_user):
    a = AccountFactory()
    f = SimpleUploadedFile("lydrastis.PDF", b"%PDF-1.4", content_type="application/pdf")

    form = ReceiptUploadForm(
        user=main_user,
        today=TODAY,
        data={"date": "1999-01-01", "account": a.pk},
        files={"pdf": f},
    )

    assert form.is_valid(), form.errors


def test_upload_form_date_initial(main_user):
    main_user.year = 2005

    form = ReceiptUploadForm(user=main_user, today=date(1974, 3, 4)).as_p()

    assert '<input type="text" name="date" value="2005-03-04"' in form


def test_upload_form_account_initial_first(main_user, second_user):
    AccountFactory(title="A1", journal=second_user.journal)
    AccountFactory(title="A3")
    a2 = AccountFactory(title="A2")

    form = ReceiptUploadForm(user=main_user, today=TODAY).as_p()

    assert f'<option value="{a2.pk}" selected>{a2}</option>' in form


def _upload_form(user, account, on="1999-01-01"):
    return ReceiptUploadForm(
        user=user,
        today=TODAY,
        data={"date": on, "account": account.pk},
        files={"pdf": _pdf()},
    )


def _review_form(user, account, on="1999-01-01"):
    return ReviewReceiptForm(
        user=user,
        today=TODAY,
        data={
            "date": on,
            "account": account.pk,
            "total": 100,
            "shop_money": 0,
            "shop_money_line": 0,
        },
    )


_both_forms = pytest.mark.parametrize(
    "build", [_upload_form, _review_form], ids=["upload", "review"]
)


@_both_forms
def test_a_form_refuses_another_journals_account(main_user, second_user, build):
    form = build(main_user, AccountFactory(journal=second_user.journal))

    assert form.errors == {"account": [INVALID_CHOICE]}


@_both_forms
def test_a_form_refuses_an_account_closed_before_the_selected_year(main_user, build):
    main_user.year = 1999

    # open on the receipt's date, so the selected year alone refuses it
    form = build(main_user, AccountFactory(closed=1998), "1998-06-01")

    assert form.errors == {"account": [INVALID_CHOICE]}


@_both_forms
@pytest.mark.parametrize(
    "closed, on, errors",
    [
        pytest.param(1999, "1999-12-31", {}, id="closing_year"),
        pytest.param(
            1999, "2000-01-01", {"date": [ACCOUNT_CLOSED]}, id="after_closing_year"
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
            {"date": ["Metai negali būti vėlesni nei 2001", ACCOUNT_CLOSED]},
            id="after_both",
        ),
    ],
)
def test_a_form_takes_a_date_up_to_its_last_year(main_user, build, closed, on, errors):
    main_user.year = 1999

    form = build(main_user, AccountFactory(closed=closed), on)

    assert form.errors == errors


def test_review_receipt_form_initial_from_most_expensive_line():
    a = AccountFactory()
    receipt = Receipt(
        lines=(
            ReceiptLine(title="A", amount=1, price=100, is_deposit=False),
            ReceiptLine(title="B", amount=1, price=300, is_deposit=False),
            ReceiptLine(title="C", amount=1, price=300, is_deposit=False),
        ),
        total=594,
        shop_money=6,
    )

    initial = ReviewReceiptForm.initial_from(receipt, date(1999, 1, 1), a)

    assert initial == {
        "date": date(1999, 1, 1),
        "account": a,
        "total": 594,
        "shop_money": 6,
        "shop_money_line": 1,
    }


def test_review_receipt_form_initial_from_no_shop_money():
    a = AccountFactory()
    receipt = Receipt(
        lines=(
            ReceiptLine(title="A", amount=1, price=100, is_deposit=False),
            ReceiptLine(title="B", amount=1, price=500, is_deposit=False),
        ),
        total=600,
    )

    initial = ReviewReceiptForm.initial_from(receipt, date(1999, 1, 1), a)

    assert initial["shop_money_line"] == 0


def test_line_form_hx_get_carries_prefix_and_year(main_user):
    form = ReviewLineForm(user=main_user, year=2005, prefix="form-3")
    rendered = form.as_p()

    url = reverse("expenses:load_expense_name")
    assert f'hx-get="{url}?prefix=form-3&amp;year=2005"' in rendered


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
    ("missing", "errors"),
    [
        (
            "title",
            {
                "title": [REQUIRED],
                "keyword": ["Raktažodis turi būti prekės pavadinime."],
            },
        ),
        ("amount", {"amount": [REQUIRED]}),
        ("price", {"price": [REQUIRED]}),
        (
            "expense_type",
            {"expense_type": [REQUIRED], "expense_name": [INVALID_CHOICE]},
        ),
        ("expense_name", {"expense_name": [REQUIRED]}),
        ("keyword", {"keyword": [REQUIRED]}),
    ],
    ids=["title", "amount", "price", "expense_type", "expense_name", "keyword"],
)
def test_line_form_required_field_on_non_skipped_row(main_user, missing, errors):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")

    data = line_data(
        expense_type=t.pk,
        expense_name=n.pk,
        keyword="jogurt",
    )
    data[missing] = ""

    form = ReviewLineForm(user=main_user, year=1999, data=data)

    assert form.errors == errors


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({"price": "0"}, {"price": ["Kaina turi būti didesnė už nulį."]}),
        ({"amount": "0"}, {"amount": ["Kiekis turi būti didesnis už nulį."]}),
        ({"keyword": "jo"}, {"keyword": ["Raktažodis turi būti bent 3 simbolių."]}),
        (
            {"title": "a" * 101, "keyword": "a" * 101},
            {"keyword": [too_long(100, 101)]},
        ),
        (
            {"title": "Bananai", "keyword": "obuoliai"},
            {"keyword": ["Raktažodis turi būti prekės pavadinime."]},
        ),
    ],
    ids=[
        "price_of_zero",
        "amount_of_zero",
        "keyword_too_short",
        "keyword_too_long",
        "keyword_not_in_title",
    ],
)
def test_line_form_refuses_a_value(main_user, changes, errors):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")

    data = line_data(expense_type=t.pk, expense_name=n.pk, keyword="jogurt")

    form = ReviewLineForm(user=main_user, year=1999, data=data | changes)

    assert form.errors == errors


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(
            {
                "title": "",
                "amount": "",
                "price": "abc",
                "expense_type": "",
                "expense_name": "",
                "keyword": "",
                "skip": "on",
            },
            id="skipped_row_blank",
        ),
        pytest.param({"keyword": "jog"}, id="shortest_keyword"),
        pytest.param({"title": "a" * 100, "keyword": "a" * 100}, id="longest_keyword"),
    ],
)
def test_line_form_accepts(main_user, changes):
    t = ExpenseTypeFactory()
    n = ExpenseNameFactory(parent=t, title="Pieno produktai")
    data = line_data(expense_type=t.pk, expense_name=n.pk, keyword="jogurt")

    form = ReviewLineForm(user=main_user, year=1999, data=data | changes)

    assert form.is_valid(), form.errors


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


@pytest.mark.parametrize(
    ("parent_title", "valid_for"),
    [("T2", None), ("T1", 2005)],
    ids=["name_of_another_type", "name_valid_only_in_2005"],
)
def test_line_form_refuses_a_name_its_type_and_year_lack(
    main_user, parent_title, valid_for
):
    t1 = ExpenseTypeFactory(title="T1")
    parent = ExpenseTypeFactory(title=parent_title)
    n = ExpenseNameFactory(title="N", parent=parent, valid_for=valid_for)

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


def test_formset_duplicate_keyword_different_names_errors_both(main_user):
    t = ExpenseTypeFactory()
    n1 = ExpenseNameFactory(title="N1", parent=t)
    n2 = ExpenseNameFactory(title="N2", parent=t)

    data = management_data(2)
    data |= row_data(0, expense_type=t.pk, expense_name=n1.pk, keyword="jogurt")
    data |= row_data(1, expense_type=t.pk, expense_name=n2.pk, keyword="jogurt")

    formset = _formset(data, main_user)

    msg = "Tas pats raktažodis naudojamas skirtingiems išlaidų pavadinimams."
    assert formset.errors == [{"keyword": [msg]}, {"keyword": [msg]}]


def test_formset_same_keyword_same_name_valid(main_user):
    t = ExpenseTypeFactory()
    n1 = ExpenseNameFactory(title="N1", parent=t)

    data = management_data(2)
    data |= row_data(0, expense_type=t.pk, expense_name=n1.pk, keyword="jogurt")
    data |= row_data(1, expense_type=t.pk, expense_name=n1.pk, keyword="jogurt")

    formset = _formset(data, main_user)

    assert formset.is_valid(), formset.errors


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
        0, title="Užstatas", price="2,00", keyword="užstat", is_deposit="on", **named
    )
    # a skipped row's keyword conflicts with none
    data |= row_data(1, skip="on", keyword="jogurt")
    data |= row_data(2, amount="3", price="5,00", keyword="jogurt", **named)

    formset = _formset(data, main_user, shop_money=100, shop_money_line=shop_money_line)

    assert formset.is_valid(), formset.errors
    assert formset.reviewed_lines() == (
        ReviewedLine(
            line=ReceiptLine(title="Užstatas", amount=1, price=200, is_deposit=True),
            expense_name=n,
            keyword="užstat",
            carries_shop_money=carries[0],
        ),
        ReviewedLine(
            line=ReceiptLine(
                title="Naturalus jogurtas VILVI", amount=3, price=500, is_deposit=False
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
            ReceiptLine(title="Nezinoma preke", amount=1, price=200, is_deposit=False),
        ),
        total=300,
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
        {"title": "Nezinoma preke", "amount": 1, "price": 2.0, "is_deposit": False},
    ]


def test_formset_initial_from_copies_the_receipt_line():
    receipt = Receipt(
        lines=(ReceiptLine(title="Užstatas", amount=6, price=250, is_deposit=True),),
        total=250,
    )

    initial = ReviewFormSet.initial_from(receipt, [])

    assert initial == [
        {"title": "Užstatas", "amount": 6, "price": 2.5, "is_deposit": True}
    ]
