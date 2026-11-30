import re
from datetime import date, datetime, timedelta

import pytest
import time_machine
from django.conf import settings
from django.urls import reverse

from ...core.tests.utils import (
    chart_data,
    count_queries,
    stat_card_tooltips,
    stat_cards,
)
from ..models import CountType
from .factories import CountFactory

pytestmark = pytest.mark.django_db


# the one Counter the factories seed, by the pk its URL carries
def _url(name):
    return reverse(name, kwargs={"pk": CountType.objects.get().pk})


def _content(client_logged):
    url = _url("counts:tab_periodicity")
    return client_logged.get(url).content.decode("utf-8")


def _select_year(user, year):
    user.year = year
    user.save()


def _script_keys() -> set[str]:
    source = (
        settings.SITE_ROOT / "static" / "js" / "chart_counts_periodicity.js"
    ).read_text(encoding="utf-8")

    return set(re.findall(r"chartData\.(\w+)", source))


@time_machine.travel(datetime(1999, 7, 12))
def test_periodicity_cards_state_this_years_pace_and_note_the_year(
    client_logged, main_user
):
    _select_year(main_user, 1999)
    CountFactory(date=date(1997, 1, 1))
    CountFactory(date=date(1997, 3, 1))
    CountFactory(date=date(1999, 1, 1))
    CountFactory(date=date(1999, 2, 1))

    assert stat_cards(_content(client_logged)) == [
        ("Per metus", "3,8", "šiemet: 2"),
        ("Tipinis tarpas", "59", "šiemet: 351 d."),
        ("Ilgiausias tarpas", "671", "1997-03-01 → 1999-01-01"),
    ]


@time_machine.travel(datetime(1999, 7, 12))
def test_periodicity_cards_explain_which_median_and_which_denominator(
    client_logged, main_user
):
    _select_year(main_user, 1999)
    CountFactory(date=date(1997, 1, 1))
    CountFactory(date=date(1999, 1, 1))

    assert stat_card_tooltips(_content(client_logged)) == [
        "Įrašų per metus, šių metų tempu",
        "Visų tarpų mediana",
    ]


JAN_TO_FEB = (date(2026, 1, 10), date(2026, 2, 1), date(2026, 2, 28))
EARLY = (date(2026, 1, 2), date(2026, 1, 10))
OF_2024 = (date(2024, 3, 1), date(2024, 6, 1), date(2024, 9, 1))
NOV_24 = datetime(2026, 11, 24)


@pytest.mark.parametrize(
    "dates, year, today, figure, note",
    [
        pytest.param(
            JAN_TO_FEB, 2026, NOV_24, "3,3", "šiemet: 3", id="day_328_of_this_year"
        ),
        pytest.param(
            EARLY,
            2026,
            datetime(2026, 1, 29),
            "&mdash;",
            "šiemet: 2",
            id="day_29_empty",
        ),
        pytest.param(
            EARLY, 2026, datetime(2026, 1, 30), "24,3", "šiemet: 2", id="day_30"
        ),
        pytest.param(OF_2024, 2024, NOV_24, "3,0", "šiemet: 3", id="a_past_leap_year"),
        pytest.param(
            (*OF_2024, date(2027, 3, 1)),
            2027,
            NOV_24,
            "&mdash;",
            "šiemet: 1",
            id="a_coming_year",
        ),
        pytest.param(
            OF_2024, 2026, NOV_24, "&mdash;", "šiemet: 0", id="a_year_with_no_records"
        ),
    ],
)
def test_per_metus_reads_the_selected_years_pace(
    client_logged, main_user, dates, year, today, figure, note
):
    _select_year(main_user, year)
    for day in dates:
        CountFactory(date=day)

    with time_machine.travel(today):
        rate = stat_cards(_content(client_logged))[0]

    assert rate == ("Per metus", figure, note)


def test_periodicity_weekdays_are_monday_first_and_lithuanian(client_logged):
    CountFactory()

    assert chart_data(_content(client_logged), "weekdays")["categories"] == [
        "Pr",
        "A",
        "Tr",
        "K",
        "Pn",
        "Š",
        "Sk",
    ]


def test_periodicity_months_are_the_month_tables_abbreviations(client_logged):
    CountFactory()

    assert chart_data(_content(client_logged), "months")["categories"] == [
        "Saus.",
        "Vas.",
        "Kov.",
        "Bal.",
        "Geg.",
        "Birž.",
        "Liep.",
        "Rugp.",
        "Rugs.",
        "Spal.",
        "Lapkr.",
        "Gruod.",
    ]


def test_periodicity_charts_pool_every_record(client_logged):
    CountFactory(date=date(1996, 5, 1))
    CountFactory(date=date(1999, 1, 1))

    assert sum(chart_data(_content(client_logged), "weekdays")["data"]) == 2


def test_periodicity_gap_distribution_bins_rather_than_drawing_a_bar_a_length(
    client_logged,
):
    day = date(1999, 1, 1)
    CountFactory(date=day)
    for gap in (2, 3, 5, 8, 13, 21, 34, 55, 89, 144):
        day += timedelta(days=gap)
        CountFactory(date=day)

    chart = chart_data(_content(client_logged), "histogram")

    assert (chart["categories"], chart["data"]) == (
        ["2", "3–5", "6–9", "10–16", "17–28", "29–49", "50–84", "85–144"],
        [1, 2, 1, 1, 1, 1, 1, 2],
    )


def test_periodicity_chart_payload_matches_the_keys_its_script_reads(client_logged):
    CountFactory()

    assert _script_keys() == set(chart_data(_content(client_logged), "weekdays"))


def _tab_queries(client, name):
    url = _url(name)
    return count_queries(lambda: client.get(url))


@pytest.mark.parametrize(
    "name",
    ["counts:index", "counts:tab_periodicity", "counts:tab_history", "counts:tab_data"],
)
def test_tab_query_count_does_not_grow_with_the_records(client_logged, name):
    for _i in range(2):
        CountFactory()
    two = _tab_queries(client_logged, name)

    for _i in range(2, 6):
        CountFactory()
    six = _tab_queries(client_logged, name)

    assert six == two
