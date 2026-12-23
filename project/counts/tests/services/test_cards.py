from datetime import date

import pytest

from ....core.lib.stat_card import EMPTY, NEUTRAL
from ...services.cards import HistoryCards, OverviewCards, PeriodicityCards
from ...services.counter_life import CounterLife
from ..factories import CountFactory, CountTypeFactory

pytestmark = pytest.mark.django_db

TODAY = date(1999, 7, 12)
YEAR = TODAY.year


def _overview(user, year, today):
    return OverviewCards.build(CounterLife.read(user, "count-type", year, today))


def _history(user, year, today):
    return HistoryCards.build(CounterLife.read(user, "count-type", year, today))


def _periodicity(user, year, today):
    return PeriodicityCards.build(CounterLife.read(user, "count-type", year, today))


EACH_TAB = [
    pytest.param(_overview, id="overview"),
    pytest.param(_history, id="history"),
    pytest.param(_periodicity, id="periodicity"),
]


# this year's total, the total ever, the days since the last Record
def test_overview_draws_each_cards_figure(main_user):
    CountFactory(date=date(1998, 5, 1), quantity=2)
    CountFactory(date=date(1999, 1, 1), quantity=3)
    CountFactory(date=date(1999, 7, 8), quantity=4)

    cards = _overview(main_user, YEAR, TODAY)

    assert [card.value for card in cards] == ["7", "9", "4"]


# the gap's note is the typical gap, in every year; only the running one has a figure
@pytest.mark.parametrize(
    "days, today, gap",
    [
        pytest.param(
            [1, 11, 31], TODAY, (NEUTRAL, "įprastai 15 d."), id="running-year"
        ),
        pytest.param(
            [1, 11], date(2001, 7, 12), (EMPTY, "įprastai 10 d."), id="finished-year"
        ),
        pytest.param(
            [1, 11], date(1998, 7, 12), (EMPTY, "įprastai 10 d."), id="coming-year"
        ),
    ],
)
def test_overview_cards_in_each_kind_of_year(main_user, days, today, gap):
    for day in days:
        CountFactory(date=date(1999, 1, day))

    cards = _overview(main_user, YEAR, today)

    assert [(card.state, card.note) for card in cards] == [
        (NEUTRAL, ""),
        (NEUTRAL, "nuo 1999"),
        gap,
    ]


@pytest.fixture(name="every_card_has_a_figure")
def fixture_every_card_has_a_figure(main_user):
    CountFactory(date=date(1998, 1, 1))
    CountFactory(date=date(1999, 1, 1))
    CountFactory(date=date(1999, 7, 8))


@pytest.mark.usefixtures("every_card_has_a_figure")
@pytest.mark.parametrize(
    "build, explanations",
    [
        pytest.param(
            _overview, [(), (), ("Dienos nuo paskutinio įrašo",)], id="overview"
        ),
        pytest.param(
            _history,
            [
                (),
                ("Metai, kuriais yra bent vienas įrašas",),
                ("Pasibaigusių metų sumų mediana",),
            ],
            id="history",
        ),
    ],
)
def test_a_tabs_cards_explain_what_they_count(main_user, build, explanations):
    cards = build(main_user, YEAR, TODAY)

    assert [card.explanation for card in cards] == explanations


@pytest.mark.parametrize(
    "build, notes",
    [
        pytest.param(
            _overview,
            ["1999 metais įrašų nėra.", "Įrašų nėra", "Įrašų nėra"],
            id="overview",
        ),
        pytest.param(_periodicity, ["Įrašų nėra"] * 3, id="periodicity"),
    ],
)
def test_a_counter_with_no_records_has_empty_cards(main_user, build, notes):
    CountTypeFactory()

    assert [(card.state, card.note) for card in build(main_user, YEAR, TODAY)] == [
        (EMPTY, note) for note in notes
    ]


@pytest.mark.parametrize(
    "dates, figure",
    [
        pytest.param(
            [date(1999, 7, 1), date(1999, 8, 1)],
            ("11", "įprastai 31 d."),
            id="one-ahead",
        ),
        pytest.param(
            [date(1999, 8, 1), date(1999, 9, 1)],
            ("", "įprastai 31 d."),
            id="every-one-ahead",
        ),
        pytest.param([date(2000, 3, 1)], ("", "Dar nėra tarpų"), id="one-alone-ahead"),
        pytest.param([TODAY], ("0", ""), id="today-alone"),
    ],
)
def test_overview_gap_counts_from_the_last_record_to_date(main_user, dates, figure):
    for day in dates:
        CountFactory(date=day)

    gap = _overview(main_user, YEAR, TODAY)[2]

    assert (gap.value, gap.note) == figure


# one Record has no Gap: Periodicity's gap Cards, and Overview's off the running year
@pytest.mark.parametrize(
    "build, year, gap_cards",
    [
        pytest.param(_overview, 1998, slice(2, 3), id="overview-year-before"),
        pytest.param(_periodicity, 1999, slice(1, 3), id="periodicity"),
    ],
)
def test_a_gap_card_with_one_record_says_there_is_no_gap(
    main_user, build, year, gap_cards
):
    CountFactory(date=date(1999, 5, 1))

    cards = build(main_user, year, TODAY)[gap_cards]

    assert {(card.state, card.note) for card in cards} == {(EMPTY, "Dar nėra tarpų")}


def test_overview_year_alone_is_empty_when_the_year_has_no_records(main_user):
    CountFactory(date=date(1998, 5, 1))

    cards = _overview(main_user, YEAR, TODAY)

    assert [card.state for card in cards] == [EMPTY, NEUTRAL, NEUTRAL]


@pytest.mark.usefixtures("every_card_has_a_figure")
@pytest.mark.parametrize("build", EACH_TAB)
def test_cards_wear_no_tone_unit_or_pencil(main_user, build):
    cards = build(main_user, YEAR, TODAY)

    assert [
        (card.state, card.unit, card.edit_url, card.show_icon) for card in cards
    ] == [(NEUTRAL, "", "", False)] * 3


@pytest.mark.parametrize("build", EACH_TAB)
@pytest.mark.parametrize("records", [2, 6])
def test_a_tab_reads_the_counter_in_one_query(
    main_user, build, records, django_assert_num_queries
):
    for day in range(1, records + 1):
        CountFactory(date=date(1999, 1, day))

    with django_assert_num_queries(1):
        build(main_user, YEAR, TODAY)


def test_total_ever_is_every_record_since_the_first_year(main_user):
    CountFactory(date=date(1996, 1, 1), quantity=2)
    CountFactory(date=date(1998, 1, 1), quantity=3)

    total = _history(main_user, YEAR, TODAY)[0]

    assert total.value == "5"
    assert total.note == "nuo 1996"


@pytest.mark.parametrize(
    "dates, value, note",
    [
        pytest.param(
            [date(1996, 1, 1), date(1996, 5, 1), date(1998, 1, 1)],
            "2",
            "1996–1998",
            id="a_span",
        ),
        pytest.param([date(1996, 1, 1)], "1", "1996", id="one_year"),
    ],
)
def test_history_years_counts_years_with_records_not_years_in_the_span(
    main_user, dates, value, note
):
    for day in dates:
        CountFactory(date=day)

    years = _history(main_user, YEAR, TODAY)[1]

    assert (years.value, years.note) == (value, note)


# 1999 is the running year: neither it nor a year ahead has finished, and a
# year without a Record is no 0; each total is two Records', four years' median a mean
@pytest.mark.parametrize(
    "totals, year, value, note",
    [
        pytest.param(
            {1996: 10, 1997: 20, 1998: 30, 1999: 1},
            1999,
            "20",
            "nuo 10 iki 30",
            id="running-year-viewed",
        ),
        pytest.param(
            {1996: 10, 1997: 20, 1998: 30, 1999: 1},
            1998,
            "20",
            "nuo 10 iki 30",
            id="finished-year-viewed",
        ),
        pytest.param(
            {1996: 10, 1997: 20, 1998: 30, 1999: 99},
            2000,
            "20",
            "nuo 10 iki 30",
            id="coming-year-viewed",
        ),
        pytest.param(
            {1994: 1, 1996: 3, 1997: 9, 1998: 20, 2000: 99},
            1999,
            "6",
            "nuo 1 iki 20",
            id="year-ahead-from-the-running-year",
        ),
        pytest.param(
            {1995: 1, 1997: 3, 1998: 8, 2000: 99},
            1998,
            "3",
            "nuo 1 iki 8",
            id="year-ahead-from-a-finished-year",
        ),
    ],
)
def test_history_median_year_takes_the_finished_years_median(
    main_user, totals, year, value, note
):
    for record_year, total in totals.items():
        for month in (1, 2):
            CountFactory(date=date(record_year, month, 1), quantity=total / 2)

    median = _history(main_user, year, TODAY)[2]

    assert (median.value, median.note) == (value, note)


@pytest.mark.parametrize(
    "record_year, year",
    [
        pytest.param(1999, 1999, id="running-year-viewed"),
        pytest.param(1999, 1998, id="year-before-viewed"),
        pytest.param(2000, 1999, id="year-ahead-alone"),
    ],
)
def test_history_median_year_is_empty_when_no_year_has_finished(
    main_user, record_year, year
):
    CountFactory(date=date(record_year, 1, 1))

    median = _history(main_user, year, TODAY)[2]

    assert (median.state, median.note) == (EMPTY, "Dar nėra pasibaigusių metų")


# this year's, the total ever and the Median year with its range; 0.7 + 0.2 + 0.1,
# read from the last Record back, is not 1 in floats
@pytest.mark.parametrize(
    "of_1997, of_1998, of_1999, figures",
    [
        pytest.param(
            [0.1],
            [0.4],
            [0.3],
            ["0,3", "0,8", "0,3", "nuo 0,1 iki 0,4"],
            id="under-one",
        ),
        pytest.param(
            [2.5],
            [7.25],
            [1.5],
            ["1,5", "11,3", "4,9", "nuo 2,5 iki 7,3"],
            id="over-one",
        ),
        pytest.param(
            [0.1, 0.2, 0.7],
            [0.1, 0.2, 0.7],
            [0.1, 0.2, 0.7],
            ["1", "3", "1", "nuo 1 iki 1"],
            id="whole-sums",
        ),
        # 0.35 + 0.1 is 0.44999999999999996; 330 Records of 500.1 sum to 1997's total
        pytest.param(
            [165033.00000000102],
            [0.1, 0.35],
            [1234567890.5],
            [
                "1.234.567.890,5",
                "1.234.732.924,0",
                "82.516,7",
                "nuo 0,5 iki 165.033",
            ],
            id="noise-in-large-and-small",
        ),
        pytest.param(
            [1.0000001],
            [1.000001],
            [0.96],
            ["1,0", "3,0", "1,0", "nuo 1 iki 1,0"],
            id="noise-ends-at-a-millionth",
        ),
    ],
)
def test_a_total_draws_one_decimal_only_for_a_fraction(
    main_user, of_1997, of_1998, of_1999, figures
):
    for year, quantities in ((1997, of_1997), (1998, of_1998), (1999, of_1999)):
        for day, quantity in enumerate(quantities, start=1):
            CountFactory(date=date(year, 1, day), quantity=quantity)

    this_year, total = _overview(main_user, YEAR, TODAY)[:2]
    median = _history(main_user, YEAR, TODAY)[2]

    assert [this_year.value, total.value, median.value, median.note] == figures
