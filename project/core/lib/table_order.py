from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Column:
    key: str
    descending: bool = False
    label: str = ""


@dataclass(frozen=True)
class Ordered[T]:
    rows: list[T]
    active: str


@dataclass(frozen=True)
class TableOrder:
    columns: tuple[Column, ...]
    default: str

    def sort[T](
        self,
        order: str,
        rows: Sequence[T],
        values: Callable[[T], Mapping[str, Any]],
    ) -> Ordered[T]:
        column = self._column(order)
        present, absent = [], []
        for row in rows:
            row_values = values(row)
            if column.key in row_values:
                present.append((row, row_values))
            else:
                absent.append(row)
        present.sort(key=lambda pair: pair[1][column.key], reverse=column.descending)

        return Ordered(rows=[row for row, _ in present] + absent, active=column.key)

    def _column(self, order: str) -> Column:
        columns = {column.key: column for column in self.columns}
        return columns.get(order, columns[self.default])
