import re
from datetime import date

import pytest
from django.conf import settings

from ....core.lib.stat_card import HIGH, LOW
from ...lib.daily_limit import DailyLimit, NoDailyLimit
from ...lib.drinks_options import DrinkConverter
from ...lib.drinks_stats import DataRow
from ...lib.drinks_trend import (
    TrendStats,
)
from ...services.trends_tab import (
    TrendChartViewModel,
    TrendsBuilder,
    TrendsTab,
)
from ..factories import DrinkFactory, DrinkTargetFactory
from .card_notes import ARROW_NOTE, TWO_NUMBERS_NOTE


@pytest.fixture(name="converter")
def fixture_converter():
    return DrinkConverter("beer")


def _row(dt: date, stdav: float) -> DataRow:
    return DataRow(date=dt, stdav=stdav, qty=0.0)


@pytest.mark.parametrize(
    "drink_type, limit, unit, decimals, daily, rolling_7, rolling_30",
    [
        # 5 Std Av of beer is 1000 ml, over the full 7 and 30 days
        pytest.param("beer", 250, "ml", 0, 1000, 143, 33, id="a_volume_in_whole_ml"),
        # a whole Std Av would flatten a 2.2 average and a 1.5 target onto one tick
        pytest.param("stdav", 1.5, "Std Av", 1, 5, 0.7, 0.2, id="std_av_as_typed"),
    ],
)
def test_chart_trend_reads_in_the_selected_drink_type(
    drink_type, limit, unit, decimals, daily, rolling_7, rolling_30
):
    stats = TrendStats(
        DrinkConverter(drink_type),
        current_daily=[_row(date(2026, 1, 1), 5)],
        year=2026,
        limit=DailyLimit(limit),
        today=date(2026, 1, 5),
    )

    assert TrendsBuilder(stats).chart_trend() == TrendChartViewModel(
        categories=[f"2026-01-0{day}" for day in range(1, 6)],
        # unaveraged: the one day it was drunk on
        daily=[daily, 0, 0, 0, 0],
        rolling_7=[rolling_7] * 5,
        rolling_30=[rolling_30] * 5,
        limit=DailyLimit(limit),
        decimals=decimals,
        text={
            "unit": unit,
            "daily": "Per dieną",
            "r7": "7 dienų vidurkis",
            "r30": "30 dienų vidurkis",
            "limit": "Riba",
        },
    )


def test_chart_trend_payload_matches_the_keys_its_script_reads(converter):
    """The view model exists only to feed chart_drinks_trend.js.

    A key the script reads but the builder never sends renders as ``undefined``
    in the browser and no Python test would notice, so the two are pinned to
    each other in both directions.
    """
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 5)],
        year=2026,
        limit=DailyLimit(250),
        today=date(2026, 1, 5),
    )
    payload = TrendsBuilder(stats).chart_trend().as_dict

    source = (settings.SITE_ROOT / "static" / "js" / "chart_drinks_trend.js").read_text(
        encoding="utf-8"
    )

    assert set(re.findall(r"chartData\.(\w+)", source)) == set(payload)
    assert set(re.findall(r"chartData\.text\.(\w+)", source)) == set(payload["text"])
    assert set(re.findall(r"\blimit\.(\w+)", source)) == set(payload["limit"])


@pytest.mark.parametrize(
    "drink_type, limit, unit, this_year, last_year, target",
    [
        # 5 and 2 Std Av of beer are 1000 and 400 ml
        pytest.param("beer", 1000, "L", 1.0, 0.4, 1.0, id="a_volume_in_litres"),
        # a year of Std Av is a count, so it is never divided into litres
        pytest.param("stdav", 1.5, "Std Av", 5.0, 2.0, 1.5, id="std_av_as_counted"),
    ],
)
def test_chart_cumulative_adds_up_in_the_unit_of_a_total(
    drink_type, limit, unit, this_year, last_year, target
):
    stats = TrendStats(
        DrinkConverter(drink_type),
        current_daily=[_row(date(2026, 1, 1), 5)],
        past_daily=[_row(date(2025, 1, 1), 2)],
        limit=DailyLimit(limit),
        year=2026,
        today=date(2026, 1, 5),
    )

    actual = TrendsBuilder(stats).chart_cumulative()

    days = actual.categories
    assert (len(days), days[0], days[-1]) == (365, "2026-01-01", "2026-12-31")
    assert actual.this_year == [this_year] * 5
    assert actual.last_year == [last_year] * 365
    assert (len(actual.target), actual.target[:2]) == (365, [target, 2 * target])
    assert actual.text == {
        "unit": unit,
        "this_year": "Šiemet",
        "last_year": "Pernai",
        "target": "Tikslo tempas",
    }


def test_each_period_card_reads_its_own_days():
    # each window's first day, and the day before it, which the window before ends on;
    # then the two days either side of the earlier 14's start, today and tomorrow
    stats = TrendStats(
        DrinkConverter("stdav"),
        current_daily=[
            _row(date(2026, 9, 17), 1),
            _row(date(2026, 9, 16), 2),
            _row(date(2026, 9, 1), 4),
            _row(date(2026, 8, 31), 8),
            _row(date(2026, 7, 3), 16),
            _row(date(2026, 7, 2), 32),
            _row(date(2026, 9, 3), 64),
            _row(date(2026, 9, 2), 128),
            _row(date(2026, 9, 30), 256),
            _row(date(2026, 10, 1), 512),
        ],
        year=2026,
        today=date(2026, 9, 30),
    )

    cards = TrendsBuilder(stats).get_cards()[:3]

    assert [card.note for card in cards] == [
        "257,0 / 66,0 Std Av",
        "455,0 / 8,0 Std Av",
        "479,0 / 32,0 Std Av",
    ]


# 10 Std Av against 5: of beer 2000 ml against 1000, read as a total in litres
ten_against_five = pytest.mark.parametrize(
    "drink_type, note",
    [
        pytest.param("beer", "2,0 / 1,0 L", id="beer"),
        pytest.param("stdav", "10,0 / 5,0 Std Av", id="stdav"),
    ],
)


@ten_against_five
def test_ytd_card_note_follows_the_selected_drink_type(drink_type, note):
    stats = TrendStats(
        DrinkConverter(drink_type),
        current_daily=[_row(date(2026, 1, 10), 10)],
        past_daily=[_row(date(2025, 1, 10), 5)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[3]

    assert (card.title, card.value, card.unit, card.note) == (
        "Šiemet vs pernai",
        "100,0",
        "%",
        note,
    )
    # the note is two bare figures, so the first paragraph names them; "to date"
    # qualifies the reading, and the title has no room for it
    assert card.explanation == (
        TWO_NUMBERS_NOTE,
        ARROW_NOTE,
    )


def test_forecast_card_note_separates_the_limit_from_the_difference(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), 10)],
        limit=DailyLimit(200),
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[4]

    # 200 ml over 365 days is 73 l; 2 l by day 60 paces 12.17 l, 83.3 % under it
    assert (card.value, card.unit, card.note) == (
        "12,2",
        "L",
        "Riba: 73,0 L / -83,3%",
    )


@pytest.mark.parametrize(
    "stdav, limit, value, note",
    [
        # 0.25 Std Av on each of 365 days is 91.25, against 1.25 of them, 456.25
        pytest.param(
            1, DailyLimit(1.25), "91,3", "Riba: 456,3 Std Av / -80,0%", id="the_totals"
        ),
        # 0.9375 a day is 6.25 % under 1
        pytest.param(
            3.75, DailyLimit(1), "342,2", "Riba: 365,0 Std Av / -6,3%", id="the_percent"
        ),
        pytest.param(1, NoDailyLimit(), "91,3", "Riba nenustatyta", id="no_limit"),
    ],
)
def test_forecast_card_rounds_a_half_up(stdav, limit, value, note):
    stats = TrendStats(
        DrinkConverter("stdav"),
        current_daily=[_row(date(2026, 1, 4), stdav)],
        limit=limit,
        year=2026,
        today=date(2026, 1, 4),
    )

    card = TrendsBuilder(stats).get_cards()[4]

    assert (card.value, card.note) == (value, note)


@pytest.mark.parametrize(
    "drink_type, recent, before, value, note",
    [
        pytest.param("stdav", 2.25, 1.25, "80,0", "2,3 / 1,3 Std Av", id="the_sums"),
        # rounded in the unit it is drawn in, not in Std Av first
        pytest.param("beer", 2.25, 1.25, "80,0", "0,5 / 0,3 L", id="in_litres"),
        # 6.25 %
        pytest.param("stdav", 17, 16, "6,3", "17,0 / 16,0 Std Av", id="the_percent"),
    ],
)
def test_period_card_rounds_a_half_up(drink_type, recent, before, value, note):
    stats = TrendStats(
        DrinkConverter(drink_type),
        current_daily=[
            _row(date(2026, 2, 25), recent),
            _row(date(2026, 2, 10), before),
        ],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[0]

    assert (card.value, card.note) == (value, note)


@pytest.mark.parametrize("target, state", [(100, HIGH), (300, LOW)])
def test_forecast_card_level_reads_the_pace_against_the_limit(converter, target, state):
    # 10 Std Av of beer over 10 days: 2000 ml, a 200 ml/day pace
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 10)],
        limit=DailyLimit(target),
        year=2026,
        today=date(2026, 1, 10),
    )

    card = TrendsBuilder(stats).get_cards()[4]

    assert card.state == state


@pytest.mark.parametrize(
    "stdav, past, expected",
    [
        pytest.param(
            10,
            [],
            ("2,0", "", "L / Nėra praėjusių metų", "neutral"),
            id="no_last_year",
        ),
        # last year's only Drink is a day past the date it is read to
        pytest.param(
            10,
            [_row(date(2025, 3, 2), 5)],
            ("2,0", "", "2,0 / 0,0 L", "worsening"),
            id="dry_to_date",
        ),
        pytest.param(
            0,
            [_row(date(2025, 3, 2), 5)],
            ("0,0", "", "0,0 / 0,0 L", "improving"),
            id="both_dry_to_date",
        ),
    ],
)
def test_ytd_card_with_no_figure_to_compare_shows_its_own(
    converter, stdav, past, expected
):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), stdav)],
        past_daily=past,
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[3]

    assert (card.value, card.unit, card.note, card.state) == expected


@ten_against_five
def test_period_card_note_follows_the_selected_drink_type(drink_type, note):
    """A note saying Std Av under a dropdown set to beer reads the figure in a
    unit the user never chose, so it is converted like every other total."""
    # a percentage needs both halves of the window: the last 14 days and the 14
    # before them
    stats = TrendStats(
        DrinkConverter(drink_type),
        current_daily=[_row(date(2026, 2, 25), 10), _row(date(2026, 2, 10), 5)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[0]

    assert (card.value, card.unit, card.note) == ("100,0", "%", note)


@pytest.mark.parametrize(
    "recent, state",
    [
        pytest.param(5, "improving", id="equal"),
        pytest.param(6, "worsening", id="higher"),
    ],
)
def test_period_card_wears_its_direction(converter, recent, state):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 2, 25), recent), _row(date(2026, 2, 10), 5)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[0]

    assert card.state == state


def test_period_card_level_figure_follows_the_selected_drink_type():
    """With no prior window the card shows the level itself — the same figure
    the note carries, so it is read in the same unit."""
    rows = [_row(date(2026, 2, 25), 10)]

    card = TrendsBuilder(
        TrendStats(DrinkConverter("beer"), rows, year=2026, today=date(2026, 3, 1))
    ).get_cards()[0]

    assert card.value == "2,0"


def test_forecast_card_without_a_limit_says_so_beside_its_figure(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), 10)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[4]

    # 2 l by day 60, paced over 365
    assert (card.value, card.unit, card.note) == ("12,2", "L", "Riba nenustatyta")


@pytest.mark.django_db
def test_trends_tab_build_reads_each_year_as_its_own(main_user):
    main_user.drink_type = "stdav"
    DrinkFactory(user=main_user, date=date(2026, 1, 10), stdav=3)
    DrinkFactory(user=main_user, date=date(2025, 1, 10), stdav=2)

    result = TrendsTab.build(main_user, 2026, date(2026, 3, 1))

    assert result["chart_trend"].daily[8:11] == [0.0, 3.0, 0.0]
    cumulative = result["chart_cumulative"]
    assert (cumulative.this_year[-1], cumulative.last_year[-1]) == (3.0, 2.0)
    # this year's total, then last year's
    assert result["cards"][3].note == "3,0 / 2,0 Std Av"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "quantity, expected, first_day",
    # 100 ml a day paces 0.1 l a day on the cumulative chart
    [(100, DailyLimit(100.0), 0.1), (0, NoDailyLimit(), 0.0)],
)
def test_trends_tab_build_hands_both_charts_its_limit(
    main_user, quantity, expected, first_day
):
    if quantity:
        DrinkTargetFactory(user=main_user, year=2026, quantity=quantity)

    result = TrendsTab.build(main_user, 2026, date(2026, 3, 1))

    assert result["chart_trend"].limit == expected
    assert result["chart_cumulative"].target[:2] == [first_day, 2 * first_day]


@pytest.mark.django_db
def test_trends_tab_build_cards_of_a_coming_year_read_no_data(main_user):
    # dated late in the year, so a window ending Dec 31 would reach it
    DrinkFactory(date=date(2027, 12, 20), stdav=12)
    DrinkFactory(date=date(2026, 1, 10), stdav=5)

    cards = TrendsTab.build(main_user, 2027, date(2026, 11, 3))["cards"]

    assert [(card.title, card.value, card.note) for card in cards] == [
        ("Tendencija (2 savaitės)", "", "Nėra duomenų"),
        ("Tendencija (mėnuo)", "", "Nėra duomenų"),
        ("Tendencija (90 dienų)", "", "Nėra duomenų"),
        ("Šiemet vs pernai", "", "Nėra duomenų"),
        ("Metų prognozė", "", "Nėra duomenų"),
    ]
