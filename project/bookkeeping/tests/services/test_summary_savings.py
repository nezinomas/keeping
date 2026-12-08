from datetime import date

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from ....savings.services.model_services import SavingBalanceModelService
from ....savings.tests.factories import SavingBalanceFactory
from ...services.summary_savings import chart_keys_map, load_service, make_chart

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
LOAD_FUNDS = {"funds": DATA1, "shares": [], "pensions2": [], "pensions": []}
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


EXAMPLES = [
    ([DATA1], TODAY),
    ([DATA1], date(2000, 1, 1)),
    ([DATA1, DATA2], TODAY),
    ([DATA1, DATA2], date(2000, 1, 1)),
    ([DATA1, []], TODAY),
    ([[]], TODAY),
    ([[{"year": 1999, "incomes": 0, "profit": 500, "total": 0}]], TODAY),
    ([[{"year": 2010, "incomes": 1, "profit": 1, "total": 2}]], TODAY),
    ([[{"year": 2009, "incomes": 1, "profit": 0, "total": 1}]], TODAY),
]


def over_sources(test):
    for sources, today in EXAMPLES:
        test = example(sources=sources, today=today)(test)
    return settings(max_examples=20)(
        given(
            sources=st.lists(data_strategy, min_size=1, max_size=3),
            today=st.dates(date(1974, 1, 1), date(2050, 12, 31)),
        )(test)
    )


@over_sources
def test_chart_years_are_sorted_once_each(sources, today):
    years = make_chart("x", *sources, today=today)["categories"]

    assert years == sorted(set(years))


@over_sources
def test_chart_shows_no_year_after_today(sources, today):
    years = make_chart("x", *sources, today=today)["categories"]

    assert [year for year in years if year > today.year] == []


@over_sources
def test_chart_shows_every_year_paid_in_up_to_today(sources, today):
    paid = {
        row["year"]
        for source in sources
        for row in source
        if row["year"] <= today.year and row["total"]
    }

    years = make_chart("x", *sources, today=today)["categories"]

    assert sorted(paid - set(years)) == []


@over_sources
def test_chart_shows_no_year_that_holds_nothing(sources, today):
    actual = make_chart("x", *sources, today=today)

    shown = zip(actual["categories"], actual["total"], actual["profit"], strict=True)
    assert [year for year, total, profit in shown if not (total or profit)] == []


@over_sources
def test_chart_series_hold_one_value_a_year(sources, today):
    actual = make_chart("x", *sources, today=today)

    lengths = {key: len(actual[key]) for key in ("invested", "profit", "total", "proc")}
    assert lengths == dict.fromkeys(lengths, len(actual["categories"]))


@over_sources
def test_chart_sums_equal_the_sums_of_the_sources_up_to_today(sources, today):
    up_to_today = [
        row for source in sources for row in source if row["year"] <= today.year
    ]

    actual = make_chart("x", *sources, today=today)

    assert sum(actual["total"]) == sum(row["total"] for row in up_to_today)
    assert sum(actual["profit"]) == sum(row["profit"] for row in up_to_today)


@over_sources
def test_chart_is_the_same_for_merged_or_reordered_sources(sources, today):
    rows = [row for source in sources for row in source]
    actual = make_chart("x", *sources, today=today)

    assert make_chart("x", rows, today=today) == actual
    assert make_chart("x", *reversed(sources), today=today) == actual


@pytest.mark.parametrize(
    "today, sources, categories, invested, profit, total",
    [
        pytest.param(TODAY, [DATA1], [2000, 2001], [1, 2], [1, 2], [2, 4], id="one"),
        pytest.param(
            date(2000, 1, 1), [DATA1], [2000], [1], [1], [2], id="one_year_cut"
        ),
        pytest.param(
            TODAY, [DATA1, DATA2], [2000, 2001], [5, 7], [5, 7], [10, 14], id="two"
        ),
        pytest.param(
            date(2000, 1, 1), [DATA1, DATA2], [2000], [5], [5], [10], id="two_year_cut"
        ),
        pytest.param(
            TODAY,
            [DATA1, []],
            [2000, 2001],
            [1, 2],
            [1, 2],
            [2, 4],
            id="empty_second",
        ),
        pytest.param(TODAY, [[]], [], [], [], [], id="no_data"),
    ],
)
def test_chart_data_of_known_sources(
    today, sources, categories, invested, profit, total
):
    actual = make_chart("x", *sources, today=today)

    assert actual["categories"] == categories
    assert actual["invested"] == invested
    assert actual["profit"] == profit
    assert actual["total"] == total


def test_chart_keeps_a_year_whose_shown_rows_paid_nothing_in():
    actual = make_chart(
        "x",
        [{"year": 1999, "incomes": 0, "profit": 37000, "total": 37000}],
        today=TODAY,
    )

    assert actual["categories"] == [1999]
    assert actual["total"] == [37000]
    assert actual["proc"] == [0.0]


@pytest.mark.django_db
def test_chart_data_db1(main_user):
    SavingBalanceFactory(year=1999, incomes=0, profit_sum=0, market_value=0)
    SavingBalanceFactory(year=2000, incomes=1, profit_sum=1, market_value=2)
    SavingBalanceFactory(year=2001, incomes=2, profit_sum=2, market_value=4)

    qs = SavingBalanceModelService(main_user).sum_by_type()

    actual = make_chart("x", list(qs.filter(type="funds")), today=TODAY)

    assert actual["categories"] == [2000, 2001]
    assert actual["invested"] == [1, 2]
    assert actual["profit"] == [1, 2]
    assert actual["total"] == [2, 4]


@pytest.mark.parametrize(
    "data, records, expect, titles",
    [
        pytest.param(
            LOAD_FULL,
            12,
            [
                "funds",
                "shares",
                "funds_shares",
                "pensions",
                "pensions2",
                "funds_shares_pensions",
            ],
            [
                "Fondai",
                "Akcijos",
                "Fondai, Akcijos",
                "Pensijos III",
                "Pensijos II",
                "Fondai, Akcijos, Pensijos III",
            ],
            id="full",
        ),
        pytest.param(
            LOAD_FUNDS,
            6,
            ["funds", "funds_shares", "funds_shares_pensions"],
            ["Fondai", "Fondai, Akcijos", "Fondai, Akcijos, Pensijos III"],
            id="funds",
        ),
    ],
)
def test_load_service_template_variables(data, records, expect, titles):
    actual = load_service(data, chart_keys_map(), TODAY)

    assert actual["records"] == records
    assert actual["pointers"] == expect
    assert list(actual["charts"].keys()) == expect
    assert [chart["title"] for chart in actual["charts"].values()] == titles
