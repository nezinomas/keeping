from io import BytesIO

import pdfplumber
import pytest
from pdfplumber.utils.exceptions import PdfminerException

from ...receipts import converters
from ...receipts.errors import UnreadableReceiptTextError, UnrecognisedReceiptError
from ...receipts.layouts import BARBORA, MAXIMA
from ...receipts.reader import PARSERS, ReceiptReader
from .pdfs import FIXTURES, maxima_pdf, table_pdf


def _an_unknown_shops_receipt(tmp_path):
    return table_pdf(
        tmp_path / "unknown.pdf",
        text_above="UNKNOWN SHOP",
        header=("Item", "Qty", "Sum"),
        rows=[("Apple", "2 vnt.", "€1,20")],
    )


def _not_a_pdf(tmp_path):
    return BytesIO(b"hello, not a pdf")


def _a_text_receipt_with_no_lines(tmp_path):
    return maxima_pdf(tmp_path / "empty.pdf", [], total=0, shop_money=30)


def _a_table_receipt_with_no_rows(tmp_path):
    return table_pdf(
        tmp_path / "empty.pdf",
        text_above='UAB "Barbora"',
        header=("Prekės pavadinimas", "Surinktas kiekis", "Suma su nuolaida"),
        rows=[("Bendra suma", "", "€0,00")],
    )


@pytest.mark.parametrize(
    "make_file, error, cause",
    [
        pytest.param(
            _an_unknown_shops_receipt,
            UnrecognisedReceiptError,
            type(None),
            id="no_parser_recognises_it",
        ),
        pytest.param(
            _not_a_pdf, UnreadableReceiptTextError, PdfminerException, id="not_a_pdf"
        ),
        pytest.param(
            _a_text_receipt_with_no_lines,
            UnreadableReceiptTextError,
            type(None),
            id="text_no_lines",
        ),
        pytest.param(
            _a_table_receipt_with_no_rows,
            UnreadableReceiptTextError,
            type(None),
            id="table_no_rows",
        ),
    ],
)
def test_reader_raises(tmp_path, make_file, error, cause):
    with pytest.raises(error) as raised:
        ReceiptReader.read(make_file(tmp_path))

    # a parser's own raise names the line it stopped at; these carry no line
    assert (type(raised.value.__cause__), raised.value.args) == (cause, ())


def _text(path):
    with pdfplumber.open(path) as document:
        return "\n".join(
            converters.cell(page.extract_text()) for page in document.pages
        )


@pytest.mark.parametrize(
    "fixture, layout",
    [
        (FIXTURES / "barbora.pdf", BARBORA),
        (FIXTURES / "maxima.pdf", MAXIMA),
        (FIXTURES / "maxima_markdown.pdf", MAXIMA),
    ],
)
def test_each_fixture_is_recognised_by_exactly_one_parser(fixture, layout):
    text = _text(fixture)

    matches = [parser.layout for parser in PARSERS if parser.recognises(text)]

    assert matches == [layout]
