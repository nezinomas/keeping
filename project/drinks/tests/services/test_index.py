from datetime import date

import pytest
from django.urls import reverse

from ....core.lib import stat_card
from ....core.lib.day_stats import PastRecord
from ...lib.drink_quantity import DrinkQuantity
from ...lib.drink_types import DrinkType
from ...lib.drinks_frequency import FrequencyStats
from ...lib.drinks_options import DrinkConverter
from ...lib.drinks_stats import DataRow, DrinkStats
from ...services.index_tab import IndexBuilder, IndexTab
from ...services.model_services import DrinkTargetDTO
from ..factories import DrinkFactory, DrinkTargetFactory
from .card_notes import ARROW_NOTE

DRINKING_DAY_DEFINITION = (
    "Kalendorinės dienos, kuriomis užfiksuotas bent vienas vartojimas."
)


@pytest.fixture(name="drink_converter")
def fixture_drink_converter():
    return DrinkConverter("beer")


def _row(dt: date, stdav: float, qty: float = 0.0) -> DataRow:
    return DataRow(date=dt, stdav=stdav, qty=qty)


def _frequency(
    current=(), past=(), today=date(1999, 1, 10), year=1999
) -> FrequencyStats:
    return FrequencyStats(
        current_daily=current, past_daily=past, year=year, today=today
    )


def _stats(converter: DrinkConverter, stdav: float, year: int) -> DrinkStats:
    """All drunk on 1 January of the two days reached: the average is half the total."""
    day = date(year, 1, 1)
    rows = [_row(day, stdav, converter.stdav_to_servings(stdav))] if stdav else []

    return DrinkStats(converter, rows, year=year, today=date(year, 1, 2))


def _card_builder(
    drink_converter, stdav=0.0, past_stdav=0.0, limit=0.0, year=1999, **kwargs
):
    kwargs.setdefault("today", date(1999, 6, 1))
    past = [_row(date(year - 1, 1, 1), past_stdav)] if past_stdav else []
    kwargs.setdefault("frequency_stats", _frequency(past=past, year=year))
    if limit:
        amount = DrinkQuantity(stdav=limit, drink_type=DrinkType.STDAV)
        kwargs.setdefault("target", DrinkTargetDTO(target_id=1, amount=amount))

    return IndexBuilder(
        converter=drink_converter,
        drink_stats=_stats(drink_converter, stdav, year),
        previous_stats=_stats(drink_converter, past_stdav, year - 1),
        **kwargs,
    )


@pytest.mark.parametrize(
    "year, expect",
    [
        pytest.param(
            2019,
            [
                ("Alus, 0,5L", 273.5, 0.97, 6.67, 27.35, False),
                ("Vynas, 0,75L", 85.47, 0.3, 2.08, 8.55, False),
                ("Degtinė, 1L", 17.09, 0.06, 0.42, 1.71, False),
                ("Std Av", 683.75, 2.42, 16.68, 68.38, True),
            ],
            id="std_av_of_the_running_year",
        ),
        pytest.param(
            1999,
            [
                ("Alus, 0,5L", 273.5, 0.75, 5.26, 22.79, False),
                ("Vynas, 0,75L", 85.47, 0.23, 1.64, 7.12, False),
                ("Degtinė, 1L", 17.09, 0.05, 0.33, 1.42, False),
                ("Std Av", 683.75, 1.87, 13.15, 56.98, True),
            ],
            id="std_av_of_a_finished_year",
        ),
    ],
)
def test_tbl_std_av_reads_the_year_in_every_drink_type(drink_converter, year, expect):
    builder = _card_builder(
        drink_converter, stdav=683.75, year=year, today=date(2019, 10, 10)
    )

    actual = [
        (
            row.title,
            round(row.total, 2),
            round(row.per_day, 2),
            round(row.per_week, 2),
            round(row.per_month, 2),
            row.is_total,
        )
        for row in builder.tbl_std_av().items
    ]

    assert actual == expect


@pytest.mark.parametrize(
    "latest, value, note",
    [
        pytest.param(PastRecord(date(1999, 1, 1)), "4", "1999-01-01", id="this_year"),
        pytest.param(PastRecord(date(1998, 12, 20)), "16", "1998-12-20", id="before"),
    ],
)
def test_card_dry_days_with_data(latest, value, note, drink_converter):
    card = _card_builder(
        drink_converter, latest=latest, today=date(1999, 1, 5)
    ).get_cards()[0]

    assert card.state == "neutral"
    assert card.value == value
    assert card.note == note


@pytest.mark.parametrize(
    "stdav, past, note, state, show_icon, improving, arrow_key",
    [
        pytest.param(
            *(250, 0, "Std Av šiais metais", "neutral", False, False, ()), id="alone"
        ),
        pytest.param(
            *(250, 200, "Pernai 200", "worsening", True, False, (ARROW_NOTE,)),
            id="more_than_last_year",
        ),
        pytest.param(
            *(200, 250, "Pernai 250", "improving", True, True, (ARROW_NOTE,)),
            id="less_than_last_year",
        ),
    ],
)
def test_card_std_drinks_reads_the_year_total(
    drink_converter, stdav, past, note, state, show_icon, improving, arrow_key
):
    card = _card_builder(drink_converter, stdav=stdav, past_stdav=past).get_cards()[2]

    # a count of drinks, so no unit beside it
    assert (card.value, card.unit) == (str(stdav), "")
    assert card.note == note
    assert card.state == state
    assert card.show_icon is show_icon
    assert card.improving is improving
    assert card.explanation == arrow_key


@pytest.mark.parametrize(
    "drink_type, stdav, target, state, value, unit, note, explained_in",
    [
        # 1 Std Av of beer is 200 ml, and the total is drunk over two days
        pytest.param(
            "beer", 3.0, 250.0, "high", "300", "ml", "50 {over}", "ml", id="over"
        ),
        pytest.param(
            "beer", 3.0, 400.0, "low", "300", "ml", "100 {under}", "ml", id="under"
        ),
        # 17.6 Std Av of wine over two days is 825.0000000000001 ml a day
        pytest.param(
            "wine", 17.6, 825.0, "low", "825", "ml", "0 {under}", "ml", id="equal"
        ),
        pytest.param(
            "beer", 3.0, 0.0, "neutral", "300", "ml", "{none}", "ml", id="no_limit"
        ),
        pytest.param(
            "stdav",
            6.0,
            2.5,
            "high",
            "3,0",
            "",
            "0,5 {over}",
            "Std Av",
            id="stdav_over",
        ),
    ],
)
def test_card_avg_per_day_reads_against_the_limit(
    drink_type, stdav, target, state, value, unit, note, explained_in
):
    """Std Av is shown as typed: the explanation names the unit, the figure does not."""
    card = _card_builder(
        DrinkConverter(drink_type), stdav=stdav, limit=target
    ).get_cards()[3]

    assert card.state == state
    assert card.value == value
    assert card.unit == unit
    assert card.note == note.format(
        over="daugiau nei riba", under="mažiau nei riba", none="Riba nenustatyta"
    )
    assert card.explanation == (f"{explained_in} per kalendorinę dieną",)
    # no last year, so no arrow
    assert card.show_icon is False


@pytest.mark.parametrize(
    "drink_type, stdav, target, past, state, value, last_year, improving, unit",
    [
        # the Drink Target is a real threshold, so it keeps the colour; the
        # baseline only points the arrow. Totals over two days, 200 ml a Std Av
        pytest.param(
            *("beer", 3.0, 400.0, 2.8, "low", "300", "280", False, "ml"),
            id="more_than_last_year",
        ),
        pytest.param(
            *("beer", 3.0, 400.0, 3.2, "low", "300", "320", True, "ml"),
            id="less_than_last_year",
        ),
        pytest.param(
            *("beer", 3.0, 0.0, 3.2, "improving", "300", "320", True, "ml"),
            id="no_limit",
        ),
        # a baseline left in millilitres would sit beside a figure in Std Av
        pytest.param(
            *("stdav", 6.0, 2.5, 4.0, "high", "3,0", "2,0", False, "Std Av"),
            id="both_years_in_std_av",
        ),
    ],
)
def test_card_avg_per_day_notes_last_year(
    drink_type, stdav, target, past, state, value, last_year, improving, unit
):
    card = _card_builder(
        DrinkConverter(drink_type), stdav=stdav, limit=target, past_stdav=past
    ).get_cards()[3]

    assert card.value == value
    assert card.state == state
    assert card.note == f"Pernai {last_year}"
    assert card.show_icon is True
    assert card.improving is improving
    # the card has an arrow, so its tooltip has to say what the arrow compares
    assert card.explanation == (f"{unit} per kalendorinę dieną", ARROW_NOTE)


@pytest.mark.parametrize(
    "past, note, state, show_icon, arrow_key",
    [
        pytest.param(0.0, "šiais metais", "neutral", False, (), id="alone"),
        pytest.param(
            *(200.0, "Pernai 2,0", "worsening", True, (ARROW_NOTE,)), id="last_year"
        ),
    ],
)
def test_card_pure_alcohol_reads_the_year_total(
    drink_converter, past, note, state, show_icon, arrow_key
):
    card = _card_builder(drink_converter, stdav=250.0, past_stdav=past).get_cards()[4]

    assert card.value == "2,5"  # 250 std av of 10 ml each
    assert card.unit == "L"
    assert card.note == note
    assert card.state == state
    assert card.show_icon is show_icon
    assert card.explanation == arrow_key


@pytest.mark.parametrize(
    "current_days, past_days, note, state, show_icon, share, arrow_key",
    [
        # 4 drinking days out of the 10 elapsed, against 2 last year
        pytest.param(
            *(4, 2, "Pernai 2", "worsening", True, "40%", (ARROW_NOTE,)), id="more"
        ),
        pytest.param(
            *(1, 2, "Pernai 2", "improving", True, "10%", (ARROW_NOTE,)), id="fewer"
        ),
        # no arrow, so no key to one, and the share is the note too
        pytest.param(
            *(4, 0, "40% metų dienų iki šiandien", "neutral", False, "40%", ()),
            id="without_a_prior_year",
        ),
    ],
)
def test_card_drinking_days_reads_against_last_year(
    drink_converter, current_days, past_days, note, state, show_icon, share, arrow_key
):
    current = [_row(date(1999, 1, i), 3) for i in range(1, current_days + 1)]
    past = [_row(date(1998, 1, i), 3) for i in range(1, past_days + 1)]

    card = _card_builder(
        drink_converter, frequency_stats=_frequency(current, past)
    ).get_cards()[1]

    assert card.value == str(current_days)
    assert (card.note, card.state, card.show_icon) == (note, state, show_icon)
    # a reading, a definition and a key to the arrow: a paragraph each
    assert card.explanation == (
        f"{share} metų dienų iki šiandien",
        DRINKING_DAY_DEFINITION,
        *arrow_key,
    )


@pytest.mark.parametrize(
    "days, today, share",
    [
        # a finished year's share is of all 365 days, and nothing is "so far"
        pytest.param(4, date(2000, 6, 1), "1% metų dienų", id="a_year_already_over"),
        # 1 day of 8 is 12.5 %
        pytest.param(
            1, date(1999, 1, 8), "13% metų dienų iki šiandien", id="a_half_rounds_up"
        ),
        # 57.5 %, which 23 / 40 * 100 falls a hair short of
        pytest.param(
            23,
            date(1999, 2, 9),
            "58% metų dienų iki šiandien",
            id="a_half_no_float_has",
        ),
    ],
)
def test_card_drinking_days_states_its_share(drink_converter, days, today, share):
    current = [_row(date(1999, 1, i), 3) for i in range(1, days + 1)]

    card = _card_builder(
        drink_converter, frequency_stats=_frequency(current, today=today)
    ).get_cards()[1]

    assert card.explanation[0] == share


@pytest.mark.django_db
@pytest.mark.parametrize(
    "today, drinks, months, january",
    [
        pytest.param(
            "2000-03-01", [], 12, (0.0, 0.0), id="finished_year_without_drinks"
        ),
        pytest.param(
            "1999-01-19",
            [date(1999, 1, 10), date(1999, 1, 20)],
            1,
            (2.5 / 31 * 200, 1.0),
            id="running_month_without_the_drink_dated_ahead",
        ),
    ],
)
def test_index_tab_build_charts_end_at_the_month_reached(
    main_user, today, drinks, months, january
):
    main_user.drink_type = "beer"
    # a month the year has not reached is not a month with no Drinks in it
    for drink_date in drinks:
        DrinkFactory(date=drink_date, stdav=2.5)
    actual = IndexTab.build(main_user, 1999, date.fromisoformat(today))

    consumption, quantity = january
    assert actual["chart_consumption"].data == pytest.approx(
        [consumption] + [0.0] * (months - 1)
    )
    assert actual["chart_quantity"].data == [quantity] + [0.0] * (months - 1)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "drinks, rows",
    [
        pytest.param(
            [date(2026, 1, 2)],
            ["Alus, 0,5L", "Vynas, 0,75L", "Degtinė, 1L", "Std Av"],
            id="one_row_per_drink_type",
        ),
        pytest.param([], [], id="none_without_a_drink"),
    ],
)
def test_index_tab_build_conversion_rows_need_a_drink(main_user, drinks, rows):
    for drink_date in drinks:
        DrinkFactory(date=drink_date, stdav=2.5)

    actual = IndexTab.build(main_user, 2026, date(2026, 11, 3))

    assert [row.title for row in actual["tbl_std_av"].items] == rows


@pytest.mark.django_db
def test_index_tab_build_frequency_cards_read_the_daily_rows(main_user):
    # two Drinks on one day and one on another: two Drinking days, not three
    # rows — the count DrinkStats' monthly rows could not have produced
    DrinkFactory(date=date(1999, 1, 10), stdav=2.5)
    DrinkFactory(date=date(1999, 1, 10), stdav=2.5)
    DrinkFactory(date=date(1999, 2, 20), stdav=5.0)
    DrinkFactory(date=date(1998, 1, 10), stdav=2.5)

    cards = IndexTab.build(main_user, 1999, date(1999, 6, 1))["cards"]

    assert cards[1].value == "2"
    assert cards[1].state == "worsening"  # 2 days against last year's 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "year, today, drink_type, quantity, value, unit, amount",
    [
        pytest.param(
            1999, "1999-06-01", "beer", 100, "100", "ml", "36,5 L", id="volume"
        ),
        # Std Av is read as typed: the figure keeps its decimal and carries no unit
        pytest.param(
            1999, "1999-06-01", "stdav", 2.5, "2,5", "", "912,5 Std Av", id="stdav"
        ),
        pytest.param(
            1999, "1999-06-01", "stdav", 1, "1,0", "", "365,0 Std Av", id="one_std_av"
        ),
        pytest.param(
            1999, "1999-06-01", "stdav", 2.25, "2,3", "", "821,3 Std Av", id="a_half"
        ),
        pytest.param(
            2000, "2001-03-01", "beer", 100, "100", "ml", "36,6 L", id="empty_leap_year"
        ),
    ],
)
def test_index_tab_build_limit_has_data(
    main_user, year, today, drink_type, quantity, value, unit, amount
):
    main_user.drink_type = drink_type
    target = DrinkTargetFactory(
        user=main_user, year=year, quantity=quantity, drink_type=drink_type
    )

    card = IndexTab.build(main_user, year, date.fromisoformat(today))["cards"][5]

    assert card.title == "Dienos riba"
    assert card.state == stat_card.NEUTRAL
    assert card.value == value
    assert card.unit == unit
    assert card.note == f"{amount} per metus"
    assert card.edit_url == reverse("drinks:target_update", kwargs={"pk": target.pk})


@pytest.mark.django_db
def test_index_tab_build_limit_no_target(main_user):
    card = IndexTab.build(main_user, 1999, date(1999, 6, 1))["cards"][5]

    assert card.title == "Dienos riba"
    assert card.state == stat_card.EMPTY
    assert card.value == ""
    assert card.unit == ""
    assert card.note == "Riba nenustatyta"
    assert card.edit_url == reverse("drinks:target_new")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "year, value, note",
    [
        pytest.param(2024, "213", "2024-06-01", id="a_finished_year_to_its_end"),
        pytest.param(2025, "578", "2024-06-01", id="a_finished_year_without_a_drink"),
        pytest.param(2026, "9", "2026-03-01", id="the_running_year_to_today"),
    ],
)
def test_index_tab_build_days_dry_end_with_the_year(main_user, year, value, note):
    DrinkFactory(date=date(2024, 6, 1), stdav=2.5)
    DrinkFactory(date=date(2026, 3, 1), stdav=2.5)
    DrinkFactory(date=date(2026, 3, 20), stdav=2.5)  # dated ahead

    card = IndexTab.build(main_user, year, date(2026, 3, 10))["cards"][0]

    assert (card.title, card.value, card.note) == ("Blaivios dienos", value, note)


@pytest.mark.django_db
def test_index_tab_build_limit_of_a_stored_0_edits_that_target(main_user):
    target = DrinkTargetFactory(user=main_user, year=1999, quantity=0)

    card = IndexTab.build(main_user, 1999, date(1999, 6, 1))["cards"][5]

    # a new target would be refused: the year already has one
    assert (card.note, card.edit_url) == (
        "Riba nenustatyta",
        reverse("drinks:target_update", kwargs={"pk": target.pk}),
    )


@pytest.mark.django_db
def test_index_tab_build_states_last_year_only_as_far_as_today(main_user):
    """Last year's 1 June is in the baseline the cards state, its 2 June is not: the
    Year boundary cuts it off by the day, not the month."""
    DrinkFactory(date=date(1999, 1, 10), stdav=2.5)
    DrinkFactory(date=date(1998, 6, 1), stdav=10.0)
    DrinkFactory(date=date(1998, 6, 2), stdav=100.0)

    cards = {
        card.title: card
        for card in IndexTab.build(main_user, 1999, date(1999, 6, 1))["cards"]
    }

    # 10 Std Av is 2000 ml of beer over 152 days, and 0.1 l of pure alcohol
    assert [
        cards[title].note
        for title in ("Std vnt.", "Vidutiniškai per dieną", "Grynas alkoholis")
    ] == ["Pernai 10", "Pernai 13", "Pernai 0,1"]


@pytest.mark.django_db
def test_index_tab_build_compares_with_a_last_year_dry_to_date(main_user):
    """Last year's only Drink is a day past the date it is read to: it was a year, and
    a dry one so far, so each card compares with 0."""
    DrinkFactory(date=date(1999, 1, 10), stdav=2.5)
    DrinkFactory(date=date(1998, 6, 2), stdav=10.0)

    cards = IndexTab.build(main_user, 1999, date(1999, 6, 1))["cards"][1:5]

    assert [(card.title, card.note, card.state) for card in cards] == [
        ("Vartojimo dienos", "Pernai 0", "worsening"),
        ("Std vnt.", "Pernai 0", "worsening"),
        ("Vidutiniškai per dieną", "Pernai 0", "worsening"),
        ("Grynas alkoholis", "Pernai 0,0", "worsening"),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "drink_type, avg, targets, limit, decimals",
    [
        # one 2.5 Std Av Drink is one 500 ml beer; Jan 1 to Jun 1 is 152 days,
        # so 500 / 152 ml and 2.5 / 152 Std Av a day
        pytest.param("beer", 3.28947, [100], (100.0, True), 0, id="volume"),
        pytest.param("stdav", 0.016447, [2.5], (2.5, True), 1, id="stdav"),
        pytest.param("beer", 3.28947, [], (0.0, False), 0, id="no_target"),
    ],
)
def test_chart_consumption_reads_in_the_users_drink_type(
    main_user, drink_type, avg, targets, limit, decimals
):
    """No Drink Target is a state of its own, so the chart draws no limit."""
    main_user.drink_type = drink_type
    DrinkFactory(date=date(1999, 1, 10), stdav=2.5)
    for quantity in targets:
        DrinkTargetFactory(
            user=main_user, year=1999, quantity=quantity, drink_type=drink_type
        )

    chart = IndexTab.build(main_user, 1999, date(1999, 6, 1))[
        "chart_consumption"
    ].as_dict

    amount, is_set = limit
    assert chart["limit"] == {"amount": amount, "is_set": is_set}
    # 1e-5 is tighter than a 153-day denominator's shift (2e-2 and 1e-4)
    assert chart["avg"] == pytest.approx(avg, abs=1e-5)
    assert chart["decimals"] == decimals


@pytest.mark.django_db
@pytest.mark.parametrize(
    "year, expect",
    [
        pytest.param(1999, True, id="a_year_running"),
        pytest.param(2000, False, id="a_coming_year"),
    ],
)
def test_chart_consumption_draws_the_year_average_once_a_day_has_gone(
    main_user, year, expect
):
    DrinkFactory(date=date(year, 1, 10), stdav=2.5)

    chart = IndexTab.build(main_user, year, date(1999, 6, 1))["chart_consumption"]

    assert chart.as_dict["has_avg"] is expect


@pytest.fixture(name="coming_year_cards", scope="module")
def fixture_coming_year_cards(django_db_setup, draw_once):
    with draw_once(date(1999, 1, 1)) as (user, _):
        DrinkFactory(user=user, date=date(2027, 1, 2), stdav=12)
        DrinkFactory(user=user, date=date(2026, 1, 10), stdav=5)

        cards = IndexTab.build(user, 2027, date(2026, 11, 3))["cards"]

        return [(card.title, card.value, card.note, card.show_icon) for card in cards]


NO_DATA = "Nėra duomenų"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "title, value, note",
    [
        pytest.param(
            "Blaivios dienos", "297", "2026-01-10", id="days_dry_since_the_last_drink"
        ),
        pytest.param("Vartojimo dienos", "", NO_DATA, id="drinking_days_wait"),
        pytest.param("Std vnt.", "", NO_DATA, id="std_drinks_wait"),
        pytest.param("Vidutiniškai per dieną", "", NO_DATA, id="avg_per_day_waits"),
        pytest.param("Grynas alkoholis", "", NO_DATA, id="pure_alcohol_waits"),
    ],
)
@pytest.mark.no_main_user
def test_index_tab_build_cards_of_a_coming_year(coming_year_cards, title, value, note):
    # one card of the title, so a second copy fails too
    assert [card for card in coming_year_cards if card[0] == title] == [
        (title, value, note, False)
    ]


@pytest.mark.django_db
def test_index_tab_build_calendar_leaves_a_drink_dated_ahead_blank(main_user):
    DrinkFactory(date=date(1999, 1, 10), stdav=2.5)
    DrinkFactory(date=date(1999, 1, 20), stdav=2.5)

    calendar = IndexTab.build(main_user, 1999, date(1999, 1, 19))["calendar"]
    day = calendar.months[0].days[19]

    assert (day.day, day.is_future, day.level, day.label, day.gap) == (
        20,
        True,
        0,
        "",
        0,
    )
