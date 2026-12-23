import pdfplumber
import pytest

from ...receipts.errors import UnreadableReceiptTextError
from ...receipts.layout import (
    DEFAULT_DEPOSIT_WORDS,
    DEFAULT_UNIT_WORDS,
    Columns,
    TableLayout,
    Unit,
)
from ...receipts.shop_parser import ShopParser
from ...receipts.table_parser import TableReceiptParser
from .pdfs import table_pdf, watermark

LAYOUT = TableLayout(
    marker="ACME SHOP",
    columns=Columns(title="Item", amount="Qty", price="Sum paid"),
    total_label="Grand total",
    promotion_label="Promo applied",
    unit_words=DEFAULT_UNIT_WORDS | {"g": Unit.WEIGHT},
    deposit_words=DEFAULT_DEPOSIT_WORDS + ("DEPOSIT",),
)

HEADER = ("No", "Item", "Qty", "Sum\npaid")


def _acme_pdf(tmp_path):
    rows = [
        ("1", "Apple", "2 vnt.", "€1,20"),
        ("2", "Bottle (DEPOSIT)", "1 vnt.", "€0,10"),
        ("3", "Pear", "0,5 kg", "€0,80"),
        ("", "Discount 10%", "", "€0,20"),
        ("", "Grand total", "", "€2,30"),
    ]
    return table_pdf(
        tmp_path / "acme.pdf", text_above="ACME SHOP", header=HEADER, rows=rows
    )


def test_table_receipt_parser_reads_lines_in_order(tmp_path):
    path = _acme_pdf(tmp_path)
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert [line.title for line in receipt.lines] == [
        "Apple",
        "Bottle (DEPOSIT)",
        "Pear",
    ]


def test_table_receipt_parser_reads_amounts_and_prices(tmp_path):
    path = _acme_pdf(tmp_path)
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert receipt.lines[0].amount == 2
    assert receipt.lines[0].price == 120
    assert receipt.lines[2].amount == 1
    assert receipt.lines[2].price == 80


def test_table_receipt_parser_flags_deposit_line(tmp_path):
    path = _acme_pdf(tmp_path)
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert receipt.lines[1].is_deposit is True
    assert receipt.lines[0].is_deposit is False


def test_table_receipt_parser_reads_a_unit_word_of_the_shops_own(tmp_path):
    rows = [
        ("1", "Plums", "500 g", "€1,20"),
        ("", "Grand total", "", "€1,20"),
    ]
    path = table_pdf(
        tmp_path / "own_unit.pdf", text_above="ACME SHOP", header=HEADER, rows=rows
    )
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert [(line.title, line.amount) for line in receipt.lines] == [("Plums", 1)]


def test_table_receipt_parser_reads_total(tmp_path):
    path = _acme_pdf(tmp_path)
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert receipt.total == 230


def test_table_receipt_parser_satisfies_shop_parser_protocol():
    parser: ShopParser = TableReceiptParser(LAYOUT)

    assert parser.recognises("Receipt from ACME SHOP")
    assert not parser.recognises("Receipt from OTHER SHOP")


PEAR = ("2", "Pear", "1 vnt.", "€0,80")
TOTAL = ("", "Grand total", "", "€2,00")


@pytest.mark.parametrize(
    "second_table",
    [
        pytest.param([PEAR, TOTAL], id="rows_only"),
        pytest.param([HEADER, PEAR, TOTAL], id="repeated_header"),
        pytest.param([PEAR, HEADER, TOTAL], id="header_mid_table"),
    ],
)
def test_table_receipt_parser_reads_a_continuation_table(tmp_path, second_table):
    rows = [("1", "Apple", "2 vnt.", "€1,20")]
    path = table_pdf(
        tmp_path / "continuation.pdf",
        text_above="ACME SHOP",
        header=HEADER,
        rows=rows,
        more_tables=(second_table,),
    )
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert [line.title for line in receipt.lines] == ["Apple", "Pear"]
    assert receipt.total == 200


@pytest.mark.parametrize(
    "stamp",
    [
        pytest.param(watermark(size=10, angle=45, x=260, y=700), id="rotated_small"),
        pytest.param(watermark(size=50, angle=0, x=250, y=680), id="straight_large"),
    ],
)
def test_table_receipt_parser_reads_through_a_watermark(tmp_path, stamp):
    path = table_pdf(
        tmp_path / "watermark.pdf",
        text_above="ACME SHOP",
        header=HEADER,
        rows=[
            ("1", "Apple", "2 vnt.", "€1,20"),
            ("2", "Pear", "1 vnt.", "€0,80"),
            ("", "Grand total", "", "€2,00"),
        ],
        on_page=stamp,
    )
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert [line.title for line in receipt.lines] == ["Apple", "Pear"]
    assert [line.price for line in receipt.lines] == [120, 80]
    assert receipt.lines[0].amount == 2


@pytest.mark.parametrize(
    ("rows", "more_tables"),
    [
        pytest.param(
            [
                ("1", "Apple", "2 vnt.", "€1,20"),
                ("", "Grand total", "", "€1,20"),
            ],
            ([("Deposit", "€0,10")],),
            id="beside_a_narrower_table",
        ),
        pytest.param(
            [("1", "Apple", "2 vnt.", "€1,20")],
            ([("Grand total", "€1,20")],),
            id="total_in_a_table_of_its_own",
        ),
        pytest.param(
            [("1", "Apple", "2 vnt.", "€1,20")],
            (
                [
                    ("", "Bottle", "1 vnt.", "€0,10", "Deposit"),
                    ("", "Grand total", "", "€1,20", ""),
                ],
            ),
            id="beside_a_wider_table_with_a_row_like_a_product",
        ),
        pytest.param(
            [
                ("1", "Apple", "2 vnt.", "€1,20"),
                ("2", "Not collected", "0", "€0,00"),
                ("", "Grand total", "", "€1,20"),
            ],
            (),
            id="a_row_not_collected",
        ),
    ],
)
def test_table_receipt_parser_reads_only_the_products_collected(
    tmp_path, rows, more_tables
):
    path = table_pdf(
        tmp_path / "one_product.pdf",
        text_above="ACME SHOP",
        header=HEADER,
        rows=rows,
        more_tables=more_tables,
    )
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert receipt.total == 120
    assert [line.title for line in receipt.lines] == ["Apple"]


def test_table_receipt_parser_gives_the_promotion_price_to_the_row_below(tmp_path):
    rows = [
        ("1", "Promo applied", "", "€3,49"),
        ("2", "Cucumbers", "2 vnt.", ""),
        ("", "Grand total", "", "€3,49"),
    ]
    path = table_pdf(
        tmp_path / "promo.pdf", text_above="ACME SHOP", header=HEADER, rows=rows
    )
    with pdfplumber.open(path) as document:
        receipt = TableReceiptParser(LAYOUT).parse(document)

    assert len(receipt.lines) == 1
    assert receipt.lines[0].title == "Cucumbers"
    assert receipt.lines[0].amount == 2
    assert receipt.lines[0].price == 349


@pytest.mark.parametrize(
    "header,rows,names",
    [
        pytest.param(
            ("A", "B", "C"),
            [("1", "2", "3")],
            "ACME SHOP",
            id="no_table_with_the_headers",
        ),
        pytest.param(
            ("No", "Item", "Qty", "Weight"),
            [("1", "Apple", "2 vnt.", "€1,20")],
            "ACME SHOP",
            id="a_table_with_only_some_of_the_headers",
        ),
        pytest.param(
            HEADER,
            [("1", "Apple", "2 vnt.", "€1,20")],
            "Grand total",
            id="no_total_row",
        ),
        pytest.param(
            HEADER,
            [
                ("1", "Apple", "2 vnt.", "€1,20"),
                ("2", "Plum", "", "€0,50"),
                ("3", "Pear", "1 vnt.", "€0,80"),
                ("", "Grand total", "", "€2,50"),
            ],
            "Qty",
            id="product_row_after_a_blank_amount",
        ),
        pytest.param(
            HEADER,
            [
                ("1", "Apple", "2 vnt.", "€1,20"),
                ("2", "Promo applied", "", "€0,50"),
            ],
            "Promo applied",
            id="promotion_row_last",
        ),
        pytest.param(
            HEADER,
            [
                ("1", "Promo applied", "", "€3,49"),
                ("2", "Cucumbers", "", ""),
                ("", "Grand total", "", "€3,49"),
            ],
            "Promo applied",
            id="promotion_then_a_blank_amount_row",
        ),
        pytest.param(
            HEADER,
            [
                ("1", "Promo applied", "", "€3,49"),
                ("2", "Cucumbers", "2 vnt.", "€1,00"),
                ("", "Grand total", "", "€3,49"),
            ],
            "Promo applied",
            id="promotion_then_a_priced_row",
        ),
        pytest.param(
            HEADER,
            [
                ("1", "Promo applied", "", "€3,49"),
                ("", "Cucumbers", "0", ""),
                ("", "Grand total", "", "€3,49"),
            ],
            "Promo applied",
            id="promotion_then_a_zero_amount_row",
        ),
        pytest.param(
            HEADER,
            [
                ("1", "Apple", "2 vnt.", "€1,20"),
                ("2", "Odd row", "0", "€0,50"),
                ("", "Grand total", "", "€1,70"),
            ],
            "€0,50",
            id="zero_amount_row_with_a_price",
        ),
    ],
)
def test_table_receipt_parser_raises_on_a_receipt_it_cannot_read(
    tmp_path, header, rows, names
):
    path = table_pdf(
        tmp_path / "unreadable.pdf", text_above="ACME SHOP", header=header, rows=rows
    )
    with (
        pdfplumber.open(path) as document,
        pytest.raises(UnreadableReceiptTextError) as error,
    ):
        TableReceiptParser(LAYOUT).parse(document)

    assert str(error.value) == names
