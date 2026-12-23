import pdfplumber
import pytest

from ...receipts.layouts import BARBORA
from ...receipts.table_parser import TableReceiptParser
from .pdfs import FIXTURES

FIXTURE = FIXTURES / "barbora.pdf"


@pytest.fixture(scope="module")
def receipt():
    with pdfplumber.open(FIXTURE) as document:
        return TableReceiptParser(BARBORA).parse(document)


def test_barbora_parses_29_lines(receipt):
    assert len(receipt.lines) == 29


def test_barbora_lines_total_agrees_with_total(receipt):
    assert receipt.total == 7135
    assert receipt.lines_total == 7135
    assert receipt.agrees


def test_barbora_line_1_is_the_whole_wrapped_title(receipt):
    assert receipt.lines[0].title == (
        "Ekologiškas šaltai spaustas moliūgų sėklų aliejus BIONATURAL, 250 ml"
    )


def test_barbora_line_19_ends_with_weight(receipt):
    assert receipt.lines[18].title.endswith(", 1 kg")


@pytest.mark.parametrize(
    "index,amount,price",
    [
        pytest.param(1, 1, 280, id="line_2_weighed_product"),
        pytest.param(19, 6, 690, id="line_20_piece_product"),
        pytest.param(28, 1, 269, id="line_29_packaging_fee"),
    ],
)
def test_barbora_line_amount_and_price(receipt, index, amount, price):
    assert receipt.lines[index].amount == amount
    assert receipt.lines[index].price == price


def test_barbora_only_lines_11_and_17_are_deposit_lines(receipt):
    deposit_indexes = [i for i, line in enumerate(receipt.lines) if line.is_deposit]

    assert deposit_indexes == [10, 16]
    assert receipt.lines[10].price == 40
    assert receipt.lines[16].price == 30
