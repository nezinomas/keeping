import json
import re
from datetime import date

import pytest
from django.conf import settings
from django.utils.translation import gettext as _

from ....core.lib.stat_card import HIGH, LOW, Card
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

pytestmark = pytest.mark.django_db


@pytest.fixture(name="converter")
def fixture_converter():
    return DrinkConverter("beer")


def _row(dt: date, stdav: float) -> DataRow:
    return DataRow(date=dt, stdav=stdav, qty=0.0)


def test_chart_trend_view_model(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 5)],
        year=2026,
        limit=DailyLimit(250),
        today=date(2026, 1, 5),
    )
    builder = TrendsBuilder(stats)

    actual = builder.chart_trend()

    assert isinstance(actual, TrendChartViewModel)
    assert actual.categories[0] == "2026-01-01"
    assert len(actual.categories) == 5
    assert len(actual.rolling_7) == 5
    assert len(actual.rolling_30) == 5
    assert actual.rolling_7[0] == round(1000 / 7)  # full-window mean, rounded
    assert actual.limit == DailyLimit(250)
    assert set(actual.text) == {"daily", "r7", "r30", "limit", "unit"}
    assert actual.text["unit"] == "ml"


def test_chart_trend_carries_unaveraged_daily_volume(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 5)],
        year=2026,
        limit=DailyLimit(250),
        today=date(2026, 1, 5),
    )

    actual = TrendsBuilder(stats).chart_trend()

    # raw ml/day, one point per category: 5 std av * 200 ml beer on Jan 1 only
    assert len(actual.daily) == len(actual.categories)
    assert actual.daily == [1000, 0, 0, 0, 0]
    assert actual.text["daily"] == _("Per day")


def test_chart_trend_unit_follows_the_selected_drink_type():
    """The chart is labelled in whatever unit the drink-type dropdown selects."""
    rows = [_row(date(2026, 1, 1), 5)]

    beer = TrendsBuilder(
        TrendStats(DrinkConverter("beer"), rows, year=2026, today=date(2026, 1, 5))
    ).chart_trend()
    std_av = TrendsBuilder(
        TrendStats(DrinkConverter("stdav"), rows, year=2026, today=date(2026, 1, 5))
    ).chart_trend()

    assert beer.text["unit"] == "ml"
    assert std_av.text["unit"] == "Std Av"
    # ... and the series are in that unit, so the Limit line stays comparable
    assert beer.daily[0] == 1000
    assert std_av.daily[0] == 5
    # a whole ml is precise enough; rounding Std Av that far would erase it,
    # flattening a 2.2 average and a 1.5 target onto the same tick
    assert beer.decimals == 0
    assert std_av.decimals == 1
    assert std_av.rolling_7[0] == round(5 / 7, 1)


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


def test_chart_cumulative_view_model(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 5)],
        past_daily=[_row(date(2025, 1, 1), 2)],
        limit=DailyLimit(1000),
        year=2026,
        today=date(2026, 1, 5),
    )
    builder = TrendsBuilder(stats)

    actual = builder.chart_cumulative()

    assert actual.categories[0] == "2026-01-01"
    assert actual.categories[-1] == "2026-12-31"
    assert len(actual.categories) == 365
    assert len(actual.this_year) == 5
    assert len(actual.last_year) == 365
    assert len(actual.target) == 365
    # series are cumulative litres (ml / 1000), scaled by the selected drink type
    assert actual.this_year[0] == 1.0  # 5 std av * 200 ml beer = 1000 ml = 1.0 L
    assert actual.last_year[0] == 0.4  # 2 std av * 200 ml beer = 400 ml = 0.4 L
    assert actual.target[0] == 1.0  # 1000 ml/day target = 1.0 L cumulative on day 1
    assert set(actual.text) == {"this_year", "last_year", "target", "unit"}
    assert actual.text["unit"] == "L"


def test_chart_cumulative_counts_std_av_instead_of_bottling_it():
    """A year of Std Av is a count, so it is never divided into litres."""
    stats = TrendStats(
        DrinkConverter("stdav"),
        current_daily=[_row(date(2026, 1, 1), 5)],
        past_daily=[_row(date(2025, 1, 1), 2)],
        limit=DailyLimit(1.5),
        year=2026,
        today=date(2026, 1, 5),
    )

    actual = TrendsBuilder(stats).chart_cumulative()

    assert actual.text["unit"] == "Std Av"
    assert actual.this_year[0] == 5.0  # 5 Std Av, not 0.05 L
    assert actual.last_year[0] == 2.0
    assert actual.target[0] == 1.5


def test_chart_trend_as_dict_is_json_serializable(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 5)],
        year=2026,
        limit=DailyLimit(250),
        today=date(2026, 1, 5),
    )

    payload = TrendsBuilder(stats).chart_trend().as_dict

    actual = json.loads(json.dumps(payload))

    assert actual["limit"] == {"amount": 250, "is_set": True}


def test_builder_get_cards(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 1), 10)],
        year=2026,
        today=date(2026, 3, 1),
    )
    cards = TrendsBuilder(stats).get_cards()

    assert len(cards) == 5
    assert all(isinstance(c, Card) for c in cards)
    assert [c.title for c in cards] == [
        _("Trend (2 weeks)"),
        _("Trend (month)"),
        _("Trend (90 days)"),
        _("This year vs last"),
        _("Year-end forecast"),
    ]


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
        "257.0 / 66.0 Std Av",
        "455.0 / 8.0 Std Av",
        "479.0 / 32.0 Std Av",
    ]


def test_period_card_carries_its_percent_apart_from_the_figure(converter):
    # a percentage needs both halves of the window: the last 14 days and the 14
    # before them
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 2, 25), 10), _row(date(2026, 2, 10), 5)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[0]

    assert (card.value, card.unit) == ("100.0", "%")


def test_ytd_card_says_it_reads_to_date_in_its_explanation(converter):
    """ "to date" qualifies the reading, not the metric, so it belongs in the
    explanation rather than in a title the card has no room for."""
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), 10)],
        past_daily=[_row(date(2025, 1, 10), 5)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[3]

    assert card.title == _("This year vs last")
    # the note is two bare figures, so the first paragraph names them — the same
    # sentence the Risk tab uses for a note of the same shape
    assert card.explanation == (
        _("The two numbers are this year and last year, up to the same date."),
        _("The arrow compares with last year, up to the same date."),
    )


def test_ytd_card_carries_its_percent_apart_from_the_figure(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), 10)],
        past_daily=[_row(date(2025, 1, 10), 5)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[3]

    assert (card.value, card.unit) == ("100.0", "%")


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
    assert card.note == "Riba: 73.0 L / -83.3%"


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


def test_ytd_card_note_separates_its_unit_from_the_missing_year(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), 10)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[3]

    assert card.note == f"L / {_('No prior year')}"


def test_period_card_note_follows_the_selected_drink_type():
    """A note saying Std Av under a dropdown set to beer reads the figure in a
    unit the user never chose, so it is converted like every other total."""
    rows = [_row(date(2026, 2, 25), 10), _row(date(2026, 2, 10), 5)]

    beer = TrendsBuilder(
        TrendStats(DrinkConverter("beer"), rows, year=2026, today=date(2026, 3, 1))
    ).get_cards()[0]
    std_av = TrendsBuilder(
        TrendStats(DrinkConverter("stdav"), rows, year=2026, today=date(2026, 3, 1))
    ).get_cards()[0]

    # 10 std av of beer is 2000 ml, read as a total: 2 L
    assert beer.note == "2.0 / 1.0 L"
    assert std_av.note == "10.0 / 5.0 Std Av"


def test_period_card_level_figure_follows_the_selected_drink_type():
    """With no prior window the card shows the level itself — the same figure
    the note carries, so it is read in the same unit."""
    rows = [_row(date(2026, 2, 25), 10)]

    card = TrendsBuilder(
        TrendStats(DrinkConverter("beer"), rows, year=2026, today=date(2026, 3, 1))
    ).get_cards()[0]

    assert card.value == "2.0"


def test_ytd_card_note_follows_the_selected_drink_type():
    current = [_row(date(2026, 1, 10), 10)]
    past = [_row(date(2025, 1, 10), 5)]

    beer = TrendsBuilder(
        TrendStats(
            DrinkConverter("beer"),
            current_daily=current,
            past_daily=past,
            year=2026,
            today=date(2026, 3, 1),
        )
    ).get_cards()[3]
    std_av = TrendsBuilder(
        TrendStats(
            DrinkConverter("stdav"),
            current_daily=current,
            past_daily=past,
            year=2026,
            today=date(2026, 3, 1),
        )
    ).get_cards()[3]

    assert beer.note == "2.0 / 1.0 L"
    assert std_av.note == "10.0 / 5.0 Std Av"


def test_ytd_card_figure_follows_the_selected_drink_type_without_a_past_year():
    stats = TrendStats(
        DrinkConverter("beer"),
        current_daily=[_row(date(2026, 1, 10), 10)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[3]

    assert card.value == "2.0"


def test_forecast_card_without_a_limit_says_so_beside_its_figure(converter):
    stats = TrendStats(
        converter,
        current_daily=[_row(date(2026, 1, 10), 10)],
        year=2026,
        today=date(2026, 3, 1),
    )

    card = TrendsBuilder(stats).get_cards()[4]

    # 2 l by day 60, paced over 365
    assert (card.value, card.unit, card.note) == ("12.2", "L", "Riba nenustatyta")


def test_trends_tab_build_reads_each_year_as_its_own(main_user):
    main_user.drink_type = "stdav"
    DrinkFactory(user=main_user, date=date(2026, 1, 10), stdav=3)
    DrinkFactory(user=main_user, date=date(2025, 1, 10), stdav=2)

    result = TrendsTab.build(main_user, 2026, date(2026, 3, 1))

    assert result["chart_trend"].daily[8:11] == [0.0, 3.0, 0.0]
    cumulative = result["chart_cumulative"]
    assert (cumulative.this_year[-1], cumulative.last_year[-1]) == (3.0, 2.0)
    # this year's total, then last year's
    assert result["cards"][3].note == "3.0 / 2.0 Std Av"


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


def test_trends_tab_build_plots_the_selected_year_when_it_is_empty(main_user):
    DrinkFactory(user=main_user, date=date(2026, 1, 10), stdav=3)

    result = TrendsTab.build(main_user, 2027, date(2026, 8, 3))

    assert result["chart_trend"].categories[0] == "2027-01-01"
    assert result["chart_cumulative"].categories[0] == "2027-01-01"


@pytest.mark.parametrize(
    "title",
    [
        pytest.param(_("Trend (2 weeks)"), id="two_weeks"),
        pytest.param(_("Trend (month)"), id="month"),
        pytest.param(_("Trend (90 days)"), id="ninety_days"),
        pytest.param(_("This year vs last"), id="year_to_date"),
        pytest.param(_("Year-end forecast"), id="forecast"),
    ],
)
def test_trends_tab_build_cards_of_a_coming_year_read_no_data(main_user, title):
    # dated late in the year, so a window ending Dec 31 would reach it
    DrinkFactory(date=date(2027, 12, 20), stdav=12)
    DrinkFactory(date=date(2026, 1, 10), stdav=5)

    cards = TrendsTab.build(main_user, 2027, date(2026, 11, 3))["cards"]
    card = next(card for card in cards if card.title == title)

    assert (card.value, card.note) == ("", _("No data"))
