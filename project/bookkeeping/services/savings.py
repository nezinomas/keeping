from dataclasses import dataclass

from django.db.models import Sum
from django.utils.translation import gettext as _

from ...core.lib.money_cells import euros, percent
from ...core.lib.stat_card import Card, EmptyStatCard, StatCard
from ...incomes.services.model_services import IncomeModelService
from ...savings.models import SavingType
from ...savings.services.model_services import (
    SavingBalanceModelService,
    SavingModelService,
)
from ...transactions.services.model_services import SavingChangeModelService
from ..lib.balance_rows import NO_BASE_PERCENT
from ..lib.total_rows import FundsTotal, funds_total_row

FUND_TYPES = [t for t in SavingType.Types.values if t != SavingType.Types.PENSIONS]


@dataclass(frozen=True)
class FundsTable:
    """The Funds table or the Pensions table: its title, its balance rows and their
    Total row."""

    title: str
    object_list: list
    total_row: FundsTotal


def hidden_funds(rows) -> frozenset[int]:
    """Ids of the funds whose row shows no profit."""
    return frozenset(row.saving_type_id for row in rows if not row.shows_profit)


def table_total_row(user, year: int, types, rows, saving_rows) -> FundsTotal:
    """A funds table's Total row, its percent on a base that counts money switched
    between the table's funds of `types` once.

    `saving_rows` are the table's SavingBalance rows: a switch through one that shows
    no profit still counts (`hidden_funds`)."""
    switched_within = SavingChangeModelService(user).switched_within(
        year, types, hidden=hidden_funds(saving_rows)
    )
    return funds_total_row(rows, switched_within)


def saved_percent(savings: int, incomes: int) -> float:
    """The Savings as a percent of the incomes; no incomes, no base."""
    if not incomes:
        return NO_BASE_PERCENT
    # multiplied first: 9 / 2000 * 100 falls a hair short of its half
    return savings * 100 / incomes


def saved_share(savings_total: int, incomes_total: int, title: str) -> Card:
    """The year's savings under `title`, their share of its incomes as the note; no
    note with no incomes, and empty with no savings."""
    if not savings_total:
        return EmptyStatCard(title)

    value = euros(savings_total)
    if not incomes_total:
        return StatCard(title, value=value)

    return StatCard(
        title,
        value=value,
        note=percent(saved_percent(savings_total, incomes_total)),
    )


def _year_sum(service, year: int) -> int:
    return service.year(year).aggregate(Sum("price", default=0))["price__sum"]


def year_saved_share(user, year: int) -> Card:
    """Fondai's first Card: the year's savings against its incomes."""
    return saved_share(
        _year_sum(SavingModelService(user), year),
        _year_sum(IncomeModelService(user), year),
        _("Percentage of income saved"),
    )


def load_service(user, year: int) -> FundsTable:
    savings = list(SavingBalanceModelService(user).year_of_types(year, FUND_TYPES))
    return FundsTable(
        title=_("Funds"),
        object_list=savings,
        total_row=table_total_row(user, year, FUND_TYPES, savings, saving_rows=savings),
    )
