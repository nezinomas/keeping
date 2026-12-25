import re
from datetime import date, datetime, timedelta

import pytest
import time_machine
from django.conf import settings

from ...core.tests.utils import (
    chart_data,
    count_queries,
    select_year,
    stat_card_tooltips,
    stat_cards,
)
from ..models import CountType
from .factories import CountFactory
from .urls import counter_url

pytestmark = pytest.mark.django_db


def _content(client_logged):
    # the one Counter the factories seed
    url = counter_url("counts:tab_periodicity", CountType.objects.get())
    return client_logged.get(url).content.decode("utf-8")


def _script_keys() -> set[str]:
    source = (
        settings.SITE_ROOT / "static" / "js" / "chart_counts_periodicity.js"
    ).read_text(encoding="utf-8")

    return set(re.findall(r"chartData\.(\w+)", source))


@pytest.mark.parametrize(
    "dates, read, expected",
    [
        # the pace is this year's, the note the year's; the gaps the lifetime's
        pytest.param(
            [date(1997, 1, 1), date(1997, 3, 1), date(1999, 1, 1), date(1999, 2, 1)],
            stat_cards,
            [
                ("Per metus", "3,8", "šiemet: 2"),
                ("Tipinis tarpas", "59", "šiemet: 351 d."),
                ("Ilgiausias tarpas", "671", "1997-03-01 → 1999-01-01"),
            ],
            id="figures",
        ),
        # two Records on one day are a Gap of none, which is a figure
        pytest.param(
            [date(1999, 5, 1), date(1999, 5, 1)],
            stat_cards,
            [
                ("Per metus", "3,8", "šiemet: 2"),
                ("Tipinis tarpas", "0", "šiemet: 0 d."),
                ("Ilgiausias tarpas", "0", "1999-05-01 → 1999-05-01"),
            ],
            id="a_gap_of_no_days",
        ),
        # which median, which denominator
        pytest.param(
            [date(1997, 1, 1), date(1999, 1, 1)],
            stat_card_tooltips,
            ["Įrašų per metus, šių metų tempu", "Visų tarpų mediana"],
            id="tooltips",
        ),
    ],
)
@time_machine.travel(datetime(1999, 7, 12))
def test_periodicity_cards_read_this_years_pace_beside_the_lifetimes_gaps(
    client_logged, main_user, dates, read, expected
):
    select_year(main_user, 1999)
    for day in dates:
        CountFactory(date=day)

    assert read(_content(client_logged)) == expected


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
    select_year(main_user, year)
    for day in dates:
        CountFactory(date=day)

    with time_machine.travel(today):
        rate = stat_cards(_content(client_logged))[0]

    assert rate == ("Per metus", figure, note)


@pytest.mark.parametrize(
    "chart, categories",
    [
        # Monday first
        pytest.param(
            "weekdays", ["Pr", "A", "Tr", "K", "Pn", "Š", "Sk"], id="weekdays"
        ),
        # the month table's abbreviations
        pytest.param(
            "months",
            [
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
            ],
            id="months",
        ),
    ],
)
def test_periodicity_chart_categories_are_lithuanian(client_logged, chart, categories):
    CountFactory()

    assert chart_data(_content(client_logged), chart)["categories"] == categories


# (date, quantity) of each Record
WEDNESDAY_AND_FRIDAY = ((date(1996, 5, 1), 1), (date(1999, 1, 1), 1))
FRIDAYS_OF_3_AND_A_HALF = ((date(1999, 1, 1), 1), (date(1999, 1, 8), 2.5))


@pytest.mark.parametrize(
    "records, chart, expected",
    [
        pytest.param(
            WEDNESDAY_AND_FRIDAY, "weekdays", [0, 0, 1, 0, 1, 0, 0], id="weekdays"
        ),
        pytest.param(
            WEDNESDAY_AND_FRIDAY,
            "months",
            [1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0],
            id="months",
        ),
        # two Records of one date, and a Monday after the selected year
        pytest.param(
            ((date(1999, 1, 1), 1), (date(1999, 1, 1), 1), (date(2000, 1, 3), 1)),
            "weekdays",
            [1, 0, 0, 0, 2, 0, 0],
            id="one_date_twice_and_the_year_after",
        ),
        # a Quantity is summed, not its Records counted
        pytest.param(
            FRIDAYS_OF_3_AND_A_HALF,
            "weekdays",
            [0, 0, 0, 0, 3.5, 0, 0],
            id="weekdays_sum_quantities",
        ),
        pytest.param(
            FRIDAYS_OF_3_AND_A_HALF,
            "months",
            [3.5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
            id="months_sum_quantities",
        ),
    ],
)
def test_periodicity_charts_pool_every_record(
    client_logged, main_user, records, chart, expected
):
    select_year(main_user, 1999)
    for day, quantity in records:
        CountFactory(date=day, quantity=quantity)

    assert chart_data(_content(client_logged), chart)["data"] == expected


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
    url = counter_url(name, CountType.objects.get())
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
