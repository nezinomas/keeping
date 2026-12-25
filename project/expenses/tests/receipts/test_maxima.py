import pdfplumber
import pytest

from ...receipts.layouts import MAXIMA
from ...receipts.receipt import ReceiptLine
from ...receipts.text_parser import TextReceiptParser
from .pdfs import FIXTURES


def _receipt(name):
    with pdfplumber.open(FIXTURES / f"{name}.pdf") as document:
        return TextReceiptParser(MAXIMA).parse(document)


def _line(title, price, amount=1):
    return ReceiptLine(title=title, amount=amount, price=price, is_deposit=False)


@pytest.mark.parametrize(
    "name, lines",
    [
        pytest.param(
            "maxima",
            (
                _line("Biri VILVI varškė, 9 % rieb.", 395),
                _line("Silpnai sūdyta LIETUVIŠKA silkių filė NORVELITA", 159),
                _line("Kefyras VILVI, 2,5 % rieb.", 185),
                _line("Valgomieji KARALIŠKI šokoladiniai ledai su pyrago", 679),
                _line("Citrinos, 3-4 d. EUREKA, 1 kl.", 40),
                _line("Bulvės LINKĖJIMAI IŠ KAIMO, 50-70 mm", 98),
                _line("Vienkartinis plastikinis maišelis", 1),
            ),
            id="plain",
        ),
        pytest.param(
            "maxima_markdown",
            (
                _line("Plombyras NYKŠTUKAS su šokoladu, sutirštinto pieno", 699),
                _line("Sūris salotoms GRIKIOS, 45 % rieb. s. m.", 209),
                _line("Lapinės salotos vazonėlyje", 79),
                _line("Šviežiai raugti agurkai", 269),
                _line("Citrinos, 3-4 d.", 41),
                _line("Kriaušės GUYOT (60-70 mm)", 149),
                _line("Vienkartinis plastikinis maišelis", 2, amount=2),
            ),
            id="markdown",
        ),
    ],
)
def test_maxima_reads_its_seven_lines_in_order(name, lines):
    assert _receipt(name).lines == lines


@pytest.mark.parametrize(
    "name, lines_total, shop_money, total",
    [
        pytest.param("maxima", 1557, 106, 1451, id="plain"),
        pytest.param("maxima_markdown", 1448, 210, 1238, id="markdown"),
    ],
)
def test_maxima_totals_agree(name, lines_total, shop_money, total):
    receipt = _receipt(name)

    assert receipt.lines_total == lines_total
    assert receipt.shop_money == shop_money
    assert receipt.total == total
    assert receipt.agrees
