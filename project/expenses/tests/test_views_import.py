import re
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.urls import reverse

from ...accounts.tests.factories import AccountFactory
from ...core.lib.money_cells import NOTHING
from ...core.tests.utils import (
    INVALID_CHOICE,
    REQUIRED,
    count_queries,
    flat_figure_cells,
    hook,
)
from ..forms_import import ReviewFormSet, ReviewReceiptForm
from ..models import Expense, ExpenseKeyword
from ..views.expenses_import import REVIEW_TEMPLATE, _review_context
from .factories import ExpenseKeywordFactory, ExpenseNameFactory, ExpenseTypeFactory
from .receipts.pdfs import FIXTURES, maxima_pdf, table_pdf

pytestmark = pytest.mark.django_db

BARBORA = FIXTURES / "barbora.pdf"
BARBORA_KG_ROW = "form-1"
BARBORA_JOGURT_ROW = "form-19"
UPLOAD_DATE = date(1999, 1, 5)
REVIEW_DATE = date(2026, 9, 18)


def _upload(name, content, content_type="application/pdf"):
    return SimpleUploadedFile(name, content, content_type=content_type)


def _barbora_file():
    return _upload("barbora.pdf", BARBORA.read_bytes())


def _upload_data(account, pdf, on):
    return {"date": on.isoformat(), "account": account.pk, "pdf": pdf}


def _post_upload(client, account, pdf, on=UPLOAD_DATE):
    return client.post(reverse("expenses:import"), data=_upload_data(account, pdf, on))


def _management_data(total):
    return {
        "form-TOTAL_FORMS": str(total),
        "form-INITIAL_FORMS": "0",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
    }


def _row_data(index, **overrides):
    data = {
        f"form-{index}-title": "Row title",
        f"form-{index}-amount": "1",
        f"form-{index}-price": "5,00",
        f"form-{index}-expense_type": "",
        f"form-{index}-expense_name": "",
        f"form-{index}-keyword": "",
        f"form-{index}-skip": "",
        f"form-{index}-is_deposit": "",
    }
    for key, value in overrides.items():
        data[f"form-{index}-{key}"] = value
    return data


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
    data = _management_data(len(rows))
    for index, row in enumerate(rows):
        data |= _row_data(index, **row)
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


def test_import_get_anonymous_redirects_to_login(client):
    url = reverse("expenses:import")
    response = client.get(url)

    assert (response.status_code, response["Location"]) == (
        302,
        "/login/?next=/expenses/import/",
    )


def _hook(tag, name):
    """An element of `tag` carrying the class `name` among its classes."""
    return rf"<{tag}\b[^>]*{hook(name)}"


# a field's feedback refusing a choice the field does not offer
_REFUSED_CHOICE = (
    _hook("div", "invalid-feedback") + r"[^>]*>" + re.escape(INVALID_CHOICE)
)


def test_import_get_200_renders_upload_form(main_user, client_logged):
    url = reverse("expenses:import")
    response = client_logged.get(url)

    text = response.content.decode()
    assert response.status_code == 200
    assert re.search(r'<link rel="stylesheet" href="[^"]*paper\.min\.css">', text)
    assert re.search(_hook("div", "paper-skin"), text)
    assert re.search(_hook("div", "import-upload") + r">\s*<div>\s*<label", text)
    assert re.search(
        r'<input type="file" name="pdf"[^>]*' + hook("visually-hidden"), text
    )
    assert re.search(
        _hook("span", "file-input__button")
        + r"[^>]*>Pasirinkti failą</span>\s*"
        + _hook("span", "file-input__name")
        + r'[^>]*data-empty="Failas nepasirinktas"',
        text,
    )


# the picker's script comes in the swapped form, so every swap initialises it again:
# a refused upload answers with that form alone
def test_the_upload_forms_date_is_a_picker(client_logged, account):
    upload = _post_upload(client_logged, account, _non_pdf(None)).content.decode()

    assert (
        re.findall(
            rf'<input type="text" name="(\w+)"[^>]*{hook("date-picker")}', upload
        ),
        re.findall(r'<script\b[^>]*src="[^"]*/(date-picker\.js)"', upload),
    ) == (["date"], ["date-picker.js"])


def _non_pdf(tmp_path):
    return _upload("lydrastis.txt", b"x", "text/plain")


def _unrecognised_pdf(tmp_path):
    path = table_pdf(
        tmp_path / "unknown.pdf",
        text_above="UNKNOWN SHOP",
        header=("Item", "Qty", "Sum"),
        rows=[("Apple", "2 vnt.", "1,20")],
    )
    return _upload("unknown.pdf", path.read_bytes())


def _receipt_with_no_lines(tmp_path):
    path = maxima_pdf(tmp_path / "empty.pdf", [], total=0, shop_money=30)
    return _upload("empty.pdf", path.read_bytes())


def _corrupt_pdf(tmp_path):
    return _upload("notes.pdf", b"hello, not a pdf")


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
        pytest.param(_corrupt_pdf, "Čekio nepavyko nuskaityti.", id="corrupt_pdf"),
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
        + r"[^>]*>(?:(?!</div>).)*</div>\s*"
        + _hook("div", "invalid-feedback")
        + rf"[^>]*>{message}</div>",
        text,
        re.DOTALL,
    )
    assert not re.search(r'<input[^>]*name="form-0-title"', text)


def test_import_post_fixture_29_rows(client_logged, account):
    response = _post_upload(client_logged, account, _barbora_file(), REVIEW_DATE)

    assert response.status_code == 200
    assert 'name="form-TOTAL_FORMS" value="29"' in response.content.decode()


def test_import_post_kg_line_amount_is_one(client_logged, account):
    text = _post_upload(
        client_logged, account, _barbora_file(), REVIEW_DATE
    ).content.decode()

    assert f'name="{BARBORA_KG_ROW}-amount" value="1"' in text


def test_import_post_jogurt_keyword_prefills_row(main_user, client_logged, account):
    # a name of the receipt's year, not the user's 1999
    pieno = ExpenseNameFactory(
        title="Pieno produktai", parent=ExpenseTypeFactory(), valid_for=2026
    )
    ExpenseKeywordFactory(
        journal=main_user.journal, keyword="jogurt", expense_name=pieno
    )

    text = _post_upload(
        client_logged, account, _barbora_file(), REVIEW_DATE
    ).content.decode()

    expense_type = _select(text, f"{BARBORA_JOGURT_ROW}-expense_type")
    expense_name = _select(text, f"{BARBORA_JOGURT_ROW}-expense_name")
    assert _is_selected(expense_type, pieno.parent.pk)
    assert _is_selected(expense_name, pieno.pk)
    assert f'name="{BARBORA_JOGURT_ROW}-keyword" value="jogurt"' in text


def test_import_post_unmatched_row_blank_option_selected(
    client_logged, account, tmp_path
):
    text = _post_review(client_logged, account, _receipt(total=500), tmp_path)

    assert re.search(
        r'<option value=""[^>]*\sselected\b', _select(text, "form-0-expense_type")
    )
    assert re.search(
        r'<option value=""[^>]*\sselected\b', _select(text, "form-0-expense_name")
    )


def test_import_post_every_skip_box_named_form_n_skip(client_logged, account, tmp_path):
    text = _post_review(client_logged, account, _n_line_receipt(3), tmp_path)

    assert 'name="form-0-skip"' in text
    assert 'name="form-2-skip"' in text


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
    "receipt, radios",
    [
        pytest.param(_shop_money_receipt(), 2, id="shop_money"),
        pytest.param(_receipt(total=500, shop_money=0), 0, id="no_shop_money"),
    ],
)
def test_import_post_shop_money_radios_only_when_positive(
    client_logged, account, tmp_path, receipt, radios
):
    text = _post_review(client_logged, account, receipt, tmp_path)

    assert len(re.findall(RADIO, text)) == radios
    assert len(re.findall(r'<input\b[^>]*type="radio"', text)) == radios
    assert re.search(r'<input\b[^>]*name="shop_money_line"', text)
    assert 'name="form-0-shop_money_line"' not in text


@pytest.mark.parametrize(
    "receipt, warning",
    [
        pytest.param(_receipt(total=999), '<p :hidden="!disagree">', id="disagreeing"),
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


def _aligned(attrs):
    """A heading's alignment hook: left, center or none."""
    hooks = {"text-left": "left", "text-center": "center"}
    return next((hooks[c] for c in _classes(attrs) if c in hooks), "")


HEADINGS = [
    ("Praleisti", "center"),
    ("Prekė", "left"),
    ("Kiekis", ""),
    ("Kaina", ""),
    ("Tipas", "left"),
    ("Pavadinimas", "left"),
    ("Raktažodis", "left"),
]


@pytest.mark.parametrize(
    "receipt, headings",
    [
        pytest.param(_receipt(total=500), HEADINGS, id="without_shop_money"),
        pytest.param(
            _shop_money_receipt(),
            [*HEADINGS, ("Parduotuvės pinigai", "center")],
            id="with_shop_money",
        ),
    ],
)
def test_import_review_thead_follows_shop_money(
    client_logged, account, tmp_path, receipt, headings
):
    thead = _section(_post_review(client_logged, account, receipt, tmp_path), "thead")

    cells = re.findall(r"<th([^>]*)>([^<]*)</th>", thead)
    assert [(label, _aligned(attrs)) for attrs, label in cells] == headings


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


@pytest.mark.parametrize(
    "receipt, rows",
    [
        pytest.param(
            _receipt(total=500),
            [
                ("3", "Eilučių suma", True, "", "5,00", "3"),
                ("3", "Čekio suma", True, "", "5,00", "3"),
            ],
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
        # a total of 0 draws the empty mark
        pytest.param(
            _receipt(total=0),
            [
                ("3", "Eilučių suma", True, "", "5,00", "3"),
                ("3", "Čekio suma", True, "empty", NOTHING, "3"),
            ],
            id="zero_total",
        ),
        # lines of 0: their total is the empty mark too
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
    client_logged, account, tmp_path
):
    rendered = {}

    def post(n):
        rendered[n] = _post_review(
            client_logged, account, _n_line_receipt(n), tmp_path, REVIEW_DATE
        )

    two = count_queries(lambda: post(2))
    six = count_queries(lambda: post(6))

    assert 'name="form-TOTAL_FORMS" value="6"' in rendered[6]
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
            _jogurt_row(duona, title="Juoda duona", price="3,00", keyword="duon"),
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
        (date(1998, 3, 5), account, duona.parent, duona, 200, 1),
    ]
    assert dict(ExpenseKeyword.objects.values_list("keyword", "expense_name")) == {
        "jogurt": pieno.pk,
        "duon": duona.pk,
    }


@pytest.mark.parametrize(
    "total, shop_money, saved",
    [
        pytest.param("500", "0", 99900, id="lines_above_total"),
        pytest.param("100000", "0", 99900, id="lines_below_total"),
        pytest.param("99900", "100", 99800, id="with_shop_money"),
    ],
)
def test_import_save_disagreeing_totals_still_saves(
    client_logged, account, pieno, total, shop_money, saved
):
    _post_save(
        client_logged,
        [_jogurt_row(pieno, price="999,00")],
        account,
        total=total,
        shop_money=shop_money,
    )

    assert [(e.expense_name, e.price) for e in Expense.objects.all()] == [
        (pieno, saved)
    ]


def test_import_save_invalid_nothing_saved_names_intact(client_logged, account, pieno):
    # a missing required field on a non-skipped row
    response = _post_save(client_logged, [_jogurt_row(pieno, title="")], account)

    assert response.status_code == 200
    assert Expense.objects.count() == 0
    text = response.content.decode()
    assert _is_selected(_select(text, "form-0-expense_name"), pieno.pk)
    assert re.search(
        _hook("div", "invalid-feedback") + r"[^>]*>\s*" + re.escape(REQUIRED),
        _section(text, "tbody"),
    )


@pytest.mark.parametrize(
    "tamper, pattern",
    [
        pytest.param(
            "account",
            # a form-wide error: it renders first in the form, after the csrf token
            r'name="csrfmiddlewaretoken" value="[^"]*">\s*' + _REFUSED_CHOICE,
            id="account",
        ),
        pytest.param(
            "shop_money_line",
            _hook("div", "invalid-feedback")
            + r"[^>]*>Parduotuvės pinigų eilutės šiame čekyje nėra\.",
            id="shop_money_line_out_of_range",
        ),
        pytest.param(
            "shop_money",
            _hook("div", "invalid-feedback")
            + r"[^>]*>Įsitikinkite, kad reikšmė yra didesnė arba lygi 0\.",
            id="shop_money_below_zero",
        ),
        pytest.param(
            "expense_type",
            r'<select name="form-0-expense_type"[^>]*>(?:(?!</td>).)*</select>\s*'
            + _REFUSED_CHOICE,
            id="expense_type",
        ),
    ],
)
def test_import_save_tampered_input_is_refused(
    client_logged, second_user, account, foreign_account, pieno, tamper, pattern
):
    foreign_type = ExpenseTypeFactory(title="Foreign type", journal=second_user.journal)
    foreign_name = ExpenseNameFactory(title="Foreign name", parent=foreign_type)
    posts = {
        "account": ([_jogurt_row(pieno)], foreign_account, {}),
        "shop_money_line": (
            [_jogurt_row(pieno)],
            account,
            {"shop_money": "100", "shop_money_line": "5"},
        ),
        "shop_money": ([_jogurt_row(pieno)], account, {"shop_money": "-100"}),
        "expense_type": ([_jogurt_row(foreign_name)], account, {}),
    }
    rows, posted_account, overrides = posts[tamper]

    response = _post_save(client_logged, rows, posted_account, **overrides)

    assert response.status_code == 200
    assert Expense.objects.count() == 0
    assert re.search(pattern, response.content.decode(), re.DOTALL)


def test_import_save_tampered_account_still_shows_shop_money_radios(
    client_logged, foreign_account, pieno
):
    response = _post_save(
        client_logged,
        [_jogurt_row(pieno), _jogurt_row(pieno)],
        foreign_account,
        shop_money="100",
        shop_money_line="1",
    )

    assert response.status_code == 200
    assert Expense.objects.count() == 0
    text = response.content.decode()
    assert re.search(RADIO, text)
    assert re.findall(r'name="shop_money_line" value="(\d+)"[^>]*\bchecked>', text) == [
        "1"
    ]


def test_import_save_refused_still_shows_the_totals(
    client_logged, foreign_account, pieno
):
    response = _post_save(
        client_logged,
        [_jogurt_row(pieno), _jogurt_row(pieno, price="3,00")],
        foreign_account,
        total="700",
    )

    assert _total_rows(response.content.decode()) == [
        ("3", "Eilučių suma", True, "", "8,00", "3"),
        ("3", "Čekio suma", True, "", "7,00", "3"),
    ]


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
    receipt_form = ReviewReceiptForm(user=user, data=data)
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
