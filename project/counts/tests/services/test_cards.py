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


@pytest.mark.parametrize(
    "build, titles",
    [
        pytest.param(_overview, ["Šiais metais", "Iš viso", "Tarpas"], id="overview"),
        pytest.param(_history, ["Iš viso", "Metų", "Vidutiniai metai"], id="history"),
        pytest.param(
            _periodicity,
            ["Per metus", "Tipinis tarpas", "Ilgiausias tarpas"],
            id="periodicity",
        ),
    ],
)
def test_has_three_cards_in_order(main_user, build, titles):
    CountTypeFactory()

    assert [card.title for card in build(main_user, YEAR, TODAY)] == titles


# this year's total, the total ever, the days since the last Record
def test_overview_draws_each_cards_figure(main_user):
    CountFactory(date=date(1998, 5, 1), quantity=2)
    CountFactory(date=date(1999, 1, 1), quantity=3)
    CountFactory(date=date(1999, 7, 8), quantity=4)

    cards = _overview(main_user, YEAR, TODAY)

    assert [card.value for card in cards] == ["7", "9", "4"]


# the gap's note is the typical gap; this year's Card has none
def test_overview_notes_each_card(main_user):
    CountFactory(date=date(1999, 1, 1))
    CountFactory(date=date(1999, 1, 11))
    CountFactory(date=date(1999, 1, 31))

    cards = _overview(main_user, YEAR, TODAY)

    assert [card.note for card in cards] == ["", "nuo 1999", "įprastai 15 d."]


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
                ("Metinių sumų mediana",),
            ],
            id="history",
        ),
        pytest.param(
            _periodicity,
            [("Įrašų per metus, šių metų tempu",), ("Visų tarpų mediana",), ()],
            id="periodicity",
        ),
    ],
)
def test_a_tabs_cards_explain_what_they_count(main_user, build, explanations):
    CountFactory(date=date(1998, 1, 1))
    CountFactory(date=date(1999, 1, 1))
    CountFactory(date=date(1999, 7, 8))

    cards = build(main_user, YEAR, TODAY)

    assert [card.explanation for card in cards] == explanations


@pytest.mark.parametrize(
    "build, index, note",
    [
        pytest.param(_overview, 0, "1999 metais įrašų nėra.", id="this_year"),
        pytest.param(_history, 1, "Įrašų nėra", id="years"),
        pytest.param(_overview, 2, "Įrašų nėra", id="gap"),
    ],
)
def test_an_empty_card_notes_what_it_lacks(main_user, build, index, note):
    CountTypeFactory()

    assert build(main_user, YEAR, TODAY)[index].note == note


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_overview, id="overview"),
        pytest.param(_history, id="history"),
        pytest.param(_periodicity, id="periodicity"),
    ],
)
def test_a_counter_with_no_records_has_empty_cards(main_user, build):
    CountTypeFactory()

    assert [card.state for card in build(main_user, YEAR, TODAY)] == [EMPTY] * 3


def test_overview_year_alone_is_empty_when_the_year_has_no_records(main_user):
    CountFactory(date=date(1998, 5, 1))

    cards = _overview(main_user, YEAR, TODAY)

    assert [card.state for card in cards] == [EMPTY, NEUTRAL, NEUTRAL]


def test_overview_gap_is_empty_on_a_finished_year(main_user):
    CountFactory(date=date(1999, 1, 1))
    CountFactory(date=date(1999, 1, 11))

    gap = _overview(main_user, 1999, date(2001, 7, 12))[2]

    assert gap.state == EMPTY
    assert gap.note == "įprastai 10 d."


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_overview, id="overview"),
        pytest.param(_history, id="history"),
        pytest.param(_periodicity, id="periodicity"),
    ],
)
def test_cards_wear_no_tone_unit_or_pencil(main_user, build):
    CountFactory(date=date(1998, 1, 1))
    CountFactory(date=date(1999, 1, 1))
    CountFactory(date=date(1999, 7, 8))

    cards = build(main_user, YEAR, TODAY)

    assert [
        (card.state, card.unit, card.edit_url, card.show_icon) for card in cards
    ] == [(NEUTRAL, "", "", False)] * 3


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(_overview, id="overview"),
        pytest.param(_history, id="history"),
        pytest.param(_periodicity, id="periodicity"),
    ],
)
@pytest.mark.parametrize("records", [2, 6])
def test_a_tab_reads_the_counter_in_one_query(
    main_user, build, records, django_assert_num_queries
):
    for day in range(1, records + 1):
        CountFactory(date=date(1999, 1, day))

    with django_assert_num_queries(1):
        build(main_user, YEAR, TODAY)


@pytest.mark.parametrize(
    "build, index",
    [
        pytest.param(_overview, 1, id="overview"),
        pytest.param(_history, 0, id="history"),
    ],
)
def test_total_ever_is_every_record_since_the_first_year(main_user, build, index):
    CountFactory(date=date(1996, 1, 1), quantity=2)
    CountFactory(date=date(1998, 1, 1), quantity=3)

    total = build(main_user, YEAR, TODAY)[index]

    assert total.value == "5"
    assert total.note == "nuo 1996"


@pytest.mark.parametrize(
    "dates, value, note",
    [
        pytest.param(
            [date(1996, 1, 1), date(1998, 1, 1)], "2", "1996–1998", id="a_span"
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


def test_history_median_year_takes_the_finished_years_median(main_user):
    CountFactory(date=date(1996, 1, 1), quantity=1)
    CountFactory(date=date(1997, 1, 1), quantity=3)
    CountFactory(date=date(1998, 1, 1), quantity=4)
    CountFactory(date=date(1999, 1, 1), quantity=99)

    median = _history(main_user, YEAR, TODAY)[2]

    assert (median.value, median.note) == ("3", "nuo 1 iki 4")


def test_history_median_year_is_empty_when_no_year_has_finished(main_user):
    CountFactory(date=date(1999, 1, 1))

    assert _history(main_user, YEAR, TODAY)[2].state == EMPTY
