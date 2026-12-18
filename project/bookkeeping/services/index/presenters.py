from dataclasses import dataclass
from datetime import date

from django.utils.translation import gettext as _

from ....core.lib.money_cells import CARD_PLACES, amount, percent
from ....core.lib.stat_card import Card, EmptyStatCard, StatCard
from ....core.lib.table_columns import (
    ACCOUNT_FEE,
    BALANCE,
    BORROW,
    BORROW_RETURN,
    EXPENSES,
    INCOMES,
    LEND,
    LEND_RETURN,
    MONEY_FLOW,
    SAVINGS,
    SAVINGS_CLOSE,
)
from ....core.lib.translation import month_names
from ....core.lib.year_boundary import YearBoundary
from ....debts.models import Debt
from ....debts.services.model_services import DebtModelService
from ....users.models import User
from ...lib.balance_base import BalanceBase
from ...lib.make_dataframe import MakeDataFrame
from ...lib.total_rows import FundsTotal
from ...lib.year_balance import YearBalance
from .. import accounts
from ..accounts import MATCH, MISMATCH, AccountBalancesTable
from ..savings import FundsTable
from ..wealth.presenters import WealthPresenter
from .providers import IndexDataProvider

INDEX_COLUMNS = (
    INCOMES,
    EXPENSES,
    SAVINGS,
    SAVINGS_CLOSE,
    ACCOUNT_FEE,
    BORROW,
    BORROW_RETURN,
    LEND,
    LEND_RETURN,
    BALANCE,
    MONEY_FLOW,
)
MONTHS = range(1, 13)


@dataclass(frozen=True)
class YearStripFigure:
    """A figure of the Year strip (or the Forecast's) under its head."""

    title: str
    value: float
    highlight: bool = False


def year_strip_rows(
    year: int, start: float, end: float, balance: float
) -> list[YearStripFigure]:
    """The Year strip's three figures under their heads, which the Forecast's take
    too; only the balance is highlighted."""
    return [
        YearStripFigure(_("Start of %(year)s") % {"year": year}, start),
        YearStripFigure(_("End of %(year)s") % {"year": year}, end),
        YearStripFigure(_("Balance"), balance, highlight=True),
    ]


@dataclass(frozen=True)
class CashFlowCheck:
    """The year-end cash flow against the Account balances table's total."""

    state: str
    cash_flow: int
    difference: int


class IndexContextBuilder:
    """What Apžvalga and Balansas read: the year's balance, and the Account balances
    table, whose total the Cash-flow check holds against the year's end."""

    def __init__(
        self,
        balance: YearBalance,
        accounts: AccountBalancesTable,
    ):
        self._balance = balance
        self.accounts = accounts

    @property
    def accounts_total(self) -> int:
        return self.accounts.total_row.balance

    def balance_context(self) -> dict:
        return {
            "data": self._balance.balance,
            "total_row": self._balance.total_row,
            "amount_end": self._balance.amount_end,
            "avg_row": self._balance.average,
            "cash_flow_check": self.check_cash_flow(),
        }

    def check_cash_flow(self) -> CashFlowCheck:
        cash_flow = self._balance.amount_end
        state = MATCH
        if cash_flow != self.accounts_total:
            state = MISMATCH
        return CashFlowCheck(state, cash_flow, self.accounts_total - cash_flow)

    def year_strip(self) -> list[YearStripFigure]:
        start = self._balance.amount_start
        end = self._balance.amount_end

        return year_strip_rows(self._balance.year, start, end, end - start)

    def cards(self, wealth: WealthPresenter) -> list[Card]:
        averages = {
            _("Average incomes"): self._balance.avg_incomes,
            _("Average expenses"): self._balance.avg_expenses,
        }
        cards = [
            StatCard(_("Money"), value=amount(wealth.money)),
            StatCard(_("Wealth"), value=amount(wealth.wealth)),
        ]

        if self._balance.is_coming:
            return cards + [EmptyStatCard(title) for title in averages]

        return cards + [
            StatCard(title, value=amount(figure)) for title, figure in averages.items()
        ]


def _profit_card(title: str, total: FundsTotal) -> Card:
    """A table's total profit or loss, empty at none (no rows, or a total of zero)."""
    if not total.profit_sum:
        return EmptyStatCard(title)

    return StatCard(
        title,
        value=_profit(total.profit_sum),
        note=percent(total.profit_proc),
    )


def _profit(cents: int) -> str:
    """Whole euros, but under 0,50 either way its cents, so it never reads "0": a
    money Card's figure that departs from `CARD_PLACES`."""
    places = CARD_PLACES
    if abs(cents) < 50:
        places = "2g"
    return amount(cents, places)


def funds_context(savings: FundsTable, pensions: FundsTable, saved_share: Card) -> dict:
    """Fondai's Cards (the Saved share, then each table's total profit) and its two
    tables, each with the Panel id and the column title it draws."""
    return {
        "cards": [
            saved_share,
            _profit_card(_("Fund profit"), savings.total_row),
            _profit_card(_("Pension profit"), pensions.total_row),
        ],
        "tables": [
            _funds_panel(savings, "savings", _("Fund")),
            _funds_panel(pensions, "pensions", _("Pension fund")),
        ],
    }


@dataclass(frozen=True)
class FundsPanel:
    """A funds table as `tab_funds.html` draws it, in its Panel."""

    id: str
    name_title: str
    title: str
    object_list: list
    total_row: FundsTotal


def _funds_panel(table: FundsTable, panel_id: str, name_title: str) -> FundsPanel:
    return FundsPanel(
        id=panel_id,
        name_title=name_title,
        title=table.title,
        object_list=table.object_list,
        total_row=table.total_row,
    )


def load_service(user: User, year: int, today: date) -> IndexContextBuilder:
    dto = IndexDataProvider(user, year).get_data()

    df = MakeDataFrame.for_year(year, dto.monthly_data, INDEX_COLUMNS)
    balance = YearBalance(data=df, amount_start=dto.amount_start, today=today)

    return IndexContextBuilder(
        balance=balance, accounts=accounts.load_service(user, year)
    )


@dataclass(frozen=True)
class MonthCharts:
    """Grafikai's two month charts: the year's incomes and expenses, month by month."""

    incomes: list[int]
    expenses: list[int]
    incomes_average: float
    expenses_average: float
    months_with_rows: frozenset[int]
    boundary: YearBoundary

    @classmethod
    def load(cls, user: User, year: int, today: date) -> "MonthCharts":
        data = IndexDataProvider(user, year).get_incomes_and_expenses()
        df = MakeDataFrame.for_year(year, data, (INCOMES, EXPENSES)).data
        boundary = YearBoundary(year, today)
        averages = BalanceBase(df).average_over(boundary.months_elapsed)
        return cls(
            df[INCOMES].to_list(),
            df[EXPENSES].to_list(),
            averages[INCOMES],
            averages[EXPENSES],
            frozenset(row["date"].month for row in data),
            boundary,
        )

    def context(self) -> dict:
        return {
            "categories": list(month_names().values()),
            "incomes": self._drawn(self.incomes),
            "incomes_title": _("Incomes"),
            "incomes_average": round(self.incomes_average),
            "expenses": self._drawn(self.expenses),
            "expenses_title": _("Expenses"),
            "expenses_average": round(self.expenses_average),
            "current_month": [
                self.boundary.is_current and month == self.boundary.today.month
                for month in MONTHS
            ],
            "balance_title": _("Balance"),
            "average_title": _("Average"),
            "so_far": _("so far"),
        }

    def _drawn(self, sums: list[int]) -> list[int | None]:
        """A month not yet reached is Highcharts' gap, unless it already holds rows."""
        return [
            figure
            if month <= self.boundary.months_elapsed or month in self.months_with_rows
            else None
            for month, figure in zip(MONTHS, sums, strict=True)
        ]


@dataclass(frozen=True)
class DebtSums:
    """A Debt type's row in the Debts table: its open debts and what came back."""

    title: str
    debt: int
    debt_return: int

    @property
    def remaining(self) -> int:
        return self.debt - self.debt_return


@dataclass(frozen=True)
class DebtsTable:
    """Apžvalga's Debts table: what is owed and what came back, whatever its year."""

    debts: dict[Debt.DebtType, DebtSums]

    @classmethod
    def load(cls, user: User) -> "DebtsTable":
        return cls(
            {
                debt_type: DebtSums(
                    debt_type.label, **DebtModelService(user, debt_type).sum_all()
                )
                for debt_type in Debt.DebtType
            }
        )

    def debts_context(self) -> list[DebtSums]:
        """A row per Debt type with a debt, Lend first, as Debts' own tabs."""
        debt_types = (Debt.DebtType.LEND, Debt.DebtType.BORROW)
        return [self.debts[d] for d in debt_types if self.debts[d].debt]
