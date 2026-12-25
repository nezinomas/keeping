from dataclasses import dataclass, field, fields

from .balance_rows import NO_BASE_PERCENT

# a total row's field that is not its rows' column summed
_SUMMED = "summed"
NOT_SUMMED = {_SUMMED: False}


def summed_fields(total: type) -> tuple[str, ...]:
    """The fields of a total row's dataclass that sum a column of its rows."""
    return tuple(f.name for f in fields(total) if f.metadata.get(_SUMMED, True))


@dataclass(frozen=True)
class FundsTotal:
    """The Total row of the Funds table or the Pensions table."""

    past_amount: int
    past_fee: int
    per_year_incomes: int
    per_year_fee: int
    fee: int
    incomes: int
    sold: int
    sold_fee: int
    market_value: int
    profit_sum: int = field(metadata=NOT_SUMMED)
    profit_proc: float = field(metadata=NOT_SUMMED)
    shows_profit: bool = field(metadata=NOT_SUMMED)


FUNDS_TABLE_FIELDS = summed_fields(FundsTotal)


def total_row(data, fields: tuple[str, ...]) -> dict[str, int]:
    """Each of `fields`, an attribute of every row, summed over the rows; a row
    without one raises AttributeError."""
    row = dict.fromkeys(fields, 0)

    for obj in data:
        for name in fields:
            row[name] += getattr(obj, name)

    return row


def funds_total_row(data, switched_within: int = 0) -> FundsTotal:
    """The funds tables' Total row: its columns summed over every row, and the profit
    and its % read only from the rows showing one."""
    shown = [obj for obj in data if obj.shows_profit]
    shown_row = total_row(shown, ("incomes", "profit_sum"))
    return FundsTotal(
        **total_row(data, FUNDS_TABLE_FIELDS),
        profit_sum=shown_row["profit_sum"],
        profit_proc=profit_percent(shown_row, switched_within),
        shows_profit=bool(shown),
    )


def profit_percent(row: dict, switched_within: int = 0) -> float:
    base = row["incomes"] - switched_within
    if base <= 0:
        return NO_BASE_PERCENT

    # times 100 first: dividing first loses an exact half
    return row["profit_sum"] * 100 / base
