from dataclasses import dataclass


@dataclass(frozen=True)
class ReceiptLine:
    title: str
    amount: int
    price: int
    is_deposit: bool


def has_shop_money(shop_money: int) -> bool:
    return shop_money > 0


def totals_agree(*, lines_total: int, receipt_total: int, shop_money: int) -> bool:
    return lines_total == receipt_total + shop_money


@dataclass(frozen=True)
class Receipt:
    lines: tuple[ReceiptLine, ...]
    total: int
    shop_money: int = 0

    @property
    def lines_total(self) -> int:
        return sum(line.price for line in self.lines)

    @property
    def agrees(self) -> bool:
        return totals_agree(
            lines_total=self.lines_total,
            receipt_total=self.total,
            shop_money=self.shop_money,
        )
