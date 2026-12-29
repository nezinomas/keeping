from datetime import date

import pytest

from ....core.tests.utils import MONTH_NAMES
from ...lib.drinks_risk import RiskStats
from ...lib.drinks_stats import DataRow
from ...services.risk_tab import (
    MonthlyHeavyDaysChartViewModel,
    RiskTab,
    RiskViewModelBuilder,
)
from ..factories import DrinkFactory
from .card_notes import TWO_NUMBERS_NOTE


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

    assert vm.low_risk == 11.2
    assert vm.high_risk == 28.0
    index = vm.categories.index("2026-01-05")
    assert vm.data[index] == 7.0
    # the Sundays of the year's first week, begun in 2025, and of that one
    assert vm.week_ends[:2] == ["2026-01-04", "2026-01-11"]
    assert len(vm.categories) == len(vm.data) == len(vm.week_ends)
    assert vm.text == {
        "unit": "Std Av",
        "weekly": "Savaitės vartojimas",
        "guideline": "Mažos rizikos riba",
        "high_risk_guideline": "Aukštos rizikos riba",
    }


def test_chart_heavy_days_view_model():
    stats = RiskStats(
        current_daily=[_row(date(2026, 1, 1), 7)], year=2026, today=date(2026, 12, 31)
    )

    assert RiskViewModelBuilder(stats).chart_heavy_days() == (
        MonthlyHeavyDaysChartViewModel(
            categories=MONTH_NAMES,
            data=[1] + [0] * 11,
            states=["low"] * 12,
            low_risk=3.0,
            high_risk=6.0,
            text={
                "heavy": "Rizikingo vartojimo dienos",
                "definition": "Rizikingo vartojimo diena: > 6 Std Av",
                "guideline": "Mažos rizikos riba",
                "high_risk_guideline": "Aukštos rizikos riba",
            },
        )
    )


def _weeks_of(stdavs):
    # each on a Monday, after the week the year begins in
    rows = [_row(date(2026, 1, 5 + 7 * i), stdav) for i, stdav in enumerate(stdavs)]
    stats = RiskStats(current_daily=rows, year=2026, today=date(2026, 2, 8))
    return RiskViewModelBuilder(stats).chart_weekly()


def _months_of(heavy_days):
    rows = [
        _row(date(2026, month, day), 7)
        for month, days in enumerate(heavy_days, 2)
        for day in range(1, days + 1)
    ]
    stats = RiskStats(current_daily=rows, year=2026, today=date(2026, 6, 30))
    return RiskViewModelBuilder(stats).chart_heavy_days()


@pytest.mark.parametrize(
    "chart, figures, empty_after",
    [
        pytest.param(_weeks_of, [11.2, 11.3, 28.0, 28.1], 1, id="weeks"),
        pytest.param(_months_of, [3, 4, 6, 7], 7, id="months"),
    ],
)
def test_each_bar_carries_its_risk_band(chart, figures, empty_after):
    """At the guideline, over it, at the high-risk threshold, over that."""
    actual = chart(figures).as_dict

    bars = list(zip(actual["data"], actual["states"], strict=True))
    bands = zip(figures, ["low", "medium", "medium", "high"], strict=True)
    assert bars == [(0, "low"), *bands, *[(0, "low")] * empty_after]


@pytest.mark.parametrize(
    "title, stdav, value, state, note",
    [
        pytest.param(
            *("Ši savaitė", 3, "3,0", "low", "Mažos rizikos riba: 11,2 Std Av"),
            id="this_week_low",
        ),
        pytest.param(
            *("Ši savaitė", 30, "30,0", "high", "Mažos rizikos riba: 11,2 Std Av"),
            id="this_week_high",
        ),
        # the whole week, Monday to Sunday, though it is still running
        pytest.param(
            *("Blogiausia savaitė", 30, "30,0", "high", "2026-02-09 – 2026-02-15"),
            id="worst_week_high",
        ),
    ],
)
def test_a_weeks_card_wears_its_risk_band(title, stdav, value, state, note):
    stats = RiskStats(
        current_daily=[_row(date(2026, 2, 9), stdav)],
        year=2026,
        today=date(2026, 2, 11),
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), title)

    assert (card.value, card.state, card.show_icon) == (value, state, False)
    assert card.note == note


def test_worst_week_card_empty_without_data():
    card = _card(
        RiskViewModelBuilder(
            RiskStats(current_daily=[], year=2026, today=date(2026, 3, 1))
        ).get_cards(),
        "Blogiausia savaitė",
    )

    assert card.state == "empty"
    assert card.value == ""


@pytest.mark.parametrize(
    "weeks, past_weeks, state, show_icon, note, explained",
    [
        pytest.param(
            *(1, 2, "improving", True, "1 / 2", (TWO_NUMBERS_NOTE,)), id="improving"
        ),
        pytest.param(
            *(2, 1, "worsening", True, "2 / 1", (TWO_NUMBERS_NOTE,)), id="worsening"
        ),
        # no prior year: nothing compared, so the definition alone explains it
        pytest.param(
            *(1, 0, "neutral", False, "Nėra praėjusių metų", ()), id="without_past"
        ),
    ],
)
def test_weeks_over_guideline_card_reads_against_last_year(
    weeks, past_weeks, state, show_icon, note, explained
):
    # one week a month over the 11.2 Std Av guideline
    stats = RiskStats(
        current_daily=[_row(date(2026, i, 5), 15) for i in range(1, weeks + 1)],
        past_daily=[_row(date(2025, i, 5), 15) for i in range(1, past_weeks + 1)],
        year=2026,
        today=date(2026, 6, 1),
    )

    card = _card(RiskViewModelBuilder(stats).get_cards(), "Savaitės virš ribos")

    assert card.value == str(weeks)
    assert (card.state, card.show_icon, card.note) == (state, show_icon, note)
    # the definition and the key to the two numbers are separate paragraphs
    assert card.explanation == (
        "Savaitės, kurių suma viršija mažos rizikos ribą (11,2 Std Av).",
        *explained,
    )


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
        "Rizikingo vartojimo dienos",
    )

    # the descriptive text lives in the collapsible explanation, not the note
    assert card.note == "1 / 2"
    # the definition and the key to the two numbers are separate paragraphs
    assert card.explanation == (
        "Dienos, kai per parą suvartota daugiau nei 6 Std Av.",
        TWO_NUMBERS_NOTE,
    )


def test_zone_cards_have_no_explanation():
    # This week / Worst week are levels, not comparisons -> no collapsible
    cards = RiskViewModelBuilder(
        RiskStats(
            current_daily=[_row(date(2026, 1, 5), 5)], year=2026, today=date(2026, 6, 1)
        )
    ).get_cards()

    assert _card(cards, "Ši savaitė").explanation == ()
    assert _card(cards, "Blogiausia savaitė").explanation == ()


@pytest.mark.django_db
def test_risk_tab_build_reads_each_year_as_its_own(main_user):
    DrinkFactory(user=main_user, date=date(2026, 1, 10), stdav=7)
    DrinkFactory(user=main_user, date=date(2025, 1, 10), stdav=7)
    DrinkFactory(user=main_user, date=date(2025, 1, 11), stdav=8)

    result = RiskTab.build(main_user, 2026, date(2026, 3, 1))

    # the week of 5 January, and January's Heavy days: this year's alone
    assert result["chart_weekly"].data[:3] == [0.0, 7.0, 0.0]
    assert result["chart_heavy"].data[:2] == [1, 0]
    # one Heavy day this year, two last year
    assert _card(result["cards"], "Rizikingo vartojimo dienos").note == "1 / 2"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "year, today, this_week, over, heavy",
    [
        pytest.param(2027, "2027-01-01", "23,0", "1 / 1", "0 / 0", id="its_first_week"),
        pytest.param(2026, "2027-01-01", "23,0", "2 / 1", "1 / 0", id="its_last_week"),
        # the Drink of 1 January is dated ahead, and last year is read to 31 December
        pytest.param(
            2026, "2026-12-31", "20,0", "2 / 0", "1 / 0", id="its_last_week_running"
        ),
    ],
)
def test_risk_tab_build_reads_a_week_across_new_year_whole(
    main_user, year, today, this_week, over, heavy
):
    # Mondays: 2025-12-29 and 2026-12-28. 12 Std Av make a week over the guideline
    DrinkFactory(date=date(2025, 12, 31), stdav=6)
    DrinkFactory(date=date(2026, 1, 1), stdav=6)
    DrinkFactory(date=date(2026, 12, 29), stdav=20)
    DrinkFactory(date=date(2027, 1, 1), stdav=3)

    actual = RiskTab.build(main_user, year, date.fromisoformat(today))
    cards = actual["cards"]
    weekly = actual["chart_weekly"]

    assert _card(cards, "Ši savaitė").value == this_week
    worst = _card(cards, "Blogiausia savaitė")
    assert (worst.value, worst.note) == (this_week, "2026-12-28 – 2027-01-03")
    assert weekly.data[weekly.categories.index("2026-12-28")] == float(
        this_week.replace(",", ".")
    )
    assert _card(cards, "Savaitės virš ribos").note == over
    # a day of the year beside it counts in the week alone
    assert _card(cards, "Rizikingo vartojimo dienos").note == heavy


@pytest.mark.django_db
def test_risk_tab_build_handles_no_data(main_user):
    result = RiskTab.build(main_user, 2026, date(2026, 3, 1))

    assert [(card.value, card.state) for card in result["cards"]] == [
        ("0,0", "low"),
        ("", "empty"),
        ("0", "neutral"),
        ("0", "neutral"),
    ]
    assert result["chart_weekly"].data == [0.0] * 9


@pytest.mark.django_db
def test_risk_tab_build_reads_std_av_whatever_the_drink_type(main_user):
    """Asserted on ``build``, where the drink type arrives: the builder is handed a
    ``RiskStats`` and never sees one."""
    main_user.drink_type = "wine"
    DrinkFactory(user=main_user, date=date(2026, 2, 9), stdav=15)  # a Monday

    result = RiskTab.build(main_user, 2026, date(2026, 3, 1))
    weekly, heavy = result["chart_weekly"], result["chart_heavy"]

    # the week keeps its Std Av total, and the guidelines it is banded against
    assert weekly.data[weekly.categories.index("2026-02-09")] == 15.0
    assert weekly.low_risk == 11.2
    assert weekly.high_risk == 28.0
    assert weekly.text["unit"] == "Std Av"

    # 15 Std Av in one day is over the Heavy day threshold, in February
    assert heavy.data[1] == 1

    cards = result["cards"]
    assert _card(cards, "Blogiausia savaitė").value == "15,0"
    assert _card(cards, "Blogiausia savaitė").state == "medium"
    assert _card(cards, "Rizikingo vartojimo dienos").value == "1"
    assert _card(cards, "Savaitės virš ribos").value == "1"


@pytest.mark.django_db
def test_risk_tab_build_cards_of_a_coming_year_read_no_data(main_user):
    DrinkFactory(date=date(2027, 1, 2), stdav=12)
    # in the week 2027 begins in, which it has not reached
    DrinkFactory(date=date(2026, 12, 29), stdav=5)

    cards = RiskTab.build(main_user, 2027, date(2026, 12, 30))["cards"]

    assert [(card.title, card.value, card.note, card.show_icon) for card in cards] == [
        ("Ši savaitė", "", "Nėra duomenų", False),
        ("Blogiausia savaitė", "", "Nėra duomenų", False),
        ("Savaitės virš ribos", "", "Nėra duomenų", False),
        ("Rizikingo vartojimo dienos", "", "Nėra duomenų", False),
    ]
