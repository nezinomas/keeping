import itertools
from datetime import date

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....core.lib.stat_card import EmptyStatCard, StatCard
from ...lib.span import ALL, FIVE, TEN
from ...services.summary_funds import (
    NO_SWITCHES,
    span_chart,
    tab_context,
    year_sums,
)

DATA1 = [
    {"year": 1999, "incomes": 0, "profit": 0, "total": 0},
    {"year": 2000, "incomes": 1, "profit": 1, "total": 2},
    {"year": 2001, "incomes": 2, "profit": 2, "total": 4},
]
DATA2 = [
    {"year": 1999, "incomes": 0, "profit": 0, "total": 0},
    {"year": 2000, "incomes": 4, "profit": 4, "total": 8},
    {"year": 2001, "incomes": 5, "profit": 5, "total": 10},
]
LOAD_FULL = {"funds": DATA1, "shares": DATA2, "pensions2": DATA1, "pensions": DATA2}
NO_ROWS = {"funds": [], "shares": [], "pensions2": [], "pensions": []}
LOAD_FUNDS = {**NO_ROWS, "funds": DATA1}
TODAY = date(2010, 1, 1)


data_strategy = st.lists(
    st.fixed_dictionaries(
        {
            "year": st.integers(min_value=1974, max_value=2050),
            "incomes": st.integers(min_value=0, max_value=1_000_000),
            "profit": st.integers(min_value=-1_000, max_value=1_000),
            "total": st.integers(min_value=0, max_value=1_000_000),
        }
    ),
    max_size=15,
)


def _funds_chart(data, span):
    charts = tab_context(data, TODAY, span)
    return next(chart for chart in charts["charts"] if chart["id"] == "funds")


def _sum_chart(*sources, today):
    """`sources` summed together, through the step that draws each of the Tab's charts."""
    sums = year_sums(itertools.chain.from_iterable(sources), NO_SWITCHES, today)
    return span_chart("x", sums, today.year, ALL)


def _years_sorted_once(sources, today):
    years = _sum_chart(*sources, today=today)["categories"]
    return years, sorted(set(years))


def _no_year_after_today(sources, today):
    years = _sum_chart(*sources, today=today)["categories"]
    return [year for year in years if year > today.year], []


def _every_year_paid_in_up_to_today(sources, today):
    paid = {
        row["year"]
        for source in sources
        for row in source
        if row["year"] <= today.year and row["total"]
    }
    years = _sum_chart(*sources, today=today)["categories"]
    return sorted(paid - set(years)), []


def _no_year_that_holds_nothing(sources, today):
    chart = _sum_chart(*sources, today=today)
    shown = zip(chart["categories"], chart["total"], chart["profit"], strict=True)
    return [year for year, total, profit in shown if not (total or profit)], []


def _sums_of_the_sources_up_to_today(sources, today):
    rows = [row for source in sources for row in source if row["year"] <= today.year]
    chart = _sum_chart(*sources, today=today)
    return (
        (sum(chart["total"]), sum(chart["profit"])),
        (sum(row["total"] for row in rows), sum(row["profit"] for row in rows)),
    )


def _same_reordered(sources, today):
    return (
        _sum_chart(*sources[::-1], today=today),
        _sum_chart(*sources, today=today),
    )


# what every chart keeps, whatever its sources and its today; A10: reordered sources
# draw the same chart
@pytest.mark.parametrize(
    "drawn",
    [
        pytest.param(_years_sorted_once, id="years_sorted_once"),
        pytest.param(_no_year_after_today, id="no_year_after_today"),
        pytest.param(_every_year_paid_in_up_to_today, id="every_year_paid_in"),
        pytest.param(_no_year_that_holds_nothing, id="no_year_holding_nothing"),
        pytest.param(_sums_of_the_sources_up_to_today, id="sums_of_the_sources"),
        pytest.param(_same_reordered, id="reordered"),
    ],
)
@given(
    sources=st.lists(data_strategy, min_size=1, max_size=3),
    today=st.dates(date(1974, 1, 1), date(2050, 12, 31)),
)
@example(sources=[DATA1], today=TODAY)
@example(sources=[DATA1], today=date(2000, 1, 1))
@example(sources=[DATA1, DATA2], today=TODAY)
@example(sources=[DATA1, DATA2], today=date(2000, 1, 1))
@example(sources=[[]], today=TODAY)
@example(
    sources=[[{"year": 1999, "incomes": 0, "profit": 500, "total": 0}]], today=TODAY
)
@example(sources=[[{"year": 2010, "incomes": 1, "profit": 1, "total": 2}]], today=TODAY)
@example(sources=[[{"year": 2009, "incomes": 1, "profit": 0, "total": 1}]], today=TODAY)
def test_a_chart_keeps_what_every_chart_keeps(drawn, sources, today):
    actual, expected = drawn(sources, today)

    assert actual == expected


@pytest.mark.parametrize(
    "today, sources, expected",
    [
        pytest.param(
            TODAY,
            [DATA1],
            ([2000, 2001], [1, 2], [1, 2], [2, 4], [100.0, 100.0]),
            id="one",
        ),
        pytest.param(
            date(2000, 1, 1),
            [DATA1],
            ([2000], [1], [1], [2], [100.0]),
            id="one_year_cut",
        ),
        pytest.param(
            TODAY,
            [DATA1, DATA2],
            ([2000, 2001], [5, 7], [5, 7], [10, 14], [100.0, 100.0]),
            id="two",
        ),
        pytest.param(
            date(2000, 1, 1),
            [DATA1, DATA2],
            ([2000], [5], [5], [10], [100.0]),
            id="two_year_cut",
        ),
        # a year whose shown rows paid nothing in is kept, its % the empty mark
        pytest.param(
            TODAY,
            [[{"year": 1999, "incomes": 0, "profit": 37000, "total": 37000}]],
            ([1999], [0], [37000], [37000], [0.0]),
            id="paid_nothing_in",
        ),
        # the % to one place
        pytest.param(
            TODAY,
            [[{"year": 2000, "incomes": 300, "profit": 100, "total": 400}]],
            ([2000], [300], [100], [400], [33.3]),
            id="a_third",
        ),
        # an exact half goes away from zero, as the Card's; 2,246 % is rounded once
        pytest.param(
            TODAY,
            [
                [
                    {
                        "year": 2000,
                        "incomes": 100_000,
                        "profit": 2_250,
                        "total": 102_250,
                    },
                    {
                        "year": 2001,
                        "incomes": 100_000,
                        "profit": -2_250,
                        "total": 97_750,
                    },
                    {
                        "year": 2002,
                        "incomes": 100_000,
                        "profit": 2_246,
                        "total": 102_246,
                    },
                ]
            ],
            (
                [2000, 2001, 2002],
                [100_000, 100_000, 100_000],
                [2_250, -2_250, 2_246],
                [102_250, 97_750, 102_246],
                [2.3, -2.3, 2.2],
            ),
            id="halves_and_rounded_once",
        ),
    ],
)
def test_chart_data_of_known_sources(today, sources, expected):
    actual = _sum_chart(*sources, today=today)

    keys = ("categories", "invested", "profit", "total", "proc")
    assert tuple(actual[key] for key in keys) == expected


def test_a_chart_of_no_years_draws_nothing():
    assert _sum_chart([], today=TODAY) == {
        "title": "x",
        "categories": [],
        "invested": [],
        "profit": [],
        "total": [],
        "proc": [],
        "invested_shown": [],
        "profit_shown": [],
        "loss": [],
        "states": [],
    }


CHARTS = (
    ("funds_shares", "Fondai, Akcijos"),
    ("funds_shares_pensions", "Fondai, Akcijos, Pensijos III"),
    ("funds", "Fondai"),
    ("shares", "Akcijos"),
    ("pensions", "Pensijos III"),
    ("pensions2", "Pensijos II"),
)


def _six(*years):
    """The six charts in their places, each with its count of years."""
    return [(*chart, count) for chart, count in zip(CHARTS, years, strict=True)]


def _placed(context):
    return [
        (chart["id"], chart["title"], len(chart["categories"]))
        for chart in context["charts"]
    ]


def _legends(context):
    return [
        chart["id"] for chart in context["chart_funds"]["charts"] if chart["legend"]
    ]


# each group in its place, an empty one too, the first chart two added up (Q20.1);
# records while any group has rows, whatever the Span; one legend, the first chart's
@pytest.mark.parametrize(
    "data, span, read, expected",
    [
        pytest.param(LOAD_FULL, ALL, _placed, _six(2, 2, 2, 2, 2, 2), id="placed-full"),
        pytest.param(
            LOAD_FUNDS, ALL, _placed, _six(2, 2, 2, 0, 0, 0), id="placed-funds"
        ),
        pytest.param(
            {**NO_ROWS, "pensions2": DATA1},
            ALL,
            _placed,
            _six(0, 0, 0, 0, 0, 2),
            id="placed-pensions2_alone",
        ),
        pytest.param(
            NO_ROWS, ALL, _placed, _six(0, 0, 0, 0, 0, 0), id="placed-no_rows"
        ),
        # Fondai and Akcijos added up: 2 + 8 and 4 + 10
        pytest.param(
            LOAD_FULL,
            ALL,
            lambda c: c["charts"][0]["total"],
            [10, 14],
            id="totals-funds_and_shares",
        ),
        pytest.param(
            {**NO_ROWS, "pensions2": DATA1},
            ALL,
            lambda c: c["records"],
            True,
            id="records-pensions2_alone",
        ),
        # rows in 2000 and 2001 alone, the Span 2006-2010
        pytest.param(
            LOAD_FUNDS, FIVE, lambda c: c["records"], True, id="records-before_the_span"
        ),
        pytest.param(NO_ROWS, ALL, lambda c: c["records"], False, id="records-no_rows"),
        pytest.param(LOAD_FUNDS, ALL, _legends, ["funds_shares"], id="legend-funds"),
        pytest.param(
            {**NO_ROWS, "pensions2": DATA1},
            ALL,
            _legends,
            ["pensions2"],
            id="legend-pensions2_alone",
        ),
        pytest.param(NO_ROWS, ALL, _legends, [], id="legend-no_rows"),
    ],
)
def test_the_tab_context_holds_what_the_tab_draws(data, span, read, expected):
    assert read(tab_context(data, TODAY, span)) == expected


PARTS = ("invested", "invested_shown", "profit_shown", "loss", "total", "states")


def _parts(chart, year, keys=PARTS):
    i = chart["categories"].index(year)
    return {key: chart[key][i] for key in keys}


# A2 (Q33): a bar is its Value: Invested shown under Profit, a loss year's fill
# stopped at the Value and the money gone above it; a part that is not there is 0
@pytest.mark.parametrize(
    "row, expected",
    [
        pytest.param(
            {"incomes": 100_000, "profit": 30_000, "total": 130_000},
            (100_000, 100_000, 30_000, 0, 130_000, "profit"),
            id="profit",
        ),
        # Fondai 2018 in the dev database
        pytest.param(
            {"incomes": 674_471, "profit": -52_571, "total": 621_900},
            (674_471, 621_900, 0, 52_571, 621_900, "loss"),
            id="loss",
        ),
        pytest.param(
            {"incomes": 50_000, "profit": 0, "total": 50_000},
            (50_000, 50_000, 0, 0, 50_000, "even"),
            id="break_even",
        ),
        # a cent of profit is a profit
        pytest.param(
            {"incomes": 0, "profit": 1, "total": 1},
            (0, 0, 1, 0, 1, "profit"),
            id="nothing_invested",
        ),
        # Q07.2: sold for more than was paid in, nothing drawn under the axis, the
        # invested money kept for the tooltip
        pytest.param(
            {"incomes": -20_000, "profit": 50_000, "total": 30_000},
            (-20_000, 0, 30_000, 0, 30_000, "profit"),
            id="invested_below_zero",
        ),
    ],
)
def test_a_years_bar_is_drawn_from_its_parts(row, expected):
    chart = _sum_chart([{"year": 2009, **row}], today=TODAY)

    assert _parts(chart, 2009) == dict(zip(PARTS, expected, strict=True))


# eleven years, 2000 to 2010: 2000-2002 a loss, 2003 even, then a profit
ELEVEN_YEARS = [
    {
        "year": year,
        "incomes": (year - 1999) * 1_000,
        "profit": (year - 2003) * 100,
        "total": (year - 1999) * 1_000 + (year - 2003) * 100,
    }
    for year in range(2000, 2011)
]


# A5, C8: a Span keeps its years, a chart short of them what it has, each year drawn
# as at every Span; the funds chart cut too when every group has rows
@pytest.mark.parametrize(
    "data, span, years",
    [
        pytest.param(
            {**NO_ROWS, "funds": ELEVEN_YEARS}, FIVE, list(range(2006, 2011)), id="five"
        ),
        pytest.param(
            {**NO_ROWS, "funds": ELEVEN_YEARS}, TEN, list(range(2001, 2011)), id="ten"
        ),
        pytest.param(
            {**NO_ROWS, "funds": ELEVEN_YEARS[-2:]}, TEN, [2009, 2010], id="ten_short"
        ),
        pytest.param(
            dict.fromkeys(NO_ROWS, ELEVEN_YEARS),
            FIVE,
            list(range(2006, 2011)),
            id="five_every_group",
        ),
    ],
)
def test_a_span_keeps_its_years_each_drawn_as_at_every_span(data, span, years):
    every_year = _funds_chart(data, ALL)
    figures = (*PARTS, "profit", "proc")

    chart = _funds_chart(data, span)

    assert [_parts(chart, year, figures) for year in chart["categories"]] == [
        _parts(every_year, year, figures) for year in years
    ]


def _cards(year=TODAY.year, span=ALL, switched=NO_SWITCHES, earlier=(), **sources):
    """The Cards of one year's row in each named source, after the Funds rows of
    `earlier`, each (year, row)."""
    data = {
        **NO_ROWS,
        **{key: [{"year": year, **row}] for key, row in sources.items()},
    }
    data["funds"] = [{"year": when, **row} for when, row in earlier] + data["funds"]
    return tab_context(data, TODAY, span, {"funds_shares_pensions": switched})["cards"]


def _card_row(value, invested, profit, notes=("2010", "2010"), explanation=()):
    value_note, invested_note = notes
    return [
        StatCard("Vertė", value=value, note=value_note, explanation=explanation),
        StatCard(
            "Investuota", value=invested, note=invested_note, explanation=explanation
        ),
        profit,
    ]


ABOVE = {"incomes": 100_000, "profit": 30_000, "total": 130_000}


# A4 (Q8, Q10, Q29, Q40): the sum chart's last year with rows, whole euros, and its
# change from the calendar year before; Pelnas is Fondai's profit Card
@pytest.mark.parametrize(
    "seed, expected",
    [
        pytest.param(
            dict(funds=ABOVE),
            _card_row("1.300", "1.000", StatCard("Pelnas", value="300", note="30,0%")),
            id="above",
        ),
        pytest.param(
            dict(funds={"incomes": 100_000, "profit": -30_000, "total": 70_000}),
            _card_row("700", "1.000", StatCard("Pelnas", value="-300", note="-30,0%")),
            id="below",
        ),
        # 2,246 %: two decimals first would read 2,3%
        pytest.param(
            dict(funds={"incomes": 100_000, "profit": 2_246, "total": 102_246}),
            _card_row("1.022", "1.000", StatCard("Pelnas", value="22", note="2,2%")),
            id="rounded_once",
        ),
        # an exact half of a tenth, away from zero as every other percent
        pytest.param(
            dict(funds={"incomes": 100_000, "profit": -2_250, "total": 97_750}),
            _card_row("978", "1.000", StatCard("Pelnas", value="-23", note="-2,3%")),
            id="half_a_tenth_below",
        ),
        pytest.param(
            dict(funds={"incomes": 100_000, "profit": 30, "total": 100_030}),
            _card_row("1.000", "1.000", StatCard("Pelnas", value="0,30", note="0,0%")),
            id="under_half_a_euro",
        ),
        pytest.param(
            dict(funds={"incomes": 100_000, "profit": 0, "total": 100_000}),
            _card_row("1.000", "1.000", EmptyStatCard("Pelnas")),
            id="zero_profit",
        ),
        pytest.param(
            dict(funds={"incomes": 0, "profit": 20_000, "total": 20_000}),
            _card_row("200", "0", StatCard("Pelnas", value="200", note="0,0%")),
            id="nothing_invested",
        ),
        pytest.param(
            dict(),
            [
                EmptyStatCard("Vertė"),
                EmptyStatCard("Investuota"),
                EmptyStatCard("Pelnas"),
            ],
            id="no_rows",
        ),
        pytest.param(
            dict(year=TODAY.year - 1, funds=ABOVE),
            _card_row(
                "1.300",
                "1.000",
                StatCard("Pelnas", value="300", note="30,0% (2009)"),
                notes=("2009", "2009"),
            ),
            id="a_last_year_before_the_running_one",
        ),
        pytest.param(
            dict(funds={"incomes": -20_000, "profit": 20_000, "total": 0}),
            _card_row("0", "-200", StatCard("Pelnas", value="200", note="0,0%")),
            id="all_sold",
        ),
        # Q40: rows whose Value is 0 and no profit: whole zeros, no Pelnas
        pytest.param(
            dict(funds={"incomes": 0, "profit": 0, "total": 0}),
            _card_row("0", "0", EmptyStatCard("Pelnas")),
            id="nothing_left",
        ),
        # the last of two years, not the first
        pytest.param(
            dict(
                earlier=[
                    (2009, {"incomes": 100_000, "profit": -30_000, "total": 70_000})
                ],
                funds=ABOVE,
            ),
            _card_row(
                "1.300",
                "1.000",
                StatCard("Pelnas", value="300", note="30,0%"),
                notes=("+600", "0"),
                explanation=("Pokytis per 2010 metus",),
            ),
            id="the_last_of_two_years",
        ),
        # 1.301 less 6.000: a half rounds before the change is taken, not after
        pytest.param(
            dict(
                earlier=[
                    (2009, {"incomes": 500_000, "profit": 100_000, "total": 600_000})
                ],
                funds={"incomes": 100_000, "profit": 30_050, "total": 130_050},
            ),
            _card_row(
                "1.301",
                "1.000",
                StatCard("Pelnas", value="301", note="30,1%"),
                notes=("-4.699", "-4.000"),
                explanation=("Pokytis per 2010 metus",),
            ),
            id="a_fall",
        ),
        # 1.300 less 701, the earlier year's half rounded first too
        pytest.param(
            dict(
                year=2009,
                earlier=[
                    (2008, {"incomes": 60_000, "profit": 10_050, "total": 70_050})
                ],
                funds=ABOVE,
            ),
            _card_row(
                "1.300",
                "1.000",
                StatCard("Pelnas", value="300", note="30,0% (2009)"),
                notes=("+599", "+400"),
                explanation=("Pokytis per 2009 metus",),
            ),
            id="a_change_before_the_running_year",
        ),
        # the row before is not the year before
        pytest.param(
            dict(
                earlier=[
                    (2008, {"incomes": 60_000, "profit": 10_000, "total": 70_000})
                ],
                funds=ABOVE,
            ),
            _card_row("1.300", "1.000", StatCard("Pelnas", value="300", note="30,0%")),
            id="a_gap_year",
        ),
        # 201 less 100, where the cents' difference reads +100
        pytest.param(
            dict(
                earlier=[(2009, {"incomes": 10_040, "profit": 0, "total": 10_040})],
                funds={"incomes": 20_060, "profit": 0, "total": 20_060},
            ),
            _card_row(
                "201",
                "201",
                EmptyStatCard("Pelnas"),
                notes=("+101", "+101"),
                explanation=("Pokytis per 2010 metus",),
            ),
            id="the_change_of_the_drawn_figures",
        ),
        # the sum of the three groups, Pensijos II left out
        pytest.param(
            dict(
                funds=ABOVE,
                shares={"incomes": 50_000, "profit": 10_000, "total": 60_000},
                pensions={"incomes": 20_000, "profit": -5_000, "total": 15_000},
                pensions2={"incomes": 900_000, "profit": 1_000, "total": 901_000},
            ),
            _card_row("2.050", "1.700", StatCard("Pelnas", value="350", note="20,6%")),
            id="the_sum_chart",
        ),
        # the percent the sum chart draws: a switch within it off its base
        pytest.param(
            dict(switched={TODAY.year: 40_000}, funds=ABOVE),
            _card_row("1.300", "1.000", StatCard("Pelnas", value="300", note="50,0%")),
            id="switched",
        ),
        # Q40: the Cards do not follow the Span
        pytest.param(
            dict(year=2001, span=FIVE, funds=ABOVE),
            _card_row(
                "1.300",
                "1.000",
                StatCard("Pelnas", value="300", note="30,0% (2001)"),
                notes=("2001", "2001"),
            ),
            id="a_year_before_the_span",
        ),
    ],
)
def test_the_cards_read_the_sum_charts_last_year_with_rows(seed, expected):
    assert _cards(**seed) == expected
