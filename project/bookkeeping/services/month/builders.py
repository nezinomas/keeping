from dataclasses import asdict
from datetime import date
from functools import cached_property
from operator import itemgetter

import polars as pl
from django.utils.translation import gettext as _

from ....core.lib.money_cells import (
    CARD_PLACES,
    PER_DAY_PLACES,
    drawn_cents,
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

    def build_last_year_chart(
        self,
        this_year: pl.DataFrame,
        last_year: pl.DataFrame,
        state: str,
        year: int,
        day: int,
    ) -> dict:
        names = [entry["name"] for entry in self._sort_chart_data()]
        last_year_whole = _sums(last_year, names)
        chart = {
            "categories": [self._title(name) for name in names],
            "thisYear": _sums(this_year, names),
            "lastYear": last_year_whole,
            "lastYearWhole": [],
            "state": state,
            "year": year,
            "lastYearNumber": year - 1,
            "thisYearTitle": str(year),
            "lastYearTitle": str(year - 1),
        }
        if state == COMING_MONTH:
            return chart | {"thisYear": []}
        if state != TODAYS_MONTH:
            return chart

        to_day = _("%(year)s to day %(day)s")
        return chart | {
            "thisYear": _sums(_to_day(this_year, day), names),
            "lastYear": _sums(_to_day(last_year, day), names),
            "lastYearWhole": last_year_whole,
            "day": day,
            "thisYearTitle": to_day % {"year": year, "day": day},
            "lastYearTitle": to_day % {"year": year - 1, "day": day},
            "wholeMonthTitle": _("%(year)s, whole month") % {"year": year - 1},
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


def _to_day(frame: pl.DataFrame, day: int) -> pl.DataFrame:
    return frame.filter(pl.col(DATE).dt.day() <= day)


def _sums(frame: pl.DataFrame, names: list[str]) -> list[int]:
    return [frame[name].sum() if name in frame.columns else 0 for name in names]


def plan_chart_state(fact: int, plan: int) -> str:
    # whole cents, so a bar a cent over its plan is up to 110 %, never rounded within
    if fact <= plan:
        return "within"
    if 10 * fact <= 11 * plan:
        return "near"
    return "over"


PAST_MONTH = "past"
TODAYS_MONTH = "today"
COMING_MONTH = "coming"


def month_state(year: int, month: int, today: date) -> str:
    shown, now = (year, month), (today.year, today.month)
    if now < shown:
        return COMING_MONTH
    if now > shown:
        return PAST_MONTH
    return TODAYS_MONTH


def build_free_money_chart(
    spending: list[dict], avg_per_day: float, state: str, today: date
) -> dict:
    fact = [row["real"] for row in spending if row["date"] <= today]
    chart = {
        "plan": [row["teoretical"] for row in spending],
        "fact": fact,
        "state": state,
        "projection": [],
        "factTitle": _("Fact"),
        "planTitle": _("Plan"),
        "todayTitle": _("Today"),
    }
    if state != TODAYS_MONTH:
        return chart

    chart["today"] = today.day
    days_left = len(spending) - today.day
    if days_left:
        chart["projection"] = [
            {"x": today.day, "y": fact[-1]},
            {"x": len(spending), "y": fact[-1] - avg_per_day * days_left},
        ]
    return chart


# each Plan Card's figures round at its row's places: Per dieną one decimal, the rest
# whole euros
ROW_PLACES = {
    "income": CARD_PLACES,
    "expense": CARD_PLACES,
    "saving": CARD_PLACES,
    "per_day": PER_DAY_PLACES,
    "balance": CARD_PLACES,
}


def plan_fact_delta(fact: CardFigures, plan: CardFigures) -> dict:
    drawn_fact, drawn_plan = (
        {row: drawn_cents(cents, ROW_PLACES[row]) for row, cents in asdict(f).items()}
        for f in (fact, plan)
    )
    # each difference turned so above zero is the good side
    delta = CardFigures(
        income=drawn_fact["income"] - drawn_plan["income"],
        saving=drawn_plan["saving"] - drawn_fact["saving"],
        expense=drawn_plan["expense"] - drawn_fact["expense"],
        per_day=drawn_plan["per_day"] - drawn_fact["per_day"],
        balance=drawn_fact["balance"] - drawn_plan["balance"],
    )

    return {"plan": asdict(plan), "fact": asdict(fact), "delta": asdict(delta)}


def plan_cards(figures: dict) -> list[DeltaStatCard]:
    plan = _("Plan").lower()
    rows = (
        (_("Incomes"), "income"),
        (_("Expenses"), "expense"),
        (_("Savings"), "saving"),
        (_("Per day"), "per_day"),
        (_("Balance"), "balance"),
    )
    cards = []
    for title, row in rows:
        places = ROW_PLACES[row]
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
