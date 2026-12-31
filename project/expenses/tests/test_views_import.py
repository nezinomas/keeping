import re
from datetime import date

import pytest
import time_machine
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...core.lib.money_cells import NOTHING
from ...core.tests.utils import (
    INVALID_CHOICE,
    ONE_BAR,
    ONE_BUNDLE,
    RECEIPT_TOO_LARGE,
    REQUIRED,
    account_closed,
    at_least,
    bar_parts,
    bundles,
    count_queries,
    field_errors,
    flat_figure_cells,
    hook,
    quick_add_pills,
)
from ..forms_import import ReviewFormSet, ReviewReceiptForm
from ..models import Expense, ExpenseKeyword
from ..views.expenses_import import REVIEW_TEMPLATE, _review_context
from .factories import ExpenseKeywordFactory, ExpenseNameFactory, ExpenseTypeFactory
from .import_posts import REQUIRED_FIELDS, management_data, row_data
from .receipts.pdfs import (
    FIXTURES,
    maxima_pdf,
    no_lines_pdf,
    table_pdf,
    unknown_shop_pdf,
)

pytestmark = pytest.mark.django_db

UPLOAD_DATE = date(1999, 1, 5)
REVIEW_DATE = date(2026, 9, 18)


def _upload(name, content, content_type="application/pdf"):
    return SimpleUploadedFile(name, content, content_type=content_type)


def _upload_data(account, pdf, on):
    return {"date": on.isoformat(), "account": account.pk, "pdf": pdf}


def _post_upload(client, account, pdf, on=UPLOAD_DATE):
    return client.post(reverse("expenses:import"), data=_upload_data(account, pdf, on))


def _receipt_data(account, on, **overrides):
    data = {
        "date": on.isoformat(),
        "account": account.pk,
        "total": "500",
        "shop_money": "0",
        "shop_money_line": "0",
    }
    data.update(overrides)
    return data


def _save_data(rows, account, on=UPLOAD_DATE, **receipt_overrides):
    data = management_data(len(rows))
    for index, row in enumerate(rows):
        data |= row_data(index, **row)
    data |= _receipt_data(account, on, **receipt_overrides)
    return data


def _receipt(lines=(("A", 500),), total=500, shop_money=0):
    return {"lines": lines, "total": total, "shop_money": shop_money}


def _shop_money_receipt():
    return _receipt(lines=(("A", 500), ("B", 100)), total=500, shop_money=100)


def _n_line_receipt(n):
    lines = tuple((f"Product {i}", 100 + i) for i in range(n))
    return _receipt(lines=lines, total=sum(price for _, price in lines))


def _post_review(client, account, receipt, tmp_path, on=UPLOAD_DATE):
    path = maxima_pdf(tmp_path / f"{len(receipt['lines'])}.pdf", **receipt)
    response = _post_upload(
        client, account, _upload("maxima.pdf", path.read_bytes()), on
    )
    return response.content.decode()


@pytest.fixture
def account():
    return AccountFactory()


@pytest.fixture
def foreign_account(second_user):
    # the factory gets or creates an account by title alone
    return AccountFactory(title="Foreign account", journal=second_user.journal)


@pytest.fixture
def pieno():
    return ExpenseNameFactory(title="Pieno produktai", parent=ExpenseTypeFactory())


def _jogurt_row(name, **overrides):
    return {
        "title": "Naturalus jogurtas VILVI",
        "price": "5,00",
        "expense_type": name.parent.pk,
        "expense_name": name.pk,
        "keyword": "jogurt",
    } | overrides


def _post_save(client, rows, account, on=UPLOAD_DATE, **receipt_overrides):
    return client.post(
        reverse("expenses:import_save"),
        data=_save_data(rows, account, on, **receipt_overrides),
    )


def _hook(tag, name):
    """An element of `tag` carrying the class `name` among its classes."""
    return rf"<{tag}\b[^>]*{hook(name)}"


# a field's feedback refusing a choice the field does not offer
_REFUSED_CHOICE = (
    _hook("div", "invalid-feedback") + r"[^>]*>" + re.escape(INVALID_CHOICE)
)


@pytest.mark.parametrize(
    "element",
    [
        pytest.param(_hook("div", "paper-skin"), id="skin"),
        pytest.param(
            _hook("div", "import-upload")
            + r">\s*<div>\s*"
            + _hook("div", "field")
            + r">\s*"
            + _hook("div", "file-input")
            + r"(?s:(?:(?!</div>).)*)</div>\s*<label\b",
            id="labelled_fields",
        ),
        pytest.param(
            r'<input type="file" name="pdf"[^>]*' + hook("visually-hidden"),
            id="file_input",
        ),
        # `id_date` is a modal form's, opened over the page
        pytest.param(
            rf'(?s)<label {hook("form-label")} for="id_receipt_pdf">.*'
            r'<input type="text" name="date"[^>]*\sid="id_receipt_date".*'
            rf'<label {hook("form-label")} for="id_receipt_date">.*'
            r'<select name="account"[^>]*\sid="id_receipt_account".*'
            rf'<label {hook("form-label")} for="id_receipt_account">',
            id="ids_of_its_own",
        ),
        pytest.param(
            _hook("span", "file-input__button")
            + r"[^>]*>Pasirinkti failą</span>\s*"
            + _hook("span", "file-input__name")
            + r'[^>]*data-empty="Failas nepasirinktas"',
            id="file_button",
        ),
    ],
)
def test_import_page_draws_its_elements(client_logged, element):
    text = client_logged.get(reverse("expenses:import")).content.decode()

    assert re.search(element, text)


def test_the_import_page_links_the_one_bundle(client_logged):
    content = client_logged.get(reverse("expenses:import")).content.decode()

    assert bundles(content) == ONE_BUNDLE


# a bar inside `#import` would go with its every swap
def test_the_import_page_draws_one_bar_with_no_pill(client_logged):
    content = client_logged.get(reverse("expenses:import")).content.decode()

    assert (bar_parts(content), quick_add_pills(content)) == (ONE_BAR, [])


# the picker's script comes in the swapped form, so every swap initialises it again:
# a refused upload answers with that form alone
def test_the_upload_forms_date_is_a_picker(client_logged, account, tmp_path):
    response = _post_upload(client_logged, account, _non_pdf(tmp_path))
    upload = response.content.decode()

    assert (
        re.findall(
            rf'<input type="text" name="(\w+)"[^>]*{hook("date-picker")}', upload
        ),
        re.findall(r'<script\b[^>]*src="[^"]*/(date-picker\.js)"', upload),
    ) == (["date"], ["date-picker.js"])


def _non_pdf(tmp_path):
    return _upload("lydrastis.txt", b"x", "text/plain")


def _unrecognised_pdf(tmp_path):
    return _upload("unknown.pdf", unknown_shop_pdf(tmp_path).read_bytes())


def _receipt_with_no_lines(tmp_path):
    return _upload("empty.pdf", no_lines_pdf(tmp_path).read_bytes())


@pytest.mark.parametrize(
    "make_file, message",
    [
        pytest.param(_non_pdf, "Galima importuoti tik PDF failus.", id="non_pdf"),
        pytest.param(
            _unrecognised_pdf,
            "Šis PDF nėra palaikomos parduotuvės čekis.",
            id="unrecognised_pdf",
        ),
        pytest.param(
            _receipt_with_no_lines, "Čekio nepavyko nuskaityti.", id="no_lines"
        ),
    ],
)
def test_import_post_unreadable_file_error(
    client_logged, account, tmp_path, make_file, message
):
    response = _post_upload(client_logged, account, make_file(tmp_path))

    text = response.content.decode()
    assert response.status_code == 200
    assert re.search(
        _hook("div", "file-input")
        + r"[^>]*>(?:(?!</div>).)*</div>\s*<label\b[^>]*>(?:(?!</label>).)*</label>"
        + r"\s*</div>\s*"
        + _hook("div", "invalid-feedback")
        + rf"[^>]*>{message}</div>",
        text,
        re.DOTALL,
    )
    assert not re.search(r'<input[^>]*name="form-0-title"', text)


def _barbora(tmp_path):
    return _upload("barbora.pdf", (FIXTURES / "barbora.pdf").read_bytes())


# a refusal is drawn in the form's own place, so an open Review stays
@pytest.mark.parametrize(
    "make_file, swap",
    [
        pytest.param(lambda _: "", ("#upload", "outerHTML"), id="no_file"),
        pytest.param(_non_pdf, ("#upload", "outerHTML"), id="non_pdf"),
        pytest.param(_unrecognised_pdf, ("#upload", "outerHTML"), id="unrecognised"),
        pytest.param(_receipt_with_no_lines, ("#upload", "outerHTML"), id="no_lines"),
        pytest.param(_barbora, ("", ""), id="read"),
    ],
)
def test_import_post_aims_a_refusal_at_the_upload_form(
    client_logged, account, tmp_path, make_file, swap
):
    response = _post_upload(client_logged, account, make_file(tmp_path))

    assert (
        response.headers.get("HX-Retarget", ""),
        response.headers.get("HX-Reswap", ""),
    ) == swap


# the page's submit buttons, each with the roles its classes name
def test_import_post_fills_the_reviews_save_alone(client_logged, account, tmp_path):
    text = _post_review(client_logged, account, _receipt(), tmp_path)

    buttons = re.findall(r'<button type="submit"([^>]*)>([^<]*)<', text)
    roles = {"button-primary", "glyph-check"}
    assert [(label, roles & set(_classes(attrs))) for attrs, label in buttons] == [
        ("Nuskaityti", set()),
        ("Išsaugoti", roles),
    ]


def test_import_post_dated_after_the_account_closed_draws_no_review(
    main_user, client_logged, tmp_path
):
    main_user.year = 1999
    main_user.save()
    account = AccountFactory(title="Kasa", closed=1999)

    text = _post_review(client_logged, account, _receipt(), tmp_path, date(2000, 1, 5))

    assert field_errors(text) == [("date", account_closed("Kasa", 1999))]
    assert not re.search(r'<input[^>]*name="form-0-title"', text)


def test_import_post_draws_a_lines_amount(client_logged, account, tmp_path):
    path = table_pdf(
        tmp_path / "barbora.pdf",
        text_above='UAB "Barbora"',
        header=("Prekės pavadinimas", "Surinktas kiekis", "Suma su nuolaida"),
        rows=[("Jogurtas", "6 vnt.", "€1,20"), ("Bendra suma", "", "€1,20")],
    )

    response = _post_upload(
        client_logged, account, _upload("barbora.pdf", path.read_bytes())
    )

    assert 'name="form-0-amount" value="6"' in response.content.decode()


def test_import_post_jogurt_keyword_prefills_row(
    main_user, client_logged, account, tmp_path
):
    # a name of the receipt's year, not the user's 1999
    pieno = ExpenseNameFactory(
        title="Pieno produktai", parent=ExpenseTypeFactory(), valid_for=2026
    )
    ExpenseKeywordFactory(
        journal=main_user.journal, keyword="jogurt", expense_name=pieno
    )

    receipt = _receipt(lines=(("Bananai", 200), ("Jogurtas VILVI", 300)))

    text = _post_review(client_logged, account, receipt, tmp_path, REVIEW_DATE)

    expense_type = _select(text, "form-1-expense_type")
    expense_name = _select(text, "form-1-expense_name")
    assert _is_selected(expense_type, pieno.parent.pk)
    assert _is_selected(expense_name, pieno.pk)
    assert 'name="form-1-keyword" value="jogurt"' in text


def test_import_post_marks_a_deposit_line(client_logged, account, tmp_path):
    receipt = _receipt(lines=(("A", 500), ("Skardinė UŽSTATAS", 10)), total=510)

    text = _post_review(client_logged, account, receipt, tmp_path)

    assert re.findall(
        r'<input type="hidden" name="form-(\d)-is_deposit" value="(\w+)"', text
    ) == [("0", "False"), ("1", "True")]


# a line's controls, in the row's order; the management form's names have no line
_LINE_CONTROL = re.compile(
    r'<(?:input|select)\b(?=[^>]*\bname="(?:form-\d-|shop_money_line"))'
    r'(?![^>]*type="hidden")[^>]*>'
)


def test_import_post_names_each_control_by_its_column(client_logged, account, tmp_path):
    receipt = _receipt(total=400, shop_money=100)

    text = _post_review(client_logged, account, receipt, tmp_path)

    assert re.findall(
        r'aria-label="([^"]*)"', "".join(_LINE_CONTROL.findall(text))
    ) == [
        "Praleisti",
        "Prekė",
        "Kiekis",
        "Kaina",
        "Tipas",
        "Pavadinimas",
        "Raktažodis",
        "Parduotuvės pinigai",
    ]


def test_import_save_refused_marks_its_invalid_controls_alone(
    client_logged, account, pieno
):
    rows = [_jogurt_row(pieno), _jogurt_row(pieno, amount="", price=""), _BLANK_LINE]

    text = _post_save(client_logged, rows, account).content.decode()

    marked = [tag for tag in _LINE_CONTROL.findall(text) if "is-invalid" in tag]
    assert re.findall(r'\bname="([^"]*)"', "".join(marked)) == [
        "form-1-amount",
        "form-1-price",
        "form-2-title",
        "form-2-amount",
        "form-2-price",
        "form-2-expense_type",
        "form-2-expense_name",
        "form-2-keyword",
    ]


def test_import_post_unmatched_row_blank_option_selected(
    client_logged, account, tmp_path
):
    text = _post_review(client_logged, account, _receipt(total=500), tmp_path)

    assert _is_selected(_select(text, "form-0-expense_type"), "")
    assert _is_selected(_select(text, "form-0-expense_name"), "")


def _section(text, tag):
    match = re.search(rf"<{tag}>.*?</{tag}>", text, re.DOTALL)
    assert match, f"no <{tag}> in the response"
    return match.group(0)


def _select(text, name):
    match = re.search(rf'<select name="{name}".*?</select>', text, re.DOTALL)
    assert match, f"no select {name} in the response"
    return match.group(0)


def _is_selected(select, pk):
    return re.search(rf'<option value="{pk}"[^>]*\sselected\b', select) is not None


RADIO = r'<input\b(?=[^>]*name="shop_money_line")[^>]*' + hook("form-check-input")


@pytest.mark.parametrize(
    "receipt, radios, hidden",
    [
        pytest.param(_shop_money_receipt(), 2, 0, id="shop_money"),
        pytest.param(_receipt(total=499, shop_money=1), 1, 0, id="one_cent"),
        pytest.param(_receipt(total=500, shop_money=0), 0, 1, id="no_shop_money"),
    ],
)
def test_import_post_shop_money_radios_only_when_positive(
    client_logged, account, tmp_path, receipt, radios, hidden
):
    text = _post_review(client_logged, account, receipt, tmp_path)

    assert len(re.findall(RADIO, text)) == radios
    assert len(re.findall(r'<input\b[^>]*type="radio"', text)) == radios
    assert (
        len(re.findall(r'<input type="hidden" name="shop_money_line"', text)) == hidden
    )


@pytest.mark.parametrize(
    "receipt, warning",
    [
        pytest.param(
            _receipt(total=400), '<p :hidden="!disagree">', id="lines_above_total"
        ),
        # the lines are the printed total, the Shop money is over it
        pytest.param(
            _receipt(total=500, shop_money=100),
            '<p :hidden="!disagree">',
            id="disagreeing_with_shop_money",
        ),
        pytest.param(
            _receipt(total=500), '<p :hidden="!disagree" hidden>', id="agreeing"
        ),
        pytest.param(
            _shop_money_receipt(),
            '<p :hidden="!disagree" hidden>',
            id="agreeing_with_shop_money",
        ),
    ],
)
def test_import_post_totals_warning(client_logged, account, tmp_path, receipt, warning):
    text = _post_review(client_logged, account, receipt, tmp_path)

    assert f"{warning}Sumos nesutampa" in text


def _classes(attrs):
    found = re.search(r'class="([^"]*)"', attrs)
    return found[1].split() if found else []


HEADINGS = [
    "Praleisti",
    "Prekė",
    "Kiekis",
    "Kaina",
    "Tipas",
    "Pavadinimas",
    "Raktažodis",
]


@pytest.mark.parametrize(
    "receipt, headings",
    [
        pytest.param(_receipt(total=500), HEADINGS, id="without_shop_money"),
        pytest.param(
            _shop_money_receipt(),
            [*HEADINGS, "Parduotuvės pinigai"],
            id="with_shop_money",
        ),
    ],
)
def test_import_review_thead_follows_shop_money(
    client_logged, account, tmp_path, receipt, headings
):
    thead = _section(_post_review(client_logged, account, receipt, tmp_path), "thead")

    assert re.findall(r"<th\b[^>]*>([^<]*)</th>", thead) == headings


def _colspan(attrs):
    found = re.search(r'colspan="(\d+)"', attrs)
    return found[1] if found else ""


def _total_row(row):
    """A Total row as (its label's colspan, the label, the figure cell's hook, its
    state and text, the trailing cell's colspan)."""
    cells = re.findall(r"<td([^>]*)>(.*?)</td>", row, re.DOTALL)
    (head, label), (figure, text), (tail, _) = cells
    state = re.search(r'(?<!:)data-cell="(\w*)"', figure)
    return (
        _colspan(head),
        label,
        "main__figure" in _classes(figure),
        state[1] if state else "none",
        re.sub(r"<[^>]+>", "", text),
        _colspan(tail),
    )


def _total_rows(review):
    tfoot = _section(flat_figure_cells(review), "tfoot")
    rows = re.findall(_hook("tr", "main__total") + r">(.*?)</tr>", tfoot, re.DOTALL)
    return [_total_row(row) for row in rows]


LINES_AND_RECEIPT = [
    ("3", "Eilučių suma", True, "", "5,00", "3"),
    ("3", "Čekio suma", True, "", "5,00", "3"),
]


@pytest.mark.parametrize(
    "receipt, rows",
    [
        pytest.param(
            _receipt(total=500),
            LINES_AND_RECEIPT,
            id="without_shop_money",
        ),
        pytest.param(
            _shop_money_receipt(),
            [
                ("3", "Eilučių suma", True, "", "6,00", "4"),
                ("3", "Čekio suma", True, "", "5,00", "4"),
                ("3", "Parduotuvės pinigai", True, "", "1,00", "4"),
            ],
            id="with_shop_money",
        ),
        # the shop's line with no minus: the head draws no column for it
        pytest.param(
            _receipt(total=500, shop_money=-100),
            LINES_AND_RECEIPT,
            id="negative_shop_money",
        ),
        # a total of 0 draws the empty mark
        pytest.param(
            _receipt(lines=(("A", 0),), total=0),
            [
                ("3", "Eilučių suma", True, "empty", NOTHING, "3"),
                ("3", "Čekio suma", True, "empty", NOTHING, "3"),
            ],
            id="zero_lines",
        ),
    ],
)
def test_import_review_tfoot_follows_shop_money(
    client_logged, account, tmp_path, receipt, rows
):
    review = _post_review(client_logged, account, receipt, tmp_path)

    assert _total_rows(review) == rows
    tfoot = _section(flat_figure_cells(review), "tfoot")
    assert re.findall(r"&middot;|·|<td></td>", tfoot) == []


def test_import_post_query_count_equal_for_2_and_6_lines(
    main_user, client_logged, account, tmp_path
):
    # every line is matched, each with a type and a name of its own
    for i in range(6):
        parent = ExpenseTypeFactory(title=f"T{i}")
        ExpenseKeywordFactory(
            journal=main_user.journal,
            keyword=f"product {i}",
            expense_name=ExpenseNameFactory(title=f"N{i}", parent=parent),
        )
    rendered = {}

    def post(n):
        rendered[n] = _post_review(
            client_logged, account, _n_line_receipt(n), tmp_path, REVIEW_DATE
        )

    two = count_queries(lambda: post(2))
    six = count_queries(lambda: post(6))

    assert 'name="form-TOTAL_FORMS" value="6"' in rendered[6]
    assert re.findall(r'name="form-\d-keyword" value="([^"]*)"', rendered[6]) == [
        f"product {i}" for i in range(6)
    ]
    assert two == six


def test_import_save_valid_saves_the_reviewed_receipt(client_logged, account, pieno):
    # sorts before the posted account
    AccountFactory(title="Account0")
    # a name of the receipt's year, not the user's 1999
    duona = ExpenseNameFactory(
        title="Duona", parent=ExpenseTypeFactory(title="Kepiniai"), valid_for=1998
    )

    response = _post_save(
        client_logged,
        [
            _jogurt_row(pieno, amount="3"),
            _jogurt_row(
                duona, title="Juoda duona", amount="2", price="3,00", keyword="duon"
            ),
        ],
        account,
        total="700",
        shop_money="100",
        shop_money_line="1",
        on=date(1998, 3, 5),
    )

    assert response.status_code == 200
    assert response.get("HX-Redirect") == "/expenses/data/3/"
    assert [
        (e.date, e.account, e.expense_type, e.expense_name, e.price, e.quantity)
        for e in Expense.objects.order_by("pk")
    ] == [
        (date(1998, 3, 5), account, pieno.parent, pieno, 500, 3),
        (date(1998, 3, 5), account, duona.parent, duona, 200, 2),
    ]
    assert dict(ExpenseKeyword.objects.values_list("keyword", "expense_name")) == {
        "jogurt": pieno.pk,
        "duon": duona.pk,
    }


@pytest.mark.parametrize(
    "receipt, first_price",
    [
        pytest.param({"total": "500"}, 500, id="lines_above_total"),
        pytest.param({"total": "1200"}, 500, id="lines_below_total"),
        pytest.param(
            {"total": "1200", "shop_money": "100", "shop_money_line": ""},
            400,
            id="blank_shop_money_line",
        ),
    ],
)
def test_import_save_saves_a_receipt_whose_totals_disagree(
    client_logged, account, pieno, receipt, first_price
):
    duona = ExpenseNameFactory(title="Duona", parent=pieno.parent)

    _post_save(
        client_logged,
        [_jogurt_row(pieno), _jogurt_row(duona, title="Duona", keyword="duon")],
        account,
        **receipt,
    )

    saved = Expense.objects.order_by("expense_name__pk")
    assert list(saved.values_list("expense_name", "price")) == [
        (pieno.pk, first_price),
        (duona.pk, 500),
    ]


# 15 January: a clock a month behind would refuse next year
@time_machine.travel("2026-01-15")
def test_import_post_takes_a_receipt_dated_next_year(client_logged, account, tmp_path):
    text = _post_review(
        client_logged, account, _receipt(), tmp_path, date(2027, 12, 31)
    )

    assert re.search(r'<input[^>]*name="form-0-title"', text)


@time_machine.travel("2026-01-15")
def test_import_save_takes_a_receipt_dated_next_year(client_logged, account, pieno):
    _post_save(client_logged, [_jogurt_row(pieno)], account, on=date(2027, 12, 31))

    dates = Expense.objects.values_list("date", flat=True)
    assert list(dates) == [date(2027, 12, 31)]


def test_import_save_takes_the_largest_line(client_logged, account, pieno):
    keyword = "ß" * 50
    row = _jogurt_row(
        pieno, title=keyword, keyword=keyword, price="10000000", amount="2147483647"
    )

    _post_save(client_logged, [row], account)

    saved = Expense.objects.values_list("price", "quantity")
    assert list(saved) == [(1000000000, 2147483647)]
    assert ExpenseKeyword.objects.get().keyword == "s" * 100


def test_a_receipt_of_an_earlier_year_is_imported(
    main_user, client_logged, pieno, tmp_path
):
    main_user.year = 2000
    main_user.save()
    account = AccountFactory(closed=1999)
    on = date(1999, 3, 5)

    review = _post_review(client_logged, account, _receipt(), tmp_path, on=on)
    _post_save(client_logged, [_jogurt_row(pieno)], account, on=on)

    assert '<form id="review"' in review
    assert list(Expense.objects.values_list("date", "account")) == [(on, account.pk)]


def _saved():
    return Expense.objects.count(), ExpenseKeyword.objects.count()


@pytest.mark.parametrize(
    "posted, year, other_year, messages",
    [
        pytest.param({"total": ""}, 1998, 1999, [REQUIRED], id="total_blank"),
        # no date to read a year from: the user's own
        pytest.param({"date": ""}, 1999, 1998, [REQUIRED], id="date_blank"),
        pytest.param(
            {"date": "x"},
            1999,
            1998,
            ["Įveskite tinkamą datą."],
            id="date_unreadable",
        ),
        pytest.param(
            {"date": "2000-03-05"},
            2000,
            1999,
            [account_closed("Kasa", 1999)],
            id="account_closed",
        ),
        pytest.param(
            {"date": "9000-03-05"},
            9000,
            1999,
            ["Metai negali būti vėlesni nei 2027"],
            id="year_too_late",
        ),
    ],
)
@time_machine.travel("2026-01-15")
def test_import_save_refused_draws_the_names_of_its_year(
    main_user, client_logged, posted, year, other_year, messages
):
    main_user.year = 1999
    main_user.save()
    account = AccountFactory(title="Kasa", closed=1999)
    parent = ExpenseTypeFactory()
    ExpenseNameFactory(title="Another year's", parent=parent, valid_for=other_year)
    name = ExpenseNameFactory(title="Pieno produktai", parent=parent, valid_for=year)

    response = _post_save(
        client_logged, [_jogurt_row(name)], account, on=date(1998, 3, 5), **posted
    )

    assert _saved() == (0, 0)
    text = response.content.decode()
    # the refused field's errors are the only ones
    assert (
        re.findall(_hook("div", "invalid-feedback") + r"[^>]*>([^<]*)<", text)
        == messages
    )
    select = _select(text, "form-0-expense_name")
    assert re.findall(r'<option value="(\d+)"', select) == [str(name.pk)]
    assert _is_selected(select, name.pk)


_BLANK_LINE = dict.fromkeys(REQUIRED_FIELDS, "")


def _error(message):
    return _hook("div", "invalid-feedback") + r"[^>]*>" + re.escape(message)


# each field of the first line, in the row's order, with its own error
_EVERY_FIELD_REQUIRED = ".*".join(
    rf'name="form-0-{name}"(?:(?!name="form-).)*' + _error(REQUIRED)
    for name in REQUIRED_FIELDS
)

# its error, and the first line's radio chosen
_LINE_OFF_THE_RECEIPT = (
    _hook("div", "invalid-feedback")
    + r"[^>]*>Parduotuvės pinigų eilutės šiame čekyje nėra\."
    + r'.*name="shop_money_line" value="0"[^>]*\bchecked>'
)


@pytest.mark.parametrize(
    "row, receipt, pattern",
    [
        pytest.param(_BLANK_LINE, {}, _EVERY_FIELD_REQUIRED, id="line_blank"),
        pytest.param(
            {},
            {"shop_money": "100", "shop_money_line": "5"},
            _LINE_OFF_THE_RECEIPT,
            id="shop_money_line_out_of_range",
        ),
        pytest.param(
            {"title": ""},
            {"shop_money": "100", "shop_money_line": "2"},
            _LINE_OFF_THE_RECEIPT,
            id="shop_money_line_out_of_range_beside_a_rows_error",
        ),
        pytest.param(
            {},
            {"shop_money": "-100"},
            _error(at_least(0)),
            id="shop_money_below_zero",
        ),
        pytest.param(
            {"price": "-1" + "0" * 307},
            {},
            _error(at_least(-10000000)),
            id="price_far_below_zero",
        ),
        # the other line's 5,00 takes it past
        pytest.param(
            {"price": "10000000"},
            {},
            _error(RECEIPT_TOO_LARGE),
            id="receipt_too_large",
        ),
    ],
)
def test_import_save_of_a_wrong_value_is_refused(
    client_logged, account, pieno, row, receipt, pattern
):
    response = _post_save(
        client_logged,
        [_jogurt_row(pieno, **row), _jogurt_row(pieno)],
        account,
        **receipt,
    )

    assert response.status_code == 200
    assert _saved() == (0, 0)
    assert re.search(pattern, response.content.decode(), re.DOTALL)


def test_import_save_refuses_another_journals_choices(
    client_logged, second_user, foreign_account
):
    foreign_type = ExpenseTypeFactory(title="Foreign type", journal=second_user.journal)
    foreign_name = ExpenseNameFactory(title="Foreign name", parent=foreign_type)

    response = _post_save(client_logged, [_jogurt_row(foreign_name)], foreign_account)

    assert _saved() == (0, 0)
    text = response.content.decode()
    # the account's error, then the line's two
    assert len(re.findall(_REFUSED_CHOICE, text)) == 3
    # each select, then its error
    assert re.findall(
        r'<select name="form-0-(\w+)"[^>]*>(?:(?!</td>).)*</select>\s*'
        + _REFUSED_CHOICE,
        text,
        re.DOTALL,
    ) == ["expense_type", "expense_name"]


@pytest.mark.parametrize(
    "line, checked",
    [("1", "1"), ("x", "0")],
    ids=["line_posted", "line_unreadable"],
)
def test_import_save_tampered_account_still_shows_shop_money_radios(
    client_logged, foreign_account, pieno, line, checked
):
    response = _post_save(
        client_logged,
        [_jogurt_row(pieno), _jogurt_row(pieno)],
        foreign_account,
        shop_money="100",
        shop_money_line=line,
    )

    assert response.status_code == 200
    assert _saved() == (0, 0)
    text = response.content.decode()
    assert len(re.findall(RADIO, text)) == 2
    assert re.findall(r'name="shop_money_line" value="(\d+)"[^>]*\bchecked>', text) == [
        checked
    ]


# totals: the lines, the receipt and, where the receipt has some, the Shop money
@pytest.mark.parametrize(
    "row, posted, totals, notice_hidden",
    [
        # a figure the form cannot read counts as nought
        pytest.param({}, {"total": "x"}, ["10,00", NOTHING], "", id="total_unreadable"),
        pytest.param(
            {}, {"shop_money": "x"}, ["10,00", "5,00"], "", id="shop_money_unreadable"
        ),
        pytest.param(
            {"price": "1,00"},
            {"shop_money": "100"},
            ["6,00", "5,00", "1,00"],
            " hidden",
            id="price_no_more_than_shop_money",
        ),
        pytest.param(
            {},
            {"total": "1000", "shop_money": "100"},
            ["10,00", "10,00", "1,00"],
            "",
            id="shop_money_over_an_agreeing_total",
        ),
        pytest.param(
            {"price": "1,00", "skip": "on"}, {}, ["6,00", "5,00"], "", id="skipped_row"
        ),
        pytest.param({"price": ""}, {}, ["5,00", "5,00"], " hidden", id="no_price"),
        pytest.param(
            {"price": "abc"}, {}, ["5,00", "5,00"], " hidden", id="price_unreadable"
        ),
        pytest.param({"price": "-3,00"}, {}, ["2,00", "5,00"], "", id="negative_price"),
    ],
)
def test_import_save_refused_still_shows_the_totals(
    client_logged, foreign_account, pieno, row, posted, totals, notice_hidden
):
    response = _post_save(
        client_logged,
        [_jogurt_row(pieno, **row), _jogurt_row(pieno)],
        foreign_account,
        **posted,
    )

    review = response.content.decode()
    assert [text for *_, text, _ in _total_rows(review)] == totals
    assert f'<p :hidden="!disagree"{notice_hidden}>Sumos nesutampa' in review


def test_import_save_refused_keeps_the_skipped_row(
    client_logged, foreign_account, pieno
):
    response = _post_save(
        client_logged,
        [_jogurt_row(pieno), _jogurt_row(pieno, skip="on")],
        foreign_account,
    )

    boxes = re.findall(
        r'<input\b[^>]*name="form-\d-skip"[^>]*>', response.content.decode()
    )
    assert ["checked" in box for box in boxes] == [False, True]


def test_import_save_of_skipped_rows_alone_saves_nothing(client_logged, account):
    response = _post_save(client_logged, [{"skip": "on"}, {"skip": "on"}], account)

    assert response.get("HX-Redirect") == "/expenses/data/1/"
    assert _saved() == (0, 0)


def _n_rows(n, run, price="5,00"):
    rows = []
    for i in range(n):
        t = ExpenseTypeFactory(title=f"{run}-T{i}")
        name = ExpenseNameFactory(title=f"{run}-N{i}", parent=t)
        rows.append(
            _jogurt_row(
                name,
                title=f"Product {run}{i} kw{run}{i}",
                price=price,
                keyword=f"kw{run}{i}",
            )
        )
    return rows


def _save_queries(client, account, n, price, saved):
    rows = _n_rows(n, run=f"q{n}", price=price)
    responses = []

    queries = count_queries(lambda: responses.append(_post_save(client, rows, account)))

    assert responses[0].status_code == 200
    assert Expense.objects.count() == saved
    return queries


@pytest.mark.parametrize(
    "price, saved_after_2, saved_after_6",
    [
        pytest.param("0", 0, 0, id="invalid"),
        pytest.param("5,00", 2, 8, id="valid"),
    ],
)
def test_import_save_query_count_equal_for_2_and_6_lines(
    client_logged, account, price, saved_after_2, saved_after_6
):
    two = _save_queries(client_logged, account, 2, price, saved_after_2)
    six = _save_queries(client_logged, account, 6, price, saved_after_6)

    assert two == six


def _skipped_row_given_shop_money(client, user, account, pieno):
    response = _post_save(
        client, [{"skip": "on"}], account, shop_money="100", shop_money_line="0"
    )
    return response.content.decode()


def _a_row_error_without_shop_money(client, user, account, pieno):
    # no post raises a row error without Shop money, so the review renders one
    data = _save_data([_jogurt_row(pieno)], account)
    receipt_form = ReviewReceiptForm(user=user, today=UPLOAD_DATE, data=data)
    assert receipt_form.is_valid()
    formset = ReviewFormSet(
        data=data,
        shop_money=0,
        shop_money_line=0,
        form_kwargs={"user": user, "year": receipt_form.cleaned_data["date"].year},
    )
    assert formset.is_valid()
    formset.forms[0].add_error(None, "Test forced row error.")
    context = _review_context(
        receipt_form,
        formset,
        lines_total=500,
        receipt_total=500,
        shop_money=0,
        shop_money_line=0,
    )
    return render_to_string(REVIEW_TEMPLATE, context)


@pytest.mark.parametrize(
    "render, message, colspan",
    [
        pytest.param(
            _skipped_row_given_shop_money,
            r"Parduotuvės pinigų negalima priskirti praleistai eilutei\.",
            ["8"],
            id="with_shop_money",
        ),
        pytest.param(
            _a_row_error_without_shop_money,
            r"Test forced row error\.",
            ["7"],
            id="without_shop_money",
        ),
    ],
)
def test_import_review_row_error_spans_the_row(
    client_logged, main_user, account, pieno, render, message, colspan
):
    html = render(client_logged, main_user, account, pieno)

    spans = re.findall(
        r'<td colspan="(\d+)">\s*'
        + _hook("div", "invalid-feedback")
        + r"[^>]*>"
        + message,
        html,
    )
    assert spans == colspan
