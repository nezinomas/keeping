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


@pytest.mark.parametrize(
    "index,title",
    [
        pytest.param(
            0,
            "Ekologiškas šaltai spaustas moliūgų sėklų aliejus BIONATURAL, 250 ml",
            id="line_1_wrapped",
        ),
        pytest.param(
            18,
            "Karštai rūkytos argentininės jūrinės lydekos (lot. Merluccius hubbsi), "
            "1 kg",
            id="line_19_with_its_weight",
        ),
    ],
)
def test_barbora_line_title(receipt, index, title):
    assert receipt.lines[index].title == title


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
