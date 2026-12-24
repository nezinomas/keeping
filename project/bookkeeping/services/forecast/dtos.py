from dataclasses import dataclass


@dataclass(frozen=True)
class ForecastDataDTO:
    """The accounts' money carried into the year, then the year's flows and
    its Income plans by month; the debts are a net, below nothing when more went out."""

    beginning: int
    incomes: list[int]
    expenses: list[int]
    savings: list[int]
    savings_close: list[int]
    debts: list[int]
    income_plans: list[int]

    def happened(self, months: int) -> int:
        """What the year's first `months` brought in, less what they took out."""
        money_in = (self.incomes, self.savings_close, self.debts)
        money_out = (self.expenses, self.savings)

        return sum(sum(flow[:months]) for flow in money_in) - sum(
            sum(flow[:months]) for flow in money_out
        )


@dataclass(frozen=True)
class AveragesDTO:
    expenses: float
    savings: float


# January's, with no month before it
EMPTY_AVERAGES = AveragesDTO(expenses=0.0, savings=0.0)


@dataclass(frozen=True)
class CurrentMonthDTO:
    expenses: int
    savings: int
    incomes: int
    savings_close: int
    debts: int
    income_plans: int
