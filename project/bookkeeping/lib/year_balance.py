from datetime import date
from functools import cached_property

import polars as pl

from ...core.lib.table_columns import (
    ACCOUNT_FEE,
    BALANCE,
    BORROW,
    BORROW_RETURN,
    DATE,
    EXPENSES,
    INCOMES,
    LEND,
    LEND_RETURN,
    MONEY_FLOW,
    SAVINGS,
    SAVINGS_CLOSE,
)
from ...core.lib.year_boundary import YearBoundary
from ..lib.make_dataframe import MakeDataFrame
from .balance_base import BalanceBase


class YearBalance(BalanceBase):
    def __init__(self, data: MakeDataFrame, amount_start: int, *, today: date):
        self.year = data.date_range.year
        self._amount_start = amount_start
        self._boundary = YearBoundary(self.year, today)
        self._balance = self._calc_balance_and_money_flow(data.data)

        super().__init__(self._balance)

    @property
    def is_empty(self) -> bool:
        """A frame with no rows (`MakeDataFrame.for_year` gives each year 12 rows): no
        columns, it ends at 0 and averages 0."""
        return self._balance.is_empty()

    @property
    def amount_start(self) -> int:
        return self._amount_start

    @property
    def amount_end(self) -> int:
        if self.is_empty:
            return 0
        return self._balance[MONEY_FLOW][-1]

    @property
    def amount_balance(self) -> int:
        if self.is_empty:
            return 0
        return self.total_row[BALANCE]

    @property
    def is_coming(self) -> bool:
        return self._boundary.is_coming

    @cached_property
    def average(self) -> dict[str, float]:
        """Over the months the year has reached: all twelve once it is over."""
        return self.average_over(self._boundary.months_elapsed)

    @property
    def avg_incomes(self) -> float:
        if self.is_empty:
            return 0
        return self.average[INCOMES]

    @property
    def avg_expenses(self) -> float:
        if self.is_empty:
            return 0
        return self.average[EXPENSES]

    @property
    def money_flow(self) -> list[int]:
        if self.is_empty:
            return []
        return self._balance[MONEY_FLOW].to_list()

    def _calc_balance_and_money_flow(self, df: pl.DataFrame) -> pl.DataFrame:
        if df.is_empty():
            return df

        def add_amount_start_to_money_flow_first_cell(df):
            df[0, MONEY_FLOW] = df[0, MONEY_FLOW] + self.amount_start
            return df

        df = (
            df.lazy()
            .sort(DATE)
            .with_columns(pl.col(INCOMES).sub(pl.col(EXPENSES)).alias(BALANCE))
            .with_columns(
                (
                    pl.lit(0)
                    + pl.col(BALANCE)
                    + pl.col(SAVINGS_CLOSE)
                    + pl.col(BORROW)
                    + pl.col(LEND_RETURN)
                    - pl.col(SAVINGS)
                    - pl.col(ACCOUNT_FEE)
                    - pl.col(BORROW_RETURN)
                    - pl.col(LEND)
                ).alias(MONEY_FLOW)
            )
            .collect()
            .pipe(add_amount_start_to_money_flow_first_cell)
            .lazy()
            .with_columns(pl.col(MONEY_FLOW).cum_sum())
        )
        return df.collect()
