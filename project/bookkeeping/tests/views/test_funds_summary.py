import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
import time_machine

from ....core.tests.utils import hook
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
                ("Fondai, Akcijos", ["funds_shares"]),
                ("Fondai, Akcijos, Pensijos III", ["funds_shares_pensions"]),
                ("Fondai", ["funds"]),
                ("Akcijos", ["shares"]),
                ("Pensijos III", ["pensions"]),
                ("Pensijos II", ["pensions2"]),
            ],
            id="every_group",
        ),
        pytest.param(
            lambda: _fund("y", "funds"),
            _drawn,
            [
                ("Fondai, Akcijos", ["funds_shares"]),
                ("Fondai, Akcijos, Pensijos III", ["funds_shares_pensions"]),
                ("Fondai", ["funds"]),
                ("Akcijos", ["Įrašų nėra"]),
                ("Pensijos III", ["Įrašų nėra"]),
                ("Pensijos II", ["Įrašų nėra"]),
            ],
            id="a_group_with_no_rows",
        ),
        pytest.param(
            lambda: _fund("y", "funds"),
            _chart_data,
            [
                ("funds_shares", [2000, 2001]),
                ("funds_shares_pensions", [2000, 2001]),
                ("funds", [2000, 2001]),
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
# `test_summary_funds.py`'s `[a_year_before_the_span]`)
@time_machine.travel(FUNDS_DAY)
def test_the_funds_tab_draws_the_sum_charts_cards(main_user, client_logged):
    with quiet_build(main_user):
        _fund("y", "funds")

    content = client_logged.get("/summary/funds/5/").content.decode()

    assert tab_cards(content) == FUNDS_CARDS


# the running day of the rows below: rows from 2001 draw 15 years, from 2000 sixteen
CROWDED_YEAR = 2015
CROWDED_DAY = f"{CROWDED_YEAR}-06-15"
GROUPS = ["Fondai, Akcijos", "Fondai, Akcijos, Pensijos III"]
SINGLES = ["Fondai", "Akcijos", "Pensijos III", "Pensijos II"]


def _funds_from(first):
    """A Fund's rows each year from `first` to the running one."""
    fund = SavingTypeFactory(title="y", type="funds")
    for year in range(first, CROWDED_YEAR + 1):
        buy(fund, 1_000, when=date(year, 1, 1))
        worth(fund, (year - first + 1) * 1_000, month=1, day=1, year=year)


def _pensions2_from(first):
    """A Pension fund's rows each year from `first` to the running one."""
    pension_type = PensionFactory(date=date(first, 1, 1)).pension_type
    for year in range(first, CROWDED_YEAR + 1):
        if year > first:
            PensionFactory(date=date(year, 1, 1), pension_type=pension_type)
        PensionWorthFactory(
            pension_type=pension_type,
            date=datetime(year, 1, 1, 2, tzinfo=ZoneInfo("Europe/Vilnius")),
        )


def _rows(content):
    """The Panels' titles before the `.chart-pair`, and those in it; None with none."""
    before, *pair = re.split(rf"<div {hook('chart-pair')}>", content)
    titles = [title for title, _ in PANELS.findall(before)]
    if not pair:
        return titles, None
    return titles, [title for title, _ in PANELS.findall(pair[0])]


# A3 (Q20.2): the two group charts wide, the four single ones two a row; past 15
# years in any chart drawn, after the Span's cut, all six one a row
@time_machine.travel(CROWDED_DAY)
@pytest.mark.parametrize(
    "seed, first, span, expected",
    [
        pytest.param(_funds_from, 2001, "all", (GROUPS, SINGLES), id="15_years"),
        pytest.param(_funds_from, 2000, "all", (GROUPS + SINGLES, None), id="16_years"),
        pytest.param(
            _pensions2_from,
            2000,
            "all",
            (GROUPS + SINGLES, None),
            id="16_years_in_pensions2",
        ),
        pytest.param(
            _funds_from, 2000, "10", (GROUPS, SINGLES), id="16_years_cut_to_10"
        ),
    ],
)
def test_the_funds_tab_draws_its_charts_one_a_row_past_15_years(
    main_user, client_logged, seed, first, span, expected
):
    with quiet_build(main_user):
        seed(first)

    content = client_logged.get(f"/summary/funds/{span}/").content.decode()

    assert _rows(content) == expected
