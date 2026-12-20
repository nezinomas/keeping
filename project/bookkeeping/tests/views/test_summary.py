import re
from collections import defaultdict
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import count_queries, element, hook
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....savings.tests.factories import SavingTypeFactory
from ..helper import NOTICE, quiet_build, script_json, tab_cards, words
from ..signals.helpers import buy, worth

pytestmark = pytest.mark.django_db


SPENT_MORE = ((1999, 1, 3), (2000, 2, 4))
ELEVEN_YEARS = tuple((year, 1, 1) for year in range(1990, 2001))


# the root draws 5 years; a Span path draws the years of its Span
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "path, years, script_id, expected",
    [
        pytest.param(
            "/summary/",
            SPENT_MORE,
            "chart-balance-data",
            {"categories": [1999, 2000], "incomes": [1, 2], "expenses": [3, 4]},
            id="balance",
        ),
        pytest.param(
            "/summary/",
            SPENT_MORE,
            "chart-incomes-data",
            {"categories": [1999, 2000], "incomes": [1 / 12, 2], "salary": [1 / 12, 2]},
            id="incomes",
        ),
        # a deficit year and a surplus year, each named by its state
        pytest.param(
            "/summary/",
            ((1999, 5, 8), (2000, 7, 3)),
            "chart-balance-data",
            {"year_net": [-3, 4], "year_net_states": ["deficit", "surplus"]},
            id="year_net",
        ),
        # Q05.14: 1999 had neither incomes nor expenses, yet it is a year, net 0, even
        pytest.param(
            "/summary/",
            ((1998, 5, 3), (2000, 7, 4)),
            "chart-balance-data",
            {
                "categories": [1998, 1999, 2000],
                "year_net": [2, 0, 3],
                "year_net_states": ["surplus", "even", "surplus"],
            },
            id="a_year_with_neither",
        ),
        # Q05.15: 1999's one cent is an earned year, its share printed
        pytest.param(
            "/summary/",
            SPENT_MORE,
            "chart-incomes-types-data",
            {"share_shown": [True, True]},
            id="share_shown",
        ),
        pytest.param(
            "/summary/balance/5/",
            ELEVEN_YEARS,
            "chart-balance-data",
            {"categories": list(range(1996, 2001))},
            id="five_years",
        ),
        pytest.param(
            "/summary/balance/10/",
            ELEVEN_YEARS,
            "chart-balance-data",
            {"categories": list(range(1991, 2001))},
            id="ten_years",
        ),
        pytest.param(
            "/summary/balance/all/",
            ELEVEN_YEARS,
            "chart-balance-data",
            {"categories": list(range(1990, 2001))},
            id="all_years",
        ),
    ],
)
def test_view_renders_the_data_of_its_charts(
    client_logged, path, years, script_id, expected
):
    salary = IncomeTypeFactory(title="Alga", type="salary")
    for year, income, expense in years:
        IncomeFactory(date=date(year, 1, 1), price=income, income_type=salary)
        ExpenseFactory(date=date(year, 1, 1), price=expense)

    data = script_json(client_logged.get(path).content.decode(), script_id)

    assert {key: data[key] for key in expected} == expected


def _charts_and_scripts(content):
    """Each chart's container beside its data, and the Summary scripts in the head."""
    head = content[: content.index("</head>")]
    return (
        re.findall(
            r'<div id="(chart-[\w-]+-container)"></div>\s*'
            r'<script id="(chart-[\w-]+-data)" type="application/json">',
            content,
        ),
        re.findall(r'<script\b[^>]*src="[^"]*/(chart_summary\w*\.js)"', head),
    )


def _panel_titles(content):
    return re.findall(element("h2", "panel__title") + r"[^>]*>([^<]*)<", content)


SUMMARY_SCRIPTS = [
    "chart_summary.js",
    "chart_summary_balance.js",
    "chart_summary_incomes.js",
    "chart_summary_incomes_types.js",
    "chart_summary_savings_and_incomes.js",
    "chart_summary_savings.js",
]


# each chart is a container beside its data, drawn by a head script (balance and
# incomes need two years), in its Panel under a title of its own, drawn or not
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "path, years, read, expected",
    [
        pytest.param(
            "/summary/",
            (1999, 2000),
            _charts_and_scripts,
            (
                [
                    ("chart-balance-container", "chart-balance-data"),
                    ("chart-incomes-container", "chart-incomes-data"),
                    ("chart-incomes-types-container", "chart-incomes-types-data"),
                ],
                SUMMARY_SCRIPTS,
            ),
            id="scripts-two_years",
        ),
        pytest.param(
            "/summary/",
            (2000,),
            _charts_and_scripts,
            (
                [("chart-incomes-types-container", "chart-incomes-types-data")],
                SUMMARY_SCRIPTS,
            ),
            id="scripts-one_year",
        ),
        pytest.param(
            "/summary/saved/5/",
            (2000,),
            _charts_and_scripts,
            ([("chart-saved-container", "chart-saved-data")], SUMMARY_SCRIPTS),
            id="scripts-saved",
        ),
        pytest.param(
            "/summary/",
            (2000,),
            _panel_titles,
            ["Pajamos ir išlaidos", "Vidutinės pajamos per mėnesį", "Pajamų rūšys"],
            id="titles-one_year",
        ),
        pytest.param(
            "/summary/",
            (1999, 2000),
            _panel_titles,
            ["Pajamos ir išlaidos", "Vidutinės pajamos per mėnesį", "Pajamų rūšys"],
            id="titles-drawn",
        ),
        # Q06.3
        pytest.param(
            "/summary/saved/5/",
            (2000,),
            _panel_titles,
            ["Pajamos ir taupymas", "Pajamos ir taupymas pagal metus"],
            id="titles-saved",
        ),
    ],
)
def test_each_chart_has_its_data_its_script_and_a_panel_title(
    client_logged, path, years, read, expected
):
    for year in years:
        IncomeFactory(date=date(year, 1, 1), price=1)
        ExpenseFactory(date=date(year, 1, 1), price=1)

    assert read(client_logged.get(path).content.decode()) == expected


# a paper notice's text: the Tab's, or one in place of a chart
MISSING_YEARS = "Trūksta duomenų. Reikia bent dviejų metų duomenų."


# Q05.6, Q05.7: no rows at all draws the no-records notice alone; one year, inside the
# 5 years the root draws, the missing-data notice in place of each line chart
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "years, notices",
    [
        pytest.param(0, ["Įrašų nėra"], id="no_data"),
        pytest.param(1, [MISSING_YEARS] * 2, id="one_year"),
    ],
)
def test_a_tab_short_of_two_years_draws_its_notices(client_logged, years, notices):
    for _ in range(years):
        IncomeFactory(date=date(2000, 1, 1))
        ExpenseFactory(date=date(2000, 1, 1))

    actual = client_logged.get(reverse("bookkeeping:summary")).content.decode()

    assert (
        re.findall(NOTICE, actual),
        len(re.findall(hook("alert-warning"), actual)),
    ) == (notices, 0)


# the Span is spelled 5, 10 or all, any other value is no page; Q1: the legacy page's
# path is gone
@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/summary/balance/7/", id="no_span"),
        pytest.param("/summary/savings_and_incomes/", id="retired"),
        pytest.param("/summary/savings/", id="retired_savings"),
    ],
)
def test_a_path_no_summary_route_spells_is_no_page(client_logged, path):
    assert client_logged.get(path).status_code == 404


def _span_line(content):
    """Each Span item: its label, its url, whether it is the open one."""
    return [
        (label, url, bool(current))
        for current, url, label in re.findall(
            rf'<button type="button" {hook("filter-line__item")}'
            r'( aria-current="true")? hx-get="([^"]+)"[^>]*>([^<]+)</button>',
            content,
        )
    ]


def _spans(open_span):
    return [
        (label, f"/summary/balance/{span}/", span == open_span)
        for label, span in (("5 metai", "5"), ("10 metų", "10"), ("Visi metai", "all"))
    ]


def _named(content):
    """The page's title and its heading."""
    return (
        re.findall(r"<title>([^<]*)</title>", content),
        re.findall(element("h1", "visually-hidden") + r"[^>]*>([^<]*)</h1>", content),
    )


# the Span line links the open Tab at each Span; Q04.1: the page is Grafikai at every
# Span, its title and its heading (at 5 years, test_tabs.py's title row)
@pytest.mark.parametrize(
    "path, read, expected",
    [
        pytest.param("/summary/", _span_line, _spans("5"), id="span_line-root"),
        pytest.param(
            "/summary/balance/5/", _span_line, _spans("5"), id="span_line-five_years"
        ),
        pytest.param(
            "/summary/balance/10/", _span_line, _spans("10"), id="span_line-ten_years"
        ),
        pytest.param(
            "/summary/balance/all/",
            _span_line,
            _spans("all"),
            id="span_line-all_years",
        ),
        *(
            pytest.param(
                path,
                _named,
                (["Grafikai | Pajamos ir išlaidos"], ["Grafikai"]),
                id=f"named-{name}",
            )
            for path, name in (
                ("/summary/", "root"),
                ("/summary/balance/10/", "ten_years"),
                ("/summary/balance/all/", "all_years"),
            )
        ),
    ],
)
def test_the_summary_at_each_span_links_its_spans_and_names_itself(
    client_logged, path, read, expected
):
    assert read(client_logged.get(path).content.decode()) == expected


SUBNAV_OOB = re.compile(
    r'<div id="summary-subnav" hx-swap-oob="true">(.*?)</div>\s*$', re.S
)
HEADING_OOB = re.compile(
    element("h1", "visually-hidden")
    + r'[^>]*\shx-swap-oob="outerHTML:h1.visually-hidden"[^>]*>([^<]*)</h1>'
)


# a Span swap: the row's Tabs link the new Span, the heading is named again, and the
# swapped body is not #tab_content itself
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda content: [
                re.findall(r'role="tab"[^>]*hx-get="([^"]+)"', row)
                for row in SUBNAV_OOB.findall(content)
            ],
            [["/summary/balance/10/", "/summary/saved/10/", "/summary/funds/10/"]],
            id="row",
        ),
        pytest.param(HEADING_OOB.findall, ["Grafikai"], id="heading"),
        pytest.param(
            lambda content: 'id="tab_content"' in content, False, id="no_target"
        ),
    ],
)
def test_a_span_swap_redraws_out_of_band(client_logged, read, expected):
    content = client_logged.get(
        "/summary/balance/10/", headers={"HX-Request": "true"}
    ).content.decode()

    assert read(content) == expected


def _add_years(years):
    salary = IncomeTypeFactory(title="Salary", type="salary")
    for year in years:
        on = date(year, 1, 1)
        IncomeFactory(date=on, income_type=salary)
        IncomeFactory(date=on, income_type=IncomeTypeFactory(title=f"Other {year}"))
        ExpenseFactory(date=on)
        fund = SavingTypeFactory(title=f"Fund {year}")
        buy(fund, 1_000, when=on)
        worth(fund, 1_200, month=1, day=1, year=year)


# each Summary Tab at Visi metai
SUMMARY_TAB_URLS = {
    "balance": "/summary/balance/all/",
    "saved": "/summary/saved/all/",
    "funds": "/summary/funds/all/",
}


def _answer_and_queries(client, url):
    """The tab's answer and the queries it ran."""
    answers = []
    queries = count_queries(lambda: answers.append(client.get(url)))
    return answers[0].status_code, queries


def _queries_after(client, user, years):
    """Each Summary tab's answer and queries once `years` hold rows."""
    with quiet_build(user):
        _add_years(years)
    return {
        name: _answer_and_queries(client, url) for name, url in SUMMARY_TAB_URLS.items()
    }


@pytest.fixture(name="summary_queries", scope="module")
def fixture_summary_queries(django_db_setup, draw_once):
    with (
        time_machine.travel("2000-06-15"),
        draw_once(date(1997, 1, 1), year=2000) as (user, client),
    ):
        return (
            _queries_after(client, user, (1999, 2000)),
            _queries_after(client, user, (1997, 1998)),
        )


# four years of rows cost the queries two do: the Summary's loops run per year
@pytest.mark.parametrize("name", SUMMARY_TAB_URLS)
def test_a_summary_tabs_query_count_is_bounded(summary_queries, name):
    two, four = (queries[name] for queries in summary_queries)

    assert four == two == (200, two[1])


SAVED_DAY = "2001-01-15"
FUND = "Fondas A"


def _saved(years):
    """Each (year, incomes, savings) as an income and a saving on its 1 January; an
    expense alone makes a year with neither a year of rows."""
    fund = SavingTypeFactory(title=FUND)
    for year, incomes, savings in years:
        on = date(year, 1, 1)
        ExpenseFactory(date=on)
        if incomes:
            IncomeFactory(date=on, price=incomes)
        if savings:
            buy(fund, savings, when=on)


def _saved_rows(content):
    """Each table row's first cell, then each figure cell's text and state; a row
    not drawn reads as no cells."""
    return defaultdict(
        list,
        {
            words(label): [
                (words(text), state)
                for state, text in re.findall(
                    r'<td\b[^>]*data-cell="(\w*)"[^>]*>(.*?)</td>', cells, re.S
                )
            ]
            for label, cells in re.findall(
                r"<tr\b[^>]*>\s*<td\b[^>]*>(.*?)</td>(.*?)</tr>", content, re.S
            )
        },
    )


def _saved_year(content, year):
    """The chart's figures and state for `year`; a year not drawn reads as none."""
    data = script_json(content, "chart-saved-data")
    columns = [data.get(key, []) for key in ("incomes", "savings", "shares", "states")]
    drawn = {at: figures for at, *figures in zip(data.get("categories", []), *columns)}
    return drawn.get(year, [])


# Q39, A4: savings and incomes, savings alone, incomes alone, neither; each year's
# table row and chart point, and the total row over the rows shown (Q9)
FOUR_YEARS = [
    (1998, 0, 0),
    (1999, 400_000, 0),
    (2000, 0, 100_000),
    (2001, 400_000, 100_000),
]


@time_machine.travel(SAVED_DAY)
@pytest.mark.parametrize(
    "years, read, expected",
    [
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_rows(content)["2001"],
            [("4.000,00", ""), ("1.000,00", ""), ("25,0%", "")],
            id="row_saved",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_year(content, 2001),
            [400_000, 100_000, 25.0, "saved"],
            id="chart_saved",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_rows(content)["2000"],
            [("", "empty"), ("1.000,00", ""), ("", "empty")],
            id="row_no_incomes",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_year(content, 2000),
            [0, 100_000, None, "no_incomes"],
            id="chart_no_incomes",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_rows(content)["1999"],
            [("4.000,00", ""), ("", "empty"), ("", "empty")],
            id="row_no_savings",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_year(content, 1999),
            [400_000, 0, 0.0, "no_savings"],
            id="chart_no_savings",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_rows(content)["1998"],
            [("", "empty"), ("", "empty"), ("", "empty")],
            id="row_neither",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_year(content, 1998),
            [0, 0, None, "neither"],
            id="chart_neither",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: _saved_rows(content)["Viso"],
            [("8.000,00", ""), ("2.000,00", ""), ("25,0%", "")],
            id="row_total",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: list(_saved_rows(content)),
            ["2001", "2000", "1999", "1998", "Viso"],
            id="newest_first",
        ),
        pytest.param(
            FOUR_YEARS,
            lambda content: [
                script_json(content, "chart-saved-data").get(key, "")
                for key in (
                    "incomes_title",
                    "savings_title",
                    "share_title",
                    "amounts_title",
                    "shares_title",
                )
            ],
            [
                "Pajamos",
                "Taupymas",
                "Dalis",
                "€ per metus",
                "Sutaupyta pajamų dalis, %",
            ],
            id="chart_names",
        ),
        # A8: the table is pinned; the page loads the pin library (test_tabs.py)
        pytest.param(
            FOUR_YEARS,
            lambda content: len(re.findall(element("table", "sticky-table"), content)),
            1,
            id="pinned",
        ),
        # Q18: savings and no incomes in every year shown: the total row's incomes
        # and share draw the Empty mark
        pytest.param(
            [(2001, 0, 100_000)],
            lambda content: _saved_rows(content)["Viso"],
            [("–", "empty"), ("1.000,00", ""), ("–", "empty")],
            id="total_no_incomes",
        ),
    ],
)
def test_the_saved_tab_draws_each_year_by_what_it_holds(
    client_logged, years, read, expected
):
    _saved(years)

    assert read(client_logged.get("/summary/saved/5/").content.decode()) == expected


# 1990–2001: each year 1.000,00 of incomes and (year − 1989) × 10,00 of savings
TWELVE_YEARS = [(year, 100_000, (year - 1989) * 1000) for year in range(1990, 2002)]
SAVED_CARDS = [
    ("Sutaupyta 2001", "120", "12,0%", "neutral"),
    ("5 metų vidurkis", "10,0%", "1997–2001", "neutral"),
    ("Didžiausia dalis", "12,0%", "2001", "neutral"),
]
NEWEST_ROW = [("1.000,00", ""), ("120,00", ""), ("12,0%", "")]


def _span_reading(content):
    """The table's years, its 2001 row and its total row."""
    rows = _saved_rows(content)
    return (list(rows)[:-1], rows["2001"], rows["Viso"])


# A2, A6, C8: the Cards read every year at any Span; the table a row per year of the
# Span, each year's figures as every Span draws them, its total the rows shown
@time_machine.travel(SAVED_DAY)
@pytest.mark.parametrize(
    "years, path, read, expected",
    [
        pytest.param(
            TWELVE_YEARS, "/summary/saved/5/", tab_cards, SAVED_CARDS, id="cards_5"
        ),
        pytest.param(
            TWELVE_YEARS, "/summary/saved/10/", tab_cards, SAVED_CARDS, id="cards_10"
        ),
        pytest.param(
            TWELVE_YEARS, "/summary/saved/all/", tab_cards, SAVED_CARDS, id="cards_all"
        ),
        # the largest share before the Span's years
        pytest.param(
            [(1990, 100_000, 90_000)]
            + [(year, 100_000, 10_000) for year in range(1997, 2002)],
            "/summary/saved/5/",
            tab_cards,
            [
                ("Sutaupyta 2001", "100", "10,0%", "neutral"),
                ("5 metų vidurkis", "10,0%", "1997–2001", "neutral"),
                ("Didžiausia dalis", "90,0%", "1990", "neutral"),
            ],
            id="cards_5_largest_before_the_span",
        ),
        pytest.param(
            TWELVE_YEARS,
            "/summary/saved/5/",
            _span_reading,
            (
                [str(year) for year in range(2001, 1996, -1)],
                NEWEST_ROW,
                [("5.000,00", ""), ("500,00", ""), ("10,0%", "")],
            ),
            id="table_5",
        ),
        pytest.param(
            TWELVE_YEARS,
            "/summary/saved/10/",
            _span_reading,
            (
                [str(year) for year in range(2001, 1991, -1)],
                NEWEST_ROW,
                [("10.000,00", ""), ("750,00", ""), ("7,5%", "")],
            ),
            id="table_10",
        ),
        pytest.param(
            TWELVE_YEARS,
            "/summary/saved/all/",
            _span_reading,
            (
                [str(year) for year in range(2001, 1989, -1)],
                NEWEST_ROW,
                [("12.000,00", ""), ("780,00", ""), ("6,5%", "")],
            ),
            id="table_all",
        ),
    ],
)
def test_the_saved_tab_reads_its_years_at_each_span(
    main_user, client_logged, years, path, read, expected
):
    with quiet_build(main_user):
        _saved(years)

    assert read(client_logged.get(path).content.decode()) == expected


def _saving_before_first_record():
    buy(SavingTypeFactory(title=FUND), 100_000, when=date(1997, 1, 1))


# the years come from the rows too: a Coming year's (Q04.6), a Saving's before the
# first record
@time_machine.travel(SAVED_DAY)
@pytest.mark.parametrize(
    "seed, path, read, expected",
    [
        pytest.param(
            lambda: _saved([(2001, 400_000, 100_000), (2002, 200_000, 0)]),
            "/summary/saved/5/",
            lambda content: _saved_rows(content)["2002"],
            [("2.000,00", ""), ("", "empty"), ("", "empty")],
            id="coming_year",
        ),
        pytest.param(
            _saving_before_first_record,
            "/summary/saved/all/",
            lambda content: _saved_rows(content)["1997"],
            [("", "empty"), ("1.000,00", ""), ("", "empty")],
            id="saving_before_first_record",
        ),
    ],
)
def test_the_saved_tab_reads_every_year_of_rows(
    client_logged, seed, path, read, expected
):
    seed()

    assert read(client_logged.get(path).content.decode()) == expected


# A4: a user with no rows: three empty Cards and the notice, no chart and no table
@time_machine.travel(SAVED_DAY)
@pytest.mark.parametrize(
    "path, cards",
    [
        pytest.param(
            "/summary/saved/5/",
            ["Sutaupyta 2001", "5 metų vidurkis", "Didžiausia dalis"],
            id="saved",
        ),
        pytest.param(
            "/summary/funds/5/", ["Vertė", "Investuota", "Pelnas"], id="funds"
        ),
    ],
)
def test_a_tab_with_no_rows_draws_empty_cards_and_its_notice(
    client_logged, path, cards
):
    content = client_logged.get(path).content.decode()

    assert (
        tab_cards(content),
        re.findall(NOTICE, content),
        re.findall(r'<table\b|<script id="chart-[\w-]+-data"', content),
    ) == (
        [(title, "&mdash;", "", "empty") for title in cards],
        ["Įrašų nėra"],
        [],
    )
