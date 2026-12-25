from collections.abc import Callable
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "receipts"
# Helvetica has no Lithuanian letters, so a real layout's marker would not draw
FONT = "DejaVuSans"
pdfmetrics.registerFont(TTFont(FONT, FIXTURES.parent / "fonts" / "DejaVuSans.ttf"))


def _plain_page(pdf, doc) -> None:
    pass


def watermark(*, size: int, angle: int, x: int, y: int) -> Callable[..., None]:
    def draw(pdf, doc) -> None:
        pdf.saveState()
        pdf.setFillColorRGB(0.75, 0.75, 0.75)
        pdf.setFont("Helvetica-Bold", size)
        pdf.translate(x, y)
        pdf.rotate(angle)
        pdf.drawString(0, 0, "N-20")
        pdf.restoreState()

    return draw


def table_pdf(
    path: Path,
    *,
    text_above: str,
    header: tuple[str, ...],
    rows,
    more_tables=(),
    on_page=_plain_page,
) -> Path:
    doc = SimpleDocTemplate(
        str(path),
        pagesize=letter,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
    )

    style = ParagraphStyle("receipt", parent=getSampleStyleSheet()["Normal"])
    style.fontName = FONT
    story = [Paragraph(text_above, style)]
    for table_rows in ([header, *rows], *more_tables):
        table = Table([list(row) for row in table_rows])
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("FONTNAME", (0, 0), (-1, -1), FONT),
                ]
            )
        )
        story += [table, Spacer(1, 12)]

    doc.build(story, onFirstPage=on_page)
    return path


def text_pdf(path: Path, lines, *, more_pages=()) -> Path:
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for page in (lines, *more_pages):
        pdf.setFont(FONT, 12)
        y = letter[1] - inch
        for line in page:
            pdf.drawString(0.5 * inch, y, line)
            y -= 14
        pdf.showPage()
    pdf.save()
    return path


def _euros(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100},{abs(cents) % 100:02d}"


def unknown_shop_pdf(folder: Path) -> Path:
    """A receipt no Shop parser recognises."""
    return table_pdf(
        folder / "unknown.pdf",
        text_above="UNKNOWN SHOP",
        header=("Item", "Qty", "Sum"),
        rows=[("Apple", "2 vnt.", "€1,20")],
    )


def no_lines_pdf(folder: Path) -> Path:
    """A Maxima receipt with a total and no line."""
    return maxima_pdf(folder / "empty.pdf", [], total=0, shop_money=30)


def maxima_pdf(path: Path, lines, total: int, shop_money: int = 0) -> Path:
    """A Maxima receipt of (title, price in cents) lines, its total and Shop money."""
    paid = [f"Atsiskaityta MAXIMOS pinigais {_euros(-shop_money)} A"]
    return text_pdf(
        path,
        [
            "MAXIMA LT, UAB",
            "Kvitas bazėje:",
            *(f"{title} {_euros(price)} A" for title, price in lines),
            "=====",
            *(paid if shop_money else []),
            f"Kvito suma {_euros(total)}",
        ],
    )
