from datetime import date

import pytest
from django.utils.translation import gettext as _

from ....core.lib.stat_card import Card
from ...lib.drinks_frequency import FrequencyStats
from ...lib.drinks_stats import DataRow
from ...services.habits_tab import HabitsBuilder, HabitsTab, WeekdayChartViewModel
from ..factories import DrinkFactory

WEEKDAYS = [
    "Pirmadienis",
    "Antradienis",
    "Trečiadienis",
    "Ketvirtadienis",
    "Penktadienis",
    "Šeštadienis",
    "Sekmadienis",
]


def _row(dt: date, stdav: float, qty: float = 0.0) -> DataRow:
    return DataRow(date=dt, stdav=stdav, qty=qty)


def _builder(current=(), past=(), today=date(1999, 1, 19)) -> HabitsBuilder:
    return HabitsBuilder(
        FrequencyStats(
            current_daily=current, past_daily=past, year=today.year, today=today
        )
    )


def test_chart_weekday_view_model():
    actual = _builder([_row(date(1999, 1, 4), 5)]).chart_weekday()

    assert isinstance(actual, WeekdayChartViewModel)
    assert len(actual.categories) == 7
    assert len(actual.drinking_day_share) == 7
    assert len(actual.intensity) == 7


def test_chart_weekday_is_one_unlabelled_layer():
    # the tab already names the year it reads, so the legend needs no span
    actual = _builder([_row(date(1999, 1, 4), 5)]).chart_weekday()

    assert [layer.label for layer in actual.layers] == [""]
    assert actual.layers[0].drinking_day_share == actual.drinking_day_share
    assert actual.layers[0].intensity == actual.intensity


def test_chart_weekday_as_dict_is_what_the_chart_draws():
    # 1999-01-04 is a Monday, one of the three reached: 33.3 %, not 0.33
    actual = _builder([_row(date(1999, 1, 4), 5)]).chart_weekday().as_dict

    assert actual == {
        "categories": WEEKDAYS,
        "heavy_threshold": 6.0,
        "text": {
            "share": "Vartojimo dienų dalis",
            "share_unit": "%",
            "intensity": "Vienai vartojimo dienai",
            "intensity_unit": "Std Av",
            "threshold_label": "Rizikingo vartojimo diena",
        },
        "layers": [
            {
                "drinking_day_share": [33.3] + [0.0] * 6,
                "intensity": [5.0] + [0.0] * 6,
                "label": "",
            }
        ],
    }


def test_chart_weekday_rate_never_exceeds_one_hundred():
    # two Drinks on the 4th are one day of the three
    rows = [_row(date(1999, 1, day), 5) for day in (4, 4, 11, 18)]

    actual = _builder(rows).chart_weekday()

    assert actual.drinking_day_share[0] == 100.0


def test_chart_weekday_names_both_units_and_neither_claims_the_others():
    actual = _builder().chart_weekday()

    assert actual.text["share_unit"] == "%"
    assert actual.text["intensity_unit"] == "Std Av"
    assert actual.text["share"] == _("Drinking-day rate")
    assert actual.text["intensity"] == _("Per drinking day")
    assert actual.text["threshold_label"] == _("Heavy day")


def test_chart_weekday_on_no_records_is_seven_zeroed_points():
    actual = _builder().chart_weekday()

    assert actual.drinking_day_share == [0.0] * 7
    assert actual.intensity == [0.0] * 7


def test_get_cards_carries_the_per_drinking_day_card():
    cards = _builder([_row(date(1999, 1, 4), 7.9)]).get_cards()

    assert [card.title for card in cards] == ["Vienai vartojimo dienai"]
    assert all(isinstance(card, Card) for card in cards)


@pytest.mark.parametrize(
    "stdav, value, state",
    [
        # a half rounds up
        pytest.param(7.25, "7,3", "high", id="above_the_heavy_threshold"),
        pytest.param(4.0, "4,0", "low", id="below_it"),
        # the Heavy day rule is a strict `>`, and this card must not disagree with it
        pytest.param(6.0, "6,0", "low", id="at_it_is_not_heavy"),
        # vodka of 30, 110 and 10 ml, 6.000000000000001 in floats
        pytest.param(1.2 + 4.4 + 0.4, "6,0", "low", id="at_it_split_over_drinks"),
        # 415 ml of beer and 368 ml of wine, 6.00033
        pytest.param(
            2.075 + 368 * 8 / 750, "6,0", "high", id="a_rise_too_small_to_show"
        ),
    ],
)
def test_card_per_drinking_day_reads_against_the_heavy_threshold(stdav, value, state):
    card = _builder([_row(date(1999, 1, 4), stdav)]).get_cards()[0]

    assert (card.value, card.unit, card.note, card.state) == (
        value,
        "Std Av",
        "Rizikingo vartojimo diena: > 6 Std Av",
        state,
    )


def test_card_per_drinking_day_explains_its_denominator_and_its_unit():
    # the note only carries the threshold, so the tooltip is where the card says
    # what the figure is divided by and why it never follows the dropdown
    card = _builder([_row(date(1999, 1, 4), 7.9)]).get_cards()[0]

    assert card.explanation == (
        "Metų Std Av, padalyti iš dienų, kuriomis užfiksuotas vartojimas, "
        "o ne iš visų metų dienų.",
        "Visada Std Av, nes rizikingo vartojimo dienos riba nustatyta Std Av.",
    )


def test_card_per_drinking_day_empty():
    card = _builder().get_cards()[0]

    assert card.state == "empty"
    assert card.value == ""
    assert card.note == "Nėra duomenų"
    assert card.explanation == ()


@pytest.mark.django_db
def test_build_makes_one_query(main_user, django_assert_num_queries):
    # tests/test_views.py guards the growth with the Drinks, this one the count
    DrinkFactory(date=date(1998, 1, 5), stdav=5)
    DrinkFactory(date=date(1999, 1, 4), stdav=5)

    with django_assert_num_queries(1):
        HabitsTab.build(main_user, 1999, date(1999, 6, 1))


@pytest.mark.django_db
def test_build_reads_std_av_whatever_the_drink_type(main_user):
    """Asserted on ``build``, where the drink type arrives: the builder is handed a
    ``FrequencyStats`` and never sees one."""
    main_user.drink_type = "wine"
    DrinkFactory(date=date(1999, 1, 4), stdav=7.9)  # a Monday

    actual = HabitsTab.build(main_user, 1999, date(1999, 6, 1))
    chart = actual["chart_weekday"]

    # 1 of the 22 Mondays reached by 1999-06-01, at 7.9 Std Av on the one
    assert chart.drinking_day_share[0] == 4.5
    assert chart.intensity[0] == 7.9
    assert chart.text["intensity_unit"] == "Std Av"
    assert chart.heavy_threshold == 6.0
    assert actual["cards"][0].value == "7,9"
    assert actual["cards"][0].unit == "Std Av"


@pytest.mark.django_db
def test_habits_tab_build_per_drinking_day_of_a_coming_year_waits_for_its_drinks(
    main_user,
):
    DrinkFactory(date=date(2027, 1, 2), stdav=12)

    cards = HabitsTab.build(main_user, 2027, date(2026, 11, 3))["cards"]

    assert (cards[0].value, cards[0].note) == ("", "Nėra duomenų")


@pytest.mark.django_db
def test_habits_tab_build_reads_no_drink_dated_after_today(main_user):
    # the three Mondays reached by Tuesday the 19th, and the one after
    for day in (4, 11, 18):
        DrinkFactory(date=date(1999, 1, day), stdav=5)
    DrinkFactory(date=date(1999, 1, 25), stdav=9)

    actual = HabitsTab.build(main_user, 1999, date(1999, 1, 19))

    assert actual["chart_weekday"].drinking_day_share[0] == 100.0
    assert actual["cards"][0].value == "5,0"
