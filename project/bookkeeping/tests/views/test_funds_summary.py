import re
from datetime import date, datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

import pytest
import time_machine

from ....pensions.tests.factories import PensionFactory
from ....savings.tests.factories import SavingTypeFactory
from ..factories import PensionWorthFactory
from ..helper import NOTICE, PANELS, VOID, quiet_build, script_json, tab_cards
from ..signals.helpers import buy, worth

pytestmark = pytest.mark.django_db

# in January, so a running year read 40 days early is the year before
FUNDS_DAY = "2001-01-15"
ROW_DATE = date(2000, 1, 1)
WORTH_DATE = datetime(2000, 1, 1, 2, 3, 4, tzinfo=ZoneInfo("Europe/Vilnius"))


def _fund(title, kind, year=2000, bought=150_000, worth_of=180_000, closed=None):
    fund = SavingTypeFactory(title=title, type=kind, closed=closed)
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


# the three kinds' sums: 1.800 + 1.200 + 800, bought for 1.500 + 1.000 + 600, all in
# 2000, so 2001 changes nothing
FUNDS_CARDS = [
    ("Vertė", "3.800", "0", "neutral"),
    ("Investuota", "3.100", "0", "neutral"),
    ("Pelnas", "700", "22,6%", "neutral"),
]


# A4: the Tab draws the sum chart's Cards (at every Span alike:
# `test_summary_funds.py`'s `[a_year_before_the_span]`)
@time_machine.travel(FUNDS_DAY)
def test_the_funds_tab_draws_the_sum_charts_cards(main_user, client_logged):
    with quiet_build(main_user):
        _fund("y", "funds")
        _fund("x", "shares", bought=100_000, worth_of=120_000)
        _fund("z", "pensions", bought=60_000, worth_of=80_000)

    content = client_logged.get("/summary/funds/5/").content.decode()

    assert tab_cards(content) == FUNDS_CARDS


# Q74.3: a fund closed in a quiet year has the journal's rows of its kind laid to it;
# no year after the running one draws
@time_machine.travel("2005-06-15")
@pytest.mark.parametrize(
    "closed, last",
    [
        pytest.param(2003, 2003, id="past"),
        pytest.param(2010, 2005, id="to_come"),
    ],
)
def test_the_funds_tab_draws_quiet_years_to_a_close_year(
    main_user, client_logged, closed, last
):
    with quiet_build(main_user):
        _fund("y", "funds")
        _fund("x", "funds", bought=100_000, worth_of=130_000, closed=closed)

    content = client_logged.get("/summary/funds/all/").content.decode()

    assert {
        "years": dict(_chart_data(content))["funds"],
        "cards": [card[:3] for card in tab_cards(content)[:2]],
        "explained": re.findall(r'role="tooltip"><p>(.*?)</p>', content),
    } == {
        "years": [*range(2000, last + 1)],
        "cards": [("Vertė", "3.100", "0"), ("Investuota", "2.500", "0")],
        "explained": [f"Pokytis per {last} metus"] * 2,
    }


# the running day of the rows below: rows from 2001 draw 15 years, from 2000 sixteen
CROWDED_YEAR = 2015
CROWDED_DAY = f"{CROWDED_YEAR}-06-15"
GROUPS = ["Fondai, Akcijos", "Fondai, Akcijos, Pensijos III"]
SINGLES = ["Fondai", "Akcijos", "Pensijos III", "Pensijos II"]
# the Tab's children: its reload listener and Cards, the Panels, then the chart data
PAIRED = ["tab-reload", "stat-cards", *GROUPS, SINGLES, "chart-funds-data"]
ONE_A_ROW = ["tab-reload", "stat-cards", *GROUPS, *SINGLES, "chart-funds-data"]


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


class _TabChildren(HTMLParser):
    """`#tab_content`'s children in page order, each named: a Panel by its title, a
    `.chart-pair` by the list of its own children, any other by its id or first
    class, else its tag. Any end tag but a void one closes the innermost open element,
    so a stray or missing close moves what follows it."""

    def __init__(self):
        super().__init__()
        # each open element's list of named children: None but for the Tab and a pair
        self.open = []
        self.children = []
        # the list the next Panel title goes to, None while no Panel is open
        self.awaiting_title = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        classes = values.get("class", "").split()
        siblings = self.open[-1] if self.open else None
        own = None
        if values.get("id") == "tab_content":
            own = self.children
        elif siblings is not None and "chart-pair" in classes:
            own = []
            siblings.append(own)
        elif siblings is not None and tag != "section":
            siblings.append(values.get("id") or (classes or [tag])[0])
        elif siblings is not None:
            self.awaiting_title = siblings
        if "panel__title" in classes and self.awaiting_title is not None:
            self.awaiting_title.append("")
        if tag not in VOID:
            self.open.append(own)

    def handle_endtag(self, tag):
        if self.open and tag not in VOID:
            self.open.pop()

    def handle_data(self, data):
        if self.awaiting_title and self.awaiting_title[-1] == "":
            self.awaiting_title[-1] = data.strip()
            self.awaiting_title = None


def _tab(content):
    parser = _TabChildren()
    parser.feed(content)
    return parser.children


# A3 (Q20.2): the two group charts wide, the four single ones in one pair closed before
# the chart data; past 15 years in any chart drawn, after the Span's cut, six siblings
@time_machine.travel(CROWDED_DAY)
@pytest.mark.parametrize(
    "seed, first, span, expected",
    [
        pytest.param(_funds_from, 2001, "all", PAIRED, id="15_years"),
        pytest.param(_funds_from, 2000, "all", ONE_A_ROW, id="16_years"),
        pytest.param(
            _pensions2_from,
            2000,
            "all",
            ONE_A_ROW,
            id="16_years_in_pensions2",
        ),
        pytest.param(_funds_from, 2000, "10", PAIRED, id="16_years_cut_to_10"),
    ],
)
def test_the_funds_tab_draws_its_charts_one_a_row_past_15_years(
    main_user, client_logged, seed, first, span, expected
):
    with quiet_build(main_user):
        seed(first)

    content = client_logged.get(f"/summary/funds/{span}/").content.decode()

    assert _tab(content) == expected
