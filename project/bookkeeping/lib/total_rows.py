from .balance_rows import NO_BASE_PERCENT


def total_row(data, fields: list[str]) -> dict:
    """Each of `fields`, an attribute of every row, summed over the rows; a row
    without one raises AttributeError."""
    row = dict.fromkeys(fields, 0)

    for obj in data:
        for field in fields:
            row[field] += getattr(obj, field)

    return row


def funds_total_row(data, fields: list[str], switched_within: int = 0) -> dict:
    """The funds tables' Total row: `fields` summed over every row, and the profit
    and its % read only from the rows showing one."""
    row = total_row(data, fields)
    shown = [obj for obj in data if obj.shows_profit]
    shown_row = total_row(shown, ["incomes", "profit_sum"])
    row["profit_sum"] = shown_row["profit_sum"]
    row["profit_proc"] = profit_percent(shown_row, switched_within)
    row["shows_profit"] = bool(shown)
    return row


def profit_percent(row: dict, switched_within: int = 0) -> float:
    base = row["incomes"] - switched_within
    if base <= 0:
        return NO_BASE_PERCENT

    return row["profit_sum"] / base * 100
