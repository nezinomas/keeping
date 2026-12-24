import statistics

from .dtos import AveragesDTO, CurrentMonthDTO, ForecastDataDTO


class ForecastCalculator:
    def __init__(self, month: int, data: ForecastDataDTO):
        self._month = month
        self._data = data
        self._past_idx = self._month - 1

    def balance(self) -> float:
        return self._data.happened(self._past_idx)

    def income_plans(self) -> float:
        return sum(self._data.income_plans[self._month :])

    def medians(self) -> AveragesDTO:
        if not self._past_idx:
            return AveragesDTO(expenses=0.0, savings=0.0)

        return AveragesDTO(
            expenses=statistics.median(self._data.expenses[: self._past_idx]),
            savings=statistics.median(self._data.savings[: self._past_idx]),
        )

    def current_month(self) -> CurrentMonthDTO:
        idx = self._past_idx
        return CurrentMonthDTO(
            expenses=self._data.expenses[idx],
            savings=self._data.savings[idx],
            incomes=self._data.incomes[idx],
            savings_close=self._data.savings_close[idx],
            debts=self._data.debts[idx],
            income_plans=self._data.income_plans[idx],
        )

    def forecast(self) -> float:
        avg = self.medians()
        current = self.current_month()
        months_left = 12 - self._month

        expenses = max(current.expenses, avg.expenses)
        savings = max(current.savings, avg.savings)
        incomes = max(current.incomes, current.income_plans)

        return (
            self.balance()
            + self.income_plans()
            + incomes
            + current.savings_close
            + current.debts
            - (expenses + avg.expenses * months_left)
            - (savings + avg.savings * months_left)
        )
