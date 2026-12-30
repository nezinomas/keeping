import itertools
from collections import defaultdict
from collections.abc import Mapping
from datetime import date
from types import MappingProxyType
from typing import NamedTuple

import polars as pl
from django.utils.translation import gettext as _

from ...core.lib.money_cells import (
    CARD_PLACES,
    PERCENT_PLACES,
    drawn_cents,
    euros,
    percent,
    rounded,
    signed_euros,
)
from ...core.lib.stat_card import Card, EmptyStatCard, StatCard
from ...pensions.services.model_services import PensionBalanceModelService
from ...savings.models import SavingBalance, SavingType
from ...savings.services.model_services import SavingBalanceModelService
from ...transactions.services.model_services import SavingChangeModelService
from ..lib.balance_rows import NO_BASE_PERCENT
from ..lib.profit_card import profit_card
from ..lib.span import AnySpan

NO_SWITCHES = MappingProxyType({})
# pensions II are a separate model with no switches
SWITCHABLE = set(SavingType.Types.values)


# the sum of the three groups, drawn second and read by the Cards
SUM = "funds_shares_pensions"
# past this many years in any chart drawn, a pair's bars thin and drop their Values:
# the Tab draws its charts one a row (Q20.2)
PAIRED_YEARS = 15


def year_sums(data, switched: Mapping[int, int], today: date) -> pl.DataFrame:
    """Each year up to `today`'s with rows, its sums, its invested money and the % of
    its profit; a year whose rows sum to nothing too."""
    df = pl.DataFrame(data)
    if df.is_empty():
        return df

    base = pl.col.incomes - pl.col.year.replace_strict(switched, default=0)
    return (
        df.lazy()
        .group_by(pl.col.year)
        .agg([pl.col.incomes.sum(), pl.col.profit.sum(), pl.col.total.sum()])
        .with_columns((pl.col.total - pl.col.profit).alias("invested"))
        .filter(pl.col.year <= today.year)
        .with_columns(
            # unrounded: the chart and the Card each round it once
            proc=pl.when(base > 0)
            .then((pl.col.profit * 100) / base)
            .otherwise(NO_BASE_PERCENT)
        )
        .sort(pl.col.year)
    ).collect()


def _shown(sums: pl.DataFrame) -> pl.DataFrame:
    """The years a chart draws: those holding money or a profit."""
    if sums.is_empty():
        return sums
    return sums.filter((pl.col.total != 0) | (pl.col.profit != 0))


# a chart's series by the column each is read from
CHART_SERIES = {
    "categories": "year",
    "invested": "invested",
    "profit": "profit",
    "total": "total",
    "proc": "proc",
    "invested_shown": "invested_shown",
    "profit_shown": "profit_shown",
    "loss": "loss",
    "states": "states",
}


def _chart(title: str, sums: pl.DataFrame) -> dict:
    """Each year's sums, and the three parts its bar is drawn from: Invested shown
    under Profit, up to the Value, and the Loss, the invested money gone, above it;
    a part not there is 0. Invested below 0 draws nothing under the axis (Q07.2)."""
    chart = {"title": title}
    if sums.is_empty():
        return chart | dict.fromkeys(CHART_SERIES, [])

    invested_shown = pl.min_horizontal(
        pl.max_horizontal(pl.col.invested, 0), pl.col.total
    )
    parts = sums.with_columns(invested_shown=invested_shown).with_columns(
        profit_shown=pl.col.total - pl.col.invested_shown,
        loss=pl.max_horizontal(pl.col.invested - pl.col.total, 0),
        states=pl.when(pl.col.profit > 0)
        .then(pl.lit("profit"))
        .when(pl.col.profit < 0)
        .then(pl.lit("loss"))
        .otherwise(pl.lit("even")),
    )
    series = {key: parts[column].to_list() for key, column in CHART_SERIES.items()}
    proc = [float(rounded(figure, PERCENT_PLACES)) for figure in series["proc"]]
    return chart | series | {"proc": proc}


class ChartKeys(NamedTuple):
    title: str
    keys: list

    @property
    def pointer(self) -> str:
        return "_".join(self.keys)


def chart_keys_map():
    return [
        ChartKeys(f"{_('Funds')}, {_('Shares')}", ["funds", "shares"]),
        ChartKeys(
            f"{_('Funds')}, {_('Shares')}, {_('Pensions')} III",
            ["funds", "shares", "pensions"],
        ),
        ChartKeys(_("Funds"), ["funds"]),
        ChartKeys(_("Shares"), ["shares"]),
        ChartKeys(f"{_('Pensions')} III", ["pensions"]),
        ChartKeys(f"{_('Pensions')} II", ["pensions2"]),
    ]


def get_data(user):
    data = {
        saving_type: list(
            SavingBalanceModelService(user).sum_by_type().filter(type=saving_type)
        )
        for saving_type in ("funds", "shares", "pensions")
    }
    data["pensions2"] = list(PensionBalanceModelService(user).sum_by_year())

    return data


def hidden_by_year(user) -> dict[int, frozenset[int]]:
    """Per year, the funds whose row shows no profit."""
    rows = (
        SavingBalanceModelService(user)
        .objects.exclude(SavingBalance.shows_profit_q())
        .values_list("year", "saving_type_id")
    )
    hidden = defaultdict(set)
    for year, fund in rows:
        hidden[year].add(fund)
    return {year: frozenset(funds) for year, funds in hidden.items()}


def switched_by_group(user, data: dict) -> dict[str, dict[int, int]]:
    """Per chart pointer and year, the money switched within the group's types,
    which the % takes off its base as the funds table does."""
    service = SavingChangeModelService(user)
    hidden = hidden_by_year(user)
    switched = {}
    for chart_keys in chart_keys_map():
        if not set(chart_keys.keys) <= SWITCHABLE & data.keys():
            continue
        years = {row["year"] for key in chart_keys.keys for row in data[key]}
        switched[chart_keys.pointer] = service.switched_within_years(
            years, chart_keys.keys, hidden
        )
    return switched


def _names() -> dict:
    return {
        "value": _("Value"),
        "invested": _("Invested"),
        "profit": _("Profit"),
        "loss": _("Loss"),
    }


def _change_card(title: str, sums: pl.DataFrame, column: str) -> StatCard:
    """The last year's `column`, its change from the calendar year before in the note
    and explained; with no row for that year, the last year alone."""
    last = sums.row(-1, named=True)
    year, value = last["year"], euros(last[column])
    before = sums.filter(pl.col.year == year - 1)[column]
    if before.is_empty():
        return StatCard(title, value=value, note=str(year))

    change, _sign = signed_euros(
        drawn_cents(last[column], CARD_PLACES) - drawn_cents(before.item(), CARD_PLACES)
    )
    explanation = _("Change during %(year)s") % {"year": year}
    return StatCard(title, value=value, note=change, explanation=(explanation,))


def cards(sums: pl.DataFrame, running: int) -> list[Card]:
    """*Vertė*, *Investuota* and *Pelnas* of the last year with rows, whatever the
    Span; *Pelnas*' note names that year when it is not the running one (Q40, Q07.1)."""
    names = _names()
    if sums.is_empty():
        return [EmptyStatCard(names[key]) for key in ("value", "invested", "profit")]

    last = sums.row(-1, named=True)
    profit_note = percent(last["proc"])
    if last["year"] != running:
        profit_note = f"{profit_note} ({last['year']})"

    return [
        _change_card(names["value"], sums, "total"),
        _change_card(names["invested"], sums, "invested"),
        profit_card(names["profit"], last["profit"], profit_note),
    ]


def span_chart(title: str, sums: pl.DataFrame, running: int, span: AnySpan) -> dict:
    """One group's chart: its years holding money or a profit, cut to `span`."""
    shown = _shown(sums)
    if not shown.is_empty():
        kept = span.cut(shown["year"], running)
        shown = shown.filter(pl.col.year.is_in(kept))
    return _chart(title, shown)


def tab_context(
    data, today: date, span: AnySpan, switched: Mapping = NO_SWITCHES
) -> dict:
    """The six charts, the two groups first, each cut to `span` once its years are
    summed, and the Cards of the sum; the legend on the first chart drawn; paired
    while no chart draws more than `PAIRED_YEARS` years."""
    charts, sums_of, records = [], {}, False
    for chart_keys in chart_keys_map():
        sums = year_sums(
            itertools.chain.from_iterable(data[key] for key in chart_keys.keys),
            switched.get(chart_keys.pointer, NO_SWITCHES),
            today,
        )
        sums_of[chart_keys.pointer] = sums
        records = records or not _shown(sums).is_empty()
        chart = span_chart(chart_keys.title, sums, today.year, span)
        charts.append({"id": chart_keys.pointer, **chart})

    drawn = [chart for chart in charts if chart["categories"]]
    return {
        "records": records,
        "charts": charts,
        "paired": max(len(chart["categories"]) for chart in charts) <= PAIRED_YEARS,
        "chart_funds": {
            "names": _names(),
            "charts": [{**chart, "legend": i == 0} for i, chart in enumerate(drawn)],
        },
        "cards": cards(sums_of[SUM], today.year),
    }


def load_service(user, today: date, span: AnySpan) -> dict:
    data = get_data(user)
    return tab_context(data, today, span, switched=switched_by_group(user, data))
