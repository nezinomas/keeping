from datetime import date
from types import SimpleNamespace
from typing import cast

import pytest

from ....accounts.tests.factories import AccountFactory
from ....core.lib.stat_card import EmptyStatCard, StatCard
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....savings.tests.factories import SavingTypeFactory
from ...lib.span import ALL, FIVE, TEN
from ...services.summary_savings_and_incomes import Data, Service
from ..signals.helpers import buy

YEARS = [1999, 2000, 2001]
RUNNING = 2001

I99, I00, I01 = (
    {"year": 1999, "sum": 10},
    {"year": 2000, "sum": 11},
    {"year": 2001, "sum": 12},
)
S99, S00, S01 = (
    {"year": 1999, "sum": 20},
    {"year": 2000, "sum": 21},
    {"year": 2001, "sum": 22},
)


@pytest.mark.django_db
def test_data_sums_the_users_own_incomes_and_savings_by_year(main_user, second_user):
    day = date(1998, 1, 1)
    theirs = {"title": "Theirs", "journal": second_user.journal}
    account = AccountFactory(**theirs)
    IncomeFactory(date=day, price=200)
    IncomeFactory(
        date=day,
        price=1000,
        income_type=IncomeTypeFactory(**theirs),
        account=account,
    )
    buy(SavingTypeFactory(), 30, when=day)
    buy(SavingTypeFactory(**theirs), 4000, when=day, account=account)
    data = Data(main_user)

    assert [
        [(row["year"], row["sum"]) for row in rows]
        for rows in (data.incomes, data.savings)
    ] == [[(1998, 200)], [(1998, 30)]]


def _service(incomes, savings, years=YEARS):
    data = cast(Data, SimpleNamespace(incomes=incomes, savings=savings))
    return Service(data, years)


def _figures(rows):
    """Each row but its share, and the shares apart, as a share is a float."""
    return (
        [(row.year, row.incomes, row.savings, row.has_incomes) for row in rows],
        [row.share for row in rows],
    )


# a row per year: its incomes, its savings, their share and whether it earned (Q39);
# a year with no rows is a row too, its sums 0
@pytest.mark.parametrize(
    "incomes, savings, expected",
    [
        pytest.param(
            [I99, I00, I01],
            [S99, S00, S01],
            (
                [
                    (1999, 10, 20, True),
                    (2000, 11, 21, True),
                    (2001, 12, 22, True),
                ],
                pytest.approx([200, 190.91, 183.33], 0.01),
            ),
            id="saved",
        ),
        pytest.param(
            [I99, I01],
            [],
            (
                [
                    (1999, 10, 0, True),
                    (2000, 0, 0, False),
                    (2001, 12, 0, True),
                ],
                [0.0, 0.0, 0.0],
            ),
            id="incomes_alone",
        ),
        pytest.param(
            [I99],
            [S99, S00],
            (
                [
                    (1999, 10, 20, True),
                    (2000, 0, 21, False),
                    (2001, 0, 0, False),
                ],
                [200, 0.0, 0.0],
            ),
            id="savings_with_no_incomes",
        ),
    ],
)
def test_a_year_row_holds_its_sums_their_share_and_if_it_earned(
    incomes, savings, expected
):
    rows = _service(incomes, savings).chart_data(ALL, RUNNING)

    assert _figures(rows) == expected


# B32: each year's (incomes, savings), then its share on the bar and in the tooltip
SHARE_YEARS = [
    # 77.000 / 3.200 = 24,0625 %
    ((1996, 320_000, 77_000), ("24%", "24,1%")),
    ((1997, 100_000, 0), ("", "")),
    ((1998, 0, 30_000), ("", "")),
    ((1999, 100_000, 400), ("< 1%", "0,4%")),
    ((2000, 100_000, 99_700), ("> 99%", "99,7%")),
    ((2001, 100_000, 120_000), ("120%", "120,0%")),
]


def test_each_year_says_its_share_whole_and_to_one_decimal():
    years = [year for year, _ in SHARE_YEARS]

    rows = _service(*_year_sums(*years), range(1996, 2002)).chart_data(ALL, RUNNING)

    assert [
        ((row.year, row.incomes, row.savings), (row.share_label, row.share_figure))
        for row in rows
    ] == SHARE_YEARS


ELEVEN_YEARS = list(range(1991, 2002))


# C8: a Span keeps its years, each year's figures as all years compute them
@pytest.mark.parametrize(
    "span, years",
    [
        pytest.param(FIVE, list(range(1997, 2002)), id="five_years"),
        pytest.param(TEN, list(range(1992, 2002)), id="ten_years"),
        pytest.param(ALL, ELEVEN_YEARS, id="all_years"),
    ],
)
def test_a_span_keeps_its_years_figures(span, years):
    incomes = [{"year": year, "sum": 4 * (year - 1990)} for year in ELEVEN_YEARS]
    savings = [{"year": year, "sum": year - 1990} for year in ELEVEN_YEARS]

    rows = _service(incomes, savings, ELEVEN_YEARS).chart_data(span, RUNNING)

    assert [(row.year, row.incomes, row.savings, row.share) for row in rows] == [
        (year, 4 * (year - 1990), year - 1990, 25.0) for year in years
    ]


def _year(year, incomes, savings):
    return {"year": year, "sum": incomes}, {"year": year, "sum": savings}


def _year_sums(*years):
    """Each (year, incomes, savings) as the two lists Data holds."""
    pairs = [_year(*year) for year in years]
    return [i for i, _ in pairs if i["sum"]], [s for _, s in pairs if s["sum"]]


# 1997–2001's shares are 50, 50, 50, 50 and 16,7: their mean 43,3, a sum over a sum
# 30,0; 1996's 90 % is outside the five years
FIVE_YEARS = _year_sums(
    (1996, 100_000, 90_000),
    (1997, 100_000, 50_000),
    (1998, 100_000, 50_000),
    (1999, 100_000, 50_000),
    (2000, 100_000, 50_000),
    (2001, 600_000, 100_000),
)


# the three Cards read the years to the running one: the running year's Saved share,
# the Span's years' Savings over incomes, the largest share of every year
@pytest.mark.parametrize(
    "sums, years, span, expected",
    [
        pytest.param(
            FIVE_YEARS,
            list(range(1996, 2002)),
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="1.000", note="16,7%"),
                StatCard("5 metų vidurkis", value="30,0%", note="1997–2001"),
                StatCard("Didžiausia dalis", value="90,0%", note="1996"),
            ],
            id="sum_over_sum",
        ),
        # Q34: fewer years of rows read what there is, the note naming them
        pytest.param(
            _year_sums((2000, 100_000, 10_000), (2001, 300_000, 30_000)),
            [2000, 2001],
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="300", note="10,0%"),
                StatCard("5 metų vidurkis", value="10,0%", note="2000–2001"),
                StatCard("Didžiausia dalis", value="10,0%", note="2001"),
            ],
            id="fewer_years",
        ),
        # Q34: a Coming year's rows are past the five years
        pytest.param(
            _year_sums(
                *[(year, 100_000, 10_000) for year in range(1997, 2002)],
                (2002, 100_000, 5_000),
            ),
            list(range(1997, 2002)),
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="100", note="10,0%"),
                StatCard("5 metų vidurkis", value="10,0%", note="1997–2001"),
                StatCard("Didžiausia dalis", value="10,0%", note="2001"),
            ],
            id="coming_year",
        ),
        # 1996-2001: 120.000 / 600.000; with 2002 it would be 125.000 / 700.000
        pytest.param(
            _year_sums(
                (1996, 100_000, 70_000),
                *[(year, 100_000, 10_000) for year in range(1997, 2002)],
                (2002, 100_000, 5_000),
            ),
            list(range(1996, 2002)),
            ALL,
            [
                StatCard("Sutaupyta 2001", value="100", note="10,0%"),
                StatCard("Visų metų vidurkis", value="20,0%", note="1996–2001"),
                StatCard("Didžiausia dalis", value="70,0%", note="1996"),
            ],
            id="coming_year_at_all_years",
        ),
        # Q06.20: a Coming year's share never tops the largest
        pytest.param(
            _year_sums(
                (2000, 100_000, 10_000),
                (2001, 100_000, 20_000),
                (2002, 100_000, 90_000),
            ),
            [2000, 2001],
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="200", note="20,0%"),
                StatCard("5 metų vidurkis", value="15,0%", note="2000–2001"),
                StatCard("Didžiausia dalis", value="20,0%", note="2001"),
            ],
            id="largest_before_a_coming_year",
        ),
        pytest.param(
            _year_sums((2001, 300_000, 30_000)),
            [2001],
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="300", note="10,0%"),
                StatCard("5 metų vidurkis", value="10,0%", note="2001"),
                StatCard("Didžiausia dalis", value="10,0%", note="2001"),
            ],
            id="one_year",
        ),
        # 0,45 % is a half up, which 9 / 2000 * 100 falls a hair short of
        pytest.param(
            _year_sums((2001, 2000, 9)),
            [2001],
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="0", note="0,5%"),
                StatCard("5 metų vidurkis", value="0,5%", note="2001"),
                StatCard("Didžiausia dalis", value="0,5%", note="2001"),
            ],
            id="a_half_up",
        ),
        # Q19: a tie goes to the later year; 1999's savings with no incomes is no share
        pytest.param(
            _year_sums(
                (1998, 100_000, 20_000),
                (1999, 0, 900_000),
                (2000, 200_000, 40_000),
                (2001, 100_000, 10_000),
            ),
            [1998, 1999, 2000, 2001],
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="100", note="10,0%"),
                StatCard("5 metų vidurkis", value="242,5%", note="1998–2001"),
                StatCard("Didžiausia dalis", value="20,0%", note="2000"),
            ],
            id="a_tie_and_no_incomes",
        ),
        # Q18: savings with no incomes: the money and no note, the empty percent mark,
        # and no year with incomes for the largest share
        pytest.param(
            _year_sums((2001, 0, 30_000)),
            [2001],
            FIVE,
            [
                StatCard("Sutaupyta 2001", value="300"),
                StatCard("5 metų vidurkis", value="–", note="2001"),
                EmptyStatCard("Didžiausia dalis"),
            ],
            id="no_incomes",
        ),
        # incomes with no savings: the running year's Card empty, the shares 0
        pytest.param(
            _year_sums((2001, 300_000, 0)),
            [2001],
            FIVE,
            [
                EmptyStatCard("Sutaupyta 2001"),
                StatCard("5 metų vidurkis", value="–", note="2001"),
                StatCard("Didžiausia dalis", value="–", note="2001"),
            ],
            id="no_savings",
        ),
        pytest.param(
            ([], []),
            [2001],
            FIVE,
            [
                EmptyStatCard("Sutaupyta 2001"),
                EmptyStatCard("5 metų vidurkis"),
                EmptyStatCard("Didžiausia dalis"),
            ],
            id="no_rows",
        ),
        pytest.param(
            ([], []),
            [2001],
            TEN,
            [
                EmptyStatCard("Sutaupyta 2001"),
                EmptyStatCard("10 metų vidurkis"),
                EmptyStatCard("Didžiausia dalis"),
            ],
            id="no_rows_at_ten_years",
        ),
    ],
)
def test_the_cards_read_the_years_to_the_running_one(sums, years, span, expected):
    assert _service(*sums, years).cards(span, RUNNING) == expected
