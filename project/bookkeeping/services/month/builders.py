from dataclasses import asdict
from functools import cached_property
from operator import itemgetter

import polars as pl
from django.utils.translation import gettext as _

from ....core.lib.money_cells import (
    CARD_PLACES,
    PER_DAY_PLACES,
    euros,
    signed_euros,
)
from ....core.lib.stat_card import DeltaStatCard
from ....core.lib.table_columns import DATE, SAVINGS, TOTAL
from .dtos import CardFigures


class MonthTableBuilder:
    def __init__(self, expense_df: pl.DataFrame, saving_df: pl.DataFrame):
        self.df = self._build_table(expense_df, saving_df)

    def _build_table(
        self, expense_df: pl.DataFrame, saving_df: pl.DataFrame
    ) -> pl.DataFrame:
        has_expense_types = expense_df.shape[1] > 1

        if has_expense_types:
            expense_df = expense_df.with_columns(
                pl.sum_horizontal(pl.exclude(DATE)).alias(TOTAL)
            )

        return expense_df.join(
            saving_df, on=DATE, how="full", coalesce=True, nulls_equal=True
        ).sort(DATE)

    @cached_property
    def table(self) -> list[dict]:
        return self.df.to_dicts()

    @cached_property
    def total_row(self) -> dict:
        if self.df.is_empty() or self.df.shape[1] == 1:
            return {}
        return self.df.select(pl.exclude(DATE)).sum().to_dicts()[0]


class ChartBuilder:
    def __init__(self, targets: dict, totals: dict):
        self.totals = {k: v for k, v in totals.items() if k != TOTAL}
        self.targets = targets

    def build_plan_chart(self) -> dict:
        data = self._sort_chart_data()
        targets = [self.targets.get(entry["name"], 0) for entry in data]

        return {
            "categories": [self._title(entry["name"]) for entry in data],
            "target": targets,
            "targetTitle": _("Plan"),
            "fact": [
                {
                    "y": entry["y"],
                    "target": target,
                    "state": plan_chart_state(entry["y"], target),
                }
                for entry, target in zip(data, targets, strict=True)
            ],
            "factTitle": _("Fact"),
        }

    @staticmethod
    def _title(name: str) -> str:
        return _("Savings") if name == SAVINGS else name

    def _sort_chart_data(self) -> list[dict]:
        return sorted(
            [{"name": key, "y": val} for key, val in self.totals.items()],
            key=itemgetter("y"),
            reverse=True,
        )


def plan_chart_state(fact: int, plan: int) -> str:
    # whole cents, so a bar a cent over its plan is up to 110 %, never rounded within
    if fact <= plan:
        return "within"
    if 10 * fact <= 11 * plan:
        return "near"
    return "over"


def plan_fact_delta(fact: CardFigures, plan: CardFigures) -> dict:
    delta = CardFigures(
        income=fact.income - plan.income,
        saving=plan.saving - fact.saving,
        expense=plan.expense - fact.expense,
        per_day=plan.per_day - fact.per_day,
        balance=fact.balance - plan.balance,
    )

    return {"plan": asdict(plan), "fact": asdict(fact), "delta": asdict(delta)}


def plan_cards(figures: dict) -> list[DeltaStatCard]:
    plan = _("Plan").lower()
    rows = (
        (_("Incomes"), "income", CARD_PLACES),
        (_("Expenses"), "expense", CARD_PLACES),
        (_("Savings"), "saving", CARD_PLACES),
        (_("Per day"), "per_day", PER_DAY_PLACES),
        (_("Balance"), "balance", CARD_PLACES),
    )
    cards = []
    for title, row, places in rows:
        delta, sign = signed_euros(figures["delta"][row], places)
        cards.append(
            DeltaStatCard(
                title,
                value=euros(figures["fact"][row], places),
                note=f"{plan} {euros(figures['plan'][row], places)}",
                delta=delta,
                sign=sign,
            )
        )
    return cards
