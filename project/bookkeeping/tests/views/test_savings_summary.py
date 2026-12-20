import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
import time_machine

from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingTypeFactory
from ..factories import PensionWorthFactory
from ..helper import NOTICE, PANELS, quiet_build, script_json, tab_cards
from ..signals.helpers import buy, worth

pytestmark = pytest.mark.django_db

# in January, so a running year read 40 days early is the year before
FUNDS_DAY = "2001-01-15"
ROW_DATE = date(2000, 1, 1)
WORTH_DATE = datetime(2000, 1, 1, 2, 3, 4, tzinfo=ZoneInfo("Europe/Vilnius"))


def _fund(title, kind, year=2000, bought=150_000, worth_of=180_000):
    fund = SavingTypeFactory(title=title, type=kind)
    buy(fund, bought, when=date(year, 1, 1))
    worth(fund, worth_of, month=1, day=1, year=year)


def _every_group():
    _fund("x", "shares")
    _fund("y", "funds")
    _fund("z", "pensions")
    pension = PensionFactory(date=ROW_DATE)
    PensionWorthFactory(pension_type=pension.pension_type, date=WORTH_DATE)


def _drawn(content):
    """Each Panel's title beside what it holds: a chart's container, or a notice."""
    return [
        (
            title,
            re.findall(r'<div id="chart-funds-(\w+)-container"', body)
            + re.findall(NOTICE, body),
        )
        for title, body in PANELS.findall(content)
    ]


def _chart_data(content):
    return [
        (chart["id"], chart["categories"])
        for chart in script_json(content, "chart-funds-data")["charts"]
    ]


# A1, A5: each group in its Panel, under its title: its chart, or with no rows the
# notice; the data carries the drawn charts alone
@time_machine.travel(FUNDS_DAY)
@pytest.mark.parametrize(
    "seed, read, expected",
    [
        pytest.param(
            _every_group,
            _drawn,
            [
                ("Fondai, Akcijos, Pensijos III", ["funds_shares_pensions"]),
                ("Fondai", ["funds"]),
                ("Akcijos", ["shares"]),
                ("Pensijos III", ["pensions"]),
                ("Pensijos II", ["pensions2"]),
                ("Fondai, Akcijos", ["funds_shares"]),
            ],
            id="every_group",
        ),
        pytest.param(
            lambda: _fund("y", "funds"),
            _drawn,
            [
                ("Fondai, Akcijos, Pensijos III", ["funds_shares_pensions"]),
                ("Fondai", ["funds"]),
                ("Akcijos", ["Įrašų nėra"]),
                ("Pensijos III", ["Įrašų nėra"]),
                ("Pensijos II", ["Įrašų nėra"]),
                ("Fondai, Akcijos", ["funds_shares"]),
            ],
            id="a_group_with_no_rows",
        ),
        pytest.param(
            lambda: _fund("y", "funds"),
            _chart_data,
            [
                ("funds_shares_pensions", [2000, 2001]),
                ("funds", [2000, 2001]),
                ("funds_shares", [2000, 2001]),
            ],
            id="data",
        ),
        pytest.param(
            lambda: _fund("y", "funds"),
            lambda content: script_json(content, "chart-funds-data")["names"],
            {
                "value": "Vertė",
                "invested": "Investuota",
                "profit": "Pelnas",
                "loss": "Nuostolis",
            },
            id="names",
        ),
    ],
)
def test_the_funds_tab_draws_each_group_with_its_data(
    main_user, client_logged, seed, read, expected
):
    with quiet_build(main_user):
        seed()

    assert read(client_logged.get("/summary/funds/all/").content.decode()) == expected


FUNDS_CARDS = [
    ("Vertė", "1.800", "", "neutral"),
    ("Investuota", "1.500", "", "neutral"),
    ("Pelnas", "300", "20,0%", "neutral"),
]


# A4: the Tab draws the sum chart's Cards (at every Span alike:
# `test_summary_savings.py`'s `[a_year_before_the_span]`)
@time_machine.travel(FUNDS_DAY)
def test_the_funds_tab_draws_the_sum_charts_cards(main_user, client_logged):
    with quiet_build(main_user):
        _fund("y", "funds")

    content = client_logged.get("/summary/funds/5/").content.decode()

    assert tab_cards(content) == FUNDS_CARDS


# A7: the page asks for no annotations module (its scripts: test_summary.py's
# SUMMARY_SCRIPTS)
@time_machine.travel(FUNDS_DAY)
def test_the_funds_tab_asks_for_no_annotations_module(client_logged):
    content = client_logged.get("/summary/funds/5/").content.decode()

    assert re.findall(r'<script\b[^>]*src="[^"]*annotations[^"]*"', content) == []
