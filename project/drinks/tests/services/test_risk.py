import json
from datetime import date

import pytest
from django.utils.translation import gettext as _

from ....core.lib.stat_card import Card
from ...lib.drinks_risk import (
    WEEKLY_HIGH_RISK_STDAV,
    WEEKLY_LOW_RISK_STDAV,
    RiskStats,
)
from ...lib.drinks_stats import DataRow
from ...services.risk_tab import (
    MonthlyHeavyDaysChartViewModel,
    RiskTab,
    RiskViewModelBuilder,
    WeeklyRiskChartViewModel,
)
from ..factories import DrinkFactory

pytestmark = pytest.mark.django_db


def _row(dt: date, stdav: float) -> DataRow:
    return DataRow(date=dt, stdav=stdav, qty=0.0)


def _card(cards, title):
    return next(c for c in cards if c.title == title)


def test_chart_weekly_view_model():
    # 2026-01-05 is a Monday, so it is its own week's label
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), 7)], year=2026, today=date(2026, 3, 1)
    )

    vm = RiskViewModelBuilder(stats).chart_weekly()

    assert isinstance(vm, WeeklyRiskChartViewModel)
    assert vm.low_risk == 11.2
    assert vm.high_risk == 28.0
    index = vm.categories.index("2026-01-05")
    assert vm.data[index] == 7.0
    assert vm.week_ends[index] == "2026-01-11"  # Sunday of that week
    assert len(vm.categories) == len(vm.data) == len(vm.week_ends)
    assert set(vm.text) == {
        "unit",
        "weekly",
        "guideline",
        "high_risk_guideline",
    }


def test_chart_weekly_as_dict_is_json_serializable():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), 7)], year=2026, today=date(2026, 3, 1)
    )

    actual = RiskViewModelBuilder(stats).chart_weekly().as_dict
    serialized = json.loads(json.dumps(actual))

    assert serialized["low_risk"] == 11.2
    assert serialized["categories"][0] == "2025-12-29"
    assert serialized["week_ends"][0] == "2026-01-04"


def test_chart_heavy_days_view_model():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 1), 7)], year=2026, today=date(2026, 12, 31)
    )

    vm = RiskViewModelBuilder(stats).chart_heavy_days()

    assert isinstance(vm, MonthlyHeavyDaysChartViewModel)
    assert len(vm.categories) == 12
    assert len(vm.data) == 12
    assert vm.data[0] == 1
    assert vm.low_risk == 3.0
    assert vm.high_risk == 6.0
    assert set(vm.text) == {
        "heavy",
        "definition",
        "guideline",
        "high_risk_guideline",
    }


def test_chart_heavy_days_names_the_heavy_day_threshold():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 1), 7)], year=2026, today=date(2026, 12, 31)
    )

    vm = RiskViewModelBuilder(stats).chart_heavy_days()

    assert vm.text["definition"] == f"{_('Heavy day')}: > 6 Std Av"


def test_chart_heavy_days_as_dict_is_json_serializable():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 1), 7)], year=2026, today=date(2026, 12, 31)
    )

    actual = RiskViewModelBuilder(stats).chart_heavy_days().as_dict
    serialized = json.loads(json.dumps(actual))

    assert serialized["data"][0] == 1
    assert len(serialized["categories"]) == 12
    assert serialized["low_risk"] == 3.0
    assert serialized["high_risk"] == 6.0


def _week_of(stdav):
    # a Monday, in the second of the two weeks the year has reached
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), stdav)],
        year=2026,
        today=date(2026, 1, 11),
    )
    return RiskViewModelBuilder(stats).chart_weekly()


def _february_of(heavy_days):
    rows = [_row(date(2026, 2, day), 7) for day in range(1, heavy_days + 1)]
    stats = RiskStats(current_daily=rows, year=2026, today=date(2026, 12, 31))
    return RiskViewModelBuilder(stats).chart_heavy_days()


@pytest.mark.parametrize(
    "chart, figure, expected",
    [
        pytest.param(_week_of, 11.2, "low", id="week_at_the_guideline"),
        pytest.param(_week_of, 11.3, "medium", id="week_over_the_guideline"),
        pytest.param(_week_of, 28.0, "medium", id="week_at_the_threshold"),
        pytest.param(_week_of, 28.1, "high", id="week_over_the_threshold"),
        pytest.param(_february_of, 3, "low", id="month_at_the_guideline"),
        pytest.param(_february_of, 4, "medium", id="month_over_the_guideline"),
        pytest.param(_february_of, 6, "medium", id="month_at_the_threshold"),
        pytest.param(_february_of, 7, "high", id="month_over_the_threshold"),
    ],
)
def test_each_bar_carries_its_risk_band(chart, figure, expected):
    actual = chart(figure).as_dict

    bars = list(zip(actual["data"], actual["states"], strict=True))
    empty_after = [(0, "low")] * (len(bars) - 2)
    assert bars == [(0, "low"), (figure, expected), *empty_after]


def test_get_cards_returns_four_view_models():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), 7)], year=2026, today=date(2026, 3, 1)
    )

    cards = RiskViewModelBuilder(stats).get_cards()

    assert len(cards) == 4
    assert all(isinstance(c, Card) for c in cards)
    assert [c.title for c in cards] == [
        _("This week"),
        _("Worst week"),
        _("Weeks over guideline"),
        _("Heavy days"),
    ]


def test_this_week_card_low():
    stats = RiskStats(
        current_daily=[_row(date(2026, 2, 9), 3)], year=2026, today=date(2026, 2, 11)
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), _("This week"))

    assert card.state == "low"
    assert card.value == "3.0"
    assert card.show_icon is False


def test_this_week_card_high():
    stats = RiskStats(
        current_daily=[_row(date(2026, 2, 9), 30)], year=2026, today=date(2026, 2, 11)
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), _("This week"))

    assert card.state == "high"


def test_worst_week_card_empty_without_data():
    card = _card(
        RiskViewModelBuilder(
            RiskStats(current_daily=[], year=2026, today=date(2026, 3, 1))
        ).get_cards(),
        _("Worst week"),
    )

    assert card.state == "empty"
    assert card.value == ""


def test_worst_week_card_high():
    stats = RiskStats(
        current_daily=[_row(date(2026, 2, 9), 30)], year=2026, today=date(2026, 3, 1)
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), _("Worst week"))

    assert card.state == "high"
    assert card.value == "30.0"
    # note shows the full week range: Monday – Sunday
    assert card.note == "2026-02-09 – 2026-02-15"


def test_count_card_improving():
    # weeks over the 11.2 std av guideline: 1 this year vs 2 last year
    current = [_row(date(2026, 1, 5), 15)]
    past = [_row(date(2025, 1, 6), 15), _row(date(2025, 2, 3), 20)]

    card = _card(
        RiskViewModelBuilder(
            RiskStats(
                current_daily=current,
                past_daily=past,
                year=2026,
                today=date(2026, 6, 1),
            )
        ).get_cards(),
        _("Weeks over guideline"),
    )

    assert card.state == "improving"
    assert card.show_icon is True
    assert card.value == "1"
    assert card.note == "1 / 2"


def test_count_card_worsening():
    current = [_row(date(2026, 1, 5), 15), _row(date(2026, 2, 2), 20)]
    past = [_row(date(2025, 1, 6), 15)]

    card = _card(
        RiskViewModelBuilder(
            RiskStats(
                current_daily=current,
                past_daily=past,
                year=2026,
                today=date(2026, 6, 1),
            )
        ).get_cards(),
        _("Weeks over guideline"),
    )

    assert card.state == "worsening"


def test_count_card_neutral_without_past():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), 15)], year=2026, today=date(2026, 6, 1)
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), _("Weeks over guideline"))

    assert card.state == "neutral"
    assert card.show_icon is False
    assert card.value == "1"


def test_heavy_days_explanation_holds_threshold_and_comparison():
    current = [_row(date(2026, 1, 1), 7)]
    past = [_row(date(2025, 1, 1), 7), _row(date(2025, 2, 1), 8)]

    card = _card(
        RiskViewModelBuilder(
            RiskStats(
                current_daily=current,
                past_daily=past,
                year=2026,
                today=date(2026, 6, 1),
            )
        ).get_cards(),
        _("Heavy days"),
    )

    # the descriptive text lives in the collapsible explanation, not the note
    assert card.note == "1 / 2"
    # the definition and the key to the two numbers are separate paragraphs
    assert card.explanation == (
        _("Days with more than %(threshold)s Std Av in a single day.")
        % {"threshold": "6"},
        _("The two numbers are this year and last year, up to the same date."),
    )


def test_weeks_over_explanation_holds_guideline():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 5), 15)], year=2026, today=date(2026, 6, 1)
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), _("Weeks over guideline"))

    # no prior year -> explanation is the definition only (no comparison sentence)
    assert card.note == _("No prior year")
    assert card.explanation == (
        _("Weeks whose total exceeds the low-risk guideline of %(threshold)s Std Av.")
        % {"threshold": "11.2"},
    )


def test_zone_cards_have_no_explanation():
    # This week / Worst week are levels, not comparisons -> no collapsible
    cards = RiskViewModelBuilder(
        RiskStats(
            current_daily=[_row(date(2026, 1, 5), 5)], year=2026, today=date(2026, 6, 1)
        )
    ).get_cards()

    assert _card(cards, _("This week")).explanation == ()
    assert _card(cards, _("Worst week")).explanation == ()


def test_risk_tab_build_returns_cards_and_charts(main_user):
    DrinkFactory(user=main_user, date=date(2026, 1, 10), stdav=7)
    DrinkFactory(user=main_user, date=date(2025, 1, 10), stdav=2)

    result = RiskTab.build(main_user, 2026, date(2026, 3, 1))

    assert set(result) == {"cards", "chart_weekly", "chart_heavy"}
    assert len(result["cards"]) == 4
    assert isinstance(result["chart_weekly"], WeeklyRiskChartViewModel)


def test_risk_tab_build_handles_no_data(main_user):
    result = RiskTab.build(main_user, 2026, date(2026, 3, 1))

    assert len(result["cards"]) == 4
    assert result["chart_weekly"].data == [0.0] * 9


@pytest.mark.parametrize("drink_type", ["beer", "wine", "vodka", "stdav"])
def test_risk_tab_build_is_the_same_tab_under_every_drink_type(drink_type, main_user):
    """Nothing on this tab follows the drink-type dropdown.

    Every figure here is read against a guideline defined in Std Av, so
    converting any of them would leave the plot lines and the band colours
    marking levels the data no longer measures.

    As on the Habits tab, this has to be asserted against ``build`` rather than
    ``RiskViewModelBuilder``: the builder is handed a ``RiskStats`` and never
    sees a drink type, so a test parametrizing one at that layer cannot fail.
    ``build`` is where it arrives — ``ConsumptionYear`` annotates ``DataRow.qty``
    off ``user.drink_type``.
    """
    main_user.drink_type = drink_type
    DrinkFactory(user=main_user, date=date(2026, 2, 9), stdav=15)  # a Monday

    result = RiskTab.build(main_user, 2026, date(2026, 3, 1))
    weekly, heavy = result["chart_weekly"], result["chart_heavy"]

    # the week keeps its Std Av total, and the guidelines it is banded against
    assert weekly.data[weekly.categories.index("2026-02-09")] == 15.0
    assert weekly.low_risk == WEEKLY_LOW_RISK_STDAV
    assert weekly.high_risk == WEEKLY_HIGH_RISK_STDAV
    assert weekly.text["unit"] == "Std Av"

    # 15 Std Av in one day is over the Heavy day threshold, in February
    assert heavy.data[1] == 1

    cards = result["cards"]
    assert _card(cards, _("Worst week")).value == "15.0"
    assert _card(cards, _("Worst week")).state == "medium"
    assert _card(cards, _("Heavy days")).value == "1"
    assert _card(cards, _("Weeks over guideline")).value == "1"


@pytest.mark.parametrize(
    "title, value",
    [
        pytest.param(_("This week"), "", id="this_week_not_reached"),
        pytest.param(_("Worst week"), "12.0", id="worst_week_a_total"),
        pytest.param(_("Weeks over guideline"), "1", id="weeks_over_a_count"),
        pytest.param(_("Heavy days"), "1", id="heavy_days_a_count"),
    ],
)
def test_risk_tab_build_cards_of_a_coming_year(main_user, title, value):
    DrinkFactory(date=date(2027, 1, 2), stdav=12)
    DrinkFactory(date=date(2026, 1, 10), stdav=5)

    card = _card(RiskTab.build(main_user, 2027, date(2026, 11, 3))["cards"], title)

    assert card.value == value
