import polars as pl


class BalanceBase:
    def __init__(self, data: pl.DataFrame = pl.DataFrame()):
        self._data = data

    @property
    def balance(self) -> list[dict]:
        """
        Return [{'date': datetime.datetime, 'title': float}]
        """
        return [] if self._data.is_empty() else self._data.to_dicts()

    @property
    def types(self) -> list:
        return sorted(self._data.select(pl.exclude("date")).columns)

    @property
    def total(self) -> int:
        """
        Return total sum of all columns
        """

        if self._data.is_empty():
            return 0

        if self._data.shape[1] <= 1:
            return 0

        return self._data.select(pl.sum_horizontal(pl.exclude("date")).sum())[0, 0]

    @property
    def total_column(self) -> list:
        if self._data.is_empty():
            return []

        # summed from 0, so a frame of dates alone (no expense types) totals 0
        total = pl.sum_horizontal(pl.lit(0), pl.exclude("date")).alias("total")
        return self._data.select(pl.col("date"), total).to_dicts()

    @property
    def total_row(self) -> dict[str, float]:
        if self._data.is_empty():
            return {}

        df = self._data.select(pl.exclude("date")).sum().head(1)

        return {} if df.is_empty() else df.to_dicts()[0]

    def average_over(self, months: int) -> dict[str, float]:
        """Each column's sum to the year's `months`-th month, over those months: an
        empty month counts, a later one does not, and a year not begun averages 0."""
        if self._data.is_empty():
            return {}

        reached = self._data.filter(pl.col("date").dt.month() <= months)
        means = reached.select(pl.exclude("date").sum() / max(months, 1))

        # a frame of dates alone has no column to average
        return {} if means.is_empty() else means.to_dicts()[0]
