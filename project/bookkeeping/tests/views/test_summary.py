import re
from collections import defaultdict
from datetime import date

import pytest
import time_machine

from ....core.tests.utils import count_queries, element, hook
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....savings.tests.factories import SavingTypeFactory
from ..helper import NOTICE, quiet_build, script_json, span_line, tab_cards, words
from ..signals.helpers import buy, worth

pytestmark = pytest.mark.django_db


SPENT_MORE = ((1999, 1, 3), (2000, 2, 4))
ELEVEN_YEARS = tuple((year, 1, 1) for year in range(1990, 2001))


def _balance(records, categories, incomes, expenses, year_net, states):
    """The balance chart's whole data: its series, then its fixed titles."""
    return {
        "records": records,
        "drawn": True,
        "categories": categories,
        "incomes": incomes,
        "incomes_title": "Pajamos",
        "expenses": expenses,
        "expenses_title": "Išlaidos",
        "year_net": year_net,
        "year_net_states": states,
        "year_net_title": "Likutis",
        "amounts_title": "€ per metus",
    }


def _even_years(first):
    """The balance of ELEVEN_YEARS from `first`: 1 in, 1 out, net 0 each year."""
    years = list(range(first, 2001))
    ones = [1] * len(years)
    return _balance(
        len(years), years, ones, ones, [0] * len(years), ["even"] * len(years)
    )


def _chart(script_id):
    return lambda content: script_json(content, script_id)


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


def _notices(content):
    """The paper notices, and how many legacy warnings beside them."""
    return (
        re.findall(NOTICE, content),
        len(re.findall(hook("alert-warning"), content)),
    )


SUMMARY_SCRIPTS = [
    "chart_summary.js",
    "chart_summary_balance.js",
    "chart_summary_incomes.js",
    "chart_summary_incomes_types.js",
    "chart_summary_savings_and_incomes.js",
    "chart_summary_funds.js",
    "chart_summary_expenses.js",
]
# a paper notice's text: the Tab's, or one in place of a chart
MISSING_YEARS = "Trūksta duomenų. Reikia bent dviejų metų duomenų."
ONE_EACH = ((1999, 1, 1), (2000, 1, 1))
THIS_YEAR = ((2000, 1, 1),)


# each (year, income, expense) on its 1 January; a chart is a container by its data,
# a head script, a titled Panel; one year draws the notice instead (Q05.6, Q05.7)
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "path, years, read, expected",
    [
        pytest.param(
            "/summary/",
            SPENT_MORE,
            _chart("chart-balance-data"),
            _balance(2, [1999, 2000], [1, 2], [3, 4], [-2, -2], ["deficit"] * 2),
            id="balance",
        ),
        pytest.param(
            "/summary/",
            SPENT_MORE,
            _chart("chart-incomes-data"),
            {
                "records": 2,
                "drawn": True,
                "categories": [1999, 2000],
                "incomes": [1 / 12, 2],
                "incomes_title": "Visos pajamos",
                "salary": [1 / 12, 2],
                "salary_title": "Atlyginimas",
                "figures_at": 1,
            },
            id="incomes",
        ),
        # a deficit year and a surplus year, each named by its state
        pytest.param(
            "/summary/",
            ((1999, 5, 8), (2000, 7, 3)),
            _chart("chart-balance-data"),
            _balance(2, [1999, 2000], [5, 7], [8, 3], [-3, 4], ["deficit", "surplus"]),
            id="year_net",
        ),
        # Q05.14: 1999 had neither incomes nor expenses, yet it is a year, net 0, even
        pytest.param(
            "/summary/",
            ((1998, 5, 3), (2000, 7, 4)),
            _chart("chart-balance-data"),
            _balance(
                3,
                [1998, 1999, 2000],
                [5, 0, 7],
                [3, 0, 4],
                [2, 0, 3],
                ["surplus", "even", "surplus"],
            ),
            id="a_year_with_neither",
        ),
        # Q05.15: 1999's one cent is an earned year, its share printed
        pytest.param(
            "/summary/",
            SPENT_MORE,
            _chart("chart-incomes-types-data"),
            {
                "categories": [1999, 2000],
                "data": [{"name": "Alga", "data": [1, 2]}],
                "share_shown": [True, True],
            },
            id="share_shown",
        ),
        pytest.param(
            "/summary/balance/5/",
            ELEVEN_YEARS,
            _chart("chart-balance-data"),
            _even_years(1996),
            id="five_years",
        ),
        pytest.param(
            "/summary/balance/10/",
            ELEVEN_YEARS,
            _chart("chart-balance-data"),
            _even_years(1991),
            id="ten_years",
        ),
        pytest.param(
            "/summary/balance/all/",
            ELEVEN_YEARS,
            _chart("chart-balance-data"),
            _even_years(1990),
            id="all_years",
        ),
        pytest.param(
            "/summary/",
            ONE_EACH,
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
            THIS_YEAR,
            _charts_and_scripts,
            (
                [("chart-incomes-types-container", "chart-incomes-types-data")],
                SUMMARY_SCRIPTS,
            ),
            id="scripts-one_year",
        ),
        pytest.param(
            "/summary/saved/5/",
            THIS_YEAR,
            _charts_and_scripts,
            ([("chart-saved-container", "chart-saved-data")], SUMMARY_SCRIPTS),
            id="scripts-saved",
        ),
        pytest.param(
            "/summary/",
            THIS_YEAR,
            _panel_titles,
            ["Pajamos ir išlaidos", "Vidutinės pajamos per mėnesį", "Pajamų rūšys"],
            id="titles-one_year",
        ),
        pytest.param(
            "/summary/",
            ONE_EACH,
            _panel_titles,
            ["Pajamos ir išlaidos", "Vidutinės pajamos per mėnesį", "Pajamų rūšys"],
            id="titles-drawn",
        ),
        # Q06.3
        pytest.param(
            "/summary/saved/5/",
            THIS_YEAR,
            _panel_titles,
            ["Pajamos ir taupymas", "Pajamos ir taupymas pagal metus"],
            id="titles-saved",
        ),
        pytest.param(
            "/summary/", THIS_YEAR, _notices, ([MISSING_YEARS] * 2, 0), id="one_year"
        ),
    ],
)
def test_the_summary_draws_each_chart_from_its_years(
    client_logged, path, years, read, expected
):
    salary = IncomeTypeFactory(title="Alga", type="salary")
    for year, income, expense in years:
        IncomeFactory(date=date(year, 1, 1), price=income, income_type=salary)
        ExpenseFactory(date=date(year, 1, 1), price=expense)

    assert read(client_logged.get(path).content.decode()) == expected


# the Span is spelled 5, 10 or all, any other value is no page; Q1: the legacy page's
# path is gone
@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/summary/balance/7/", id="no_span"),
        pytest.param("/summary/savings_and_incomes/", id="retired"),
        pytest.param("/summary/savings/", id="retired_savings"),
        pytest.param("/summary/expenses/", id="retired_expenses"),
    ],
)
def test_a_path_no_summary_route_spells_is_no_page(client_logged, path):
    assert client_logged.get(path).status_code == 404


def _spans(open_span, tab="balance"):
    return [
        (label, f"/summary/{tab}/{span}/", span == open_span)
        for label, span in (("5 metai", "5"), ("10 metų", "10"), ("Visi metai", "all"))
    ]


def _named(content):
    """The page's title and its heading."""
    return (
        re.findall(r"<title>([^<]*)</title>", content),
        re.findall(element("h1", "visually-hidden") + r"[^>]*>([^<]*)</h1>", content),
    )


def _span_in_body(content):
    """A Span item or a filter line from #tab_content to the page's end: the Span
    sits in the Tab row, above it."""
    return re.findall(
        rf"{element('[a-z]+', 'span-item')}|{element('[a-z]+', 'filter-line')}",
        content.split('id="tab_content"', 1)[1],
    )


# the Tab row's Span links each Tab at each Span, the body draws none; Q04.1: the page
# is Grafikai at every Span, title and heading (5 years: test_tabs.py's title row)
@pytest.mark.parametrize(
    "path, read, expected",
    [
        pytest.param("/summary/", span_line, _spans("5"), id="span_line-root"),
        pytest.param(
            "/summary/balance/5/", span_line, _spans("5"), id="span_line-five_years"
        ),
        pytest.param(
            "/summary/balance/10/", span_line, _spans("10"), id="span_line-ten_years"
        ),
        pytest.param(
            "/summary/balance/all/",
            span_line,
            _spans("all"),
            id="span_line-all_years",
        ),
        pytest.param(
            "/summary/saved/10/",
            span_line,
            _spans("10", "saved"),
            id="span_line-saved",
        ),
        pytest.param(
            "/summary/funds/all/",
            span_line,
            _spans("all", "funds"),
            id="span_line-funds",
        ),
        pytest.param(
            "/summary/expenses/5/",
            span_line,
            _spans("5", "expenses"),
            id="span_line-expenses",
        ),
        *(
            pytest.param(path, _span_in_body, [], id=f"not_in_body-{tab}")
            for tab, path in (
                ("balance", "/summary/balance/5/"),
                ("saved", "/summary/saved/5/"),
                ("funds", "/summary/funds/5/"),
                ("expenses", "/summary/expenses/5/"),
            )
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
    r'<div id="summary-subnav"[^>]*\shx-swap-oob="true">(.*?)</div>\s*$', re.S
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
            [
                [
                    "/summary/balance/10/",
                    "/summary/saved/10/",
                    "/summary/funds/10/",
                    "/summary/expenses/10/",
                ]
            ],
            id="row",
        ),
        pytest.param(
            lambda content: span_line(SUBNAV_OOB.search(content)[0]),
            _spans("10"),
            id="spans",
        ),
        # the Span inside the row is not out of band again: no swap nested in a swap
        pytest.param(
            lambda content: re.findall(
                r'<div id="summary-spans"[^>]*?( hx-swap-oob="[^"]*")?>',
                SUBNAV_OOB.search(content)[1],
            ),
            [""],
            id="span_not_nested",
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
        # a type and a name a year: the picker reads them once, however many
        spent = ExpenseTypeFactory(title=f"Spent {year}")
        ExpenseFactory(
            date=on,
            expense_type=spent,
            expense_name=ExpenseNameFactory(title=f"Name {year}", parent=spent),
        )
        fund = SavingTypeFactory(title=f"Fund {year}")
        buy(fund, 1_000, when=on)
        worth(fund, 1_200, month=1, day=1, year=year)


# each Summary Tab at Visi metai
SUMMARY_TAB_URLS = {
    "balance": "/summary/balance/all/",
    "saved": "/summary/saved/all/",
    "funds": "/summary/funds/all/",
    "expenses": "/summary/expenses/all/",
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


def _saving_before_first_record():
    buy(SavingTypeFactory(title=FUND), 100_000, when=date(1997, 1, 1))


def _four_years(read, expected, name):
    return pytest.param(
        lambda: _saved(FOUR_YEARS), "/summary/saved/5/", read, expected, id=name
    )


def _twelve_years(path, read, expected, name):
    return pytest.param(lambda: _saved(TWELVE_YEARS), path, read, expected, id=name)


# A2, A6, C8: Cards read every year, the table the Span's, each year alike at every
# Span; the years come from the rows too, a Coming year's (Q04.6) and a Saving's
@time_machine.travel(SAVED_DAY)
@pytest.mark.parametrize(
    "seed, path, read, expected",
    [
        _four_years(
            lambda content: _saved_rows(content)["2001"],
            [("4.000,00", ""), ("1.000,00", ""), ("25,0%", "")],
            "row_saved",
        ),
        _four_years(
            lambda content: _saved_year(content, 2001),
            [400_000, 100_000, 25.0, "saved"],
            "chart_saved",
        ),
        _four_years(
            lambda content: _saved_rows(content)["2000"],
            [("", "empty"), ("1.000,00", ""), ("", "empty")],
            "row_no_incomes",
        ),
        _four_years(
            lambda content: _saved_year(content, 2000),
            [0, 100_000, None, "no_incomes"],
            "chart_no_incomes",
        ),
        _four_years(
            lambda content: _saved_rows(content)["1999"],
            [("4.000,00", ""), ("", "empty"), ("", "empty")],
            "row_no_savings",
        ),
        _four_years(
            lambda content: _saved_year(content, 1999),
            [400_000, 0, 0.0, "no_savings"],
            "chart_no_savings",
        ),
        _four_years(
            lambda content: _saved_rows(content)["1998"],
            [("", "empty"), ("", "empty"), ("", "empty")],
            "row_neither",
        ),
        _four_years(
            lambda content: _saved_year(content, 1998),
            [0, 0, None, "neither"],
            "chart_neither",
        ),
        _four_years(
            lambda content: _saved_rows(content)["Viso"],
            [("8.000,00", ""), ("2.000,00", ""), ("25,0%", "")],
            "row_total",
        ),
        _four_years(
            lambda content: list(_saved_rows(content)),
            ["2001", "2000", "1999", "1998", "Viso"],
            "newest_first",
        ),
        _four_years(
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
            "chart_names",
        ),
        # A8: the table is pinned; the page loads the pin library (test_tabs.py)
        _four_years(
            lambda content: len(re.findall(element("table", "sticky-table"), content)),
            1,
            "pinned",
        ),
        # Q18: savings and no incomes in every year shown: the total row's incomes
        # and share draw the Empty mark
        pytest.param(
            lambda: _saved([(2001, 0, 100_000)]),
            "/summary/saved/5/",
            lambda content: _saved_rows(content)["Viso"],
            [("–", "empty"), ("1.000,00", ""), ("–", "empty")],
            id="total_no_incomes",
        ),
        _twelve_years("/summary/saved/5/", tab_cards, SAVED_CARDS, "cards_5"),
        _twelve_years("/summary/saved/10/", tab_cards, SAVED_CARDS, "cards_10"),
        _twelve_years("/summary/saved/all/", tab_cards, SAVED_CARDS, "cards_all"),
        # the largest share before the Span's years
        pytest.param(
            lambda: _saved(
                [(1990, 100_000, 90_000)]
                + [(year, 100_000, 10_000) for year in range(1997, 2002)]
            ),
            "/summary/saved/5/",
            tab_cards,
            [
                ("Sutaupyta 2001", "100", "10,0%", "neutral"),
                ("5 metų vidurkis", "10,0%", "1997–2001", "neutral"),
                ("Didžiausia dalis", "90,0%", "1990", "neutral"),
            ],
            id="cards_5_largest_before_the_span",
        ),
        _twelve_years(
            "/summary/saved/5/",
            _span_reading,
            (
                [str(year) for year in range(2001, 1996, -1)],
                NEWEST_ROW,
                [("5.000,00", ""), ("500,00", ""), ("10,0%", "")],
            ),
            "table_5",
        ),
        _twelve_years(
            "/summary/saved/10/",
            _span_reading,
            (
                [str(year) for year in range(2001, 1991, -1)],
                NEWEST_ROW,
                [("10.000,00", ""), ("750,00", ""), ("7,5%", "")],
            ),
            "table_10",
        ),
        _twelve_years(
            "/summary/saved/all/",
            _span_reading,
            (
                [str(year) for year in range(2001, 1989, -1)],
                NEWEST_ROW,
                [("12.000,00", ""), ("780,00", ""), ("6,5%", "")],
            ),
            "table_all",
        ),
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
def test_the_saved_tab_draws_each_year_of_its_rows(
    main_user, client_logged, seed, path, read, expected
):
    with quiet_build(main_user):
        seed()

    assert read(client_logged.get(path).content.decode()) == expected


def _cards(content):
    """The Cards a Tab opens with; a Tab with no Cards row reads as none."""
    if not re.search(hook("stat-cards"), content):
        return []
    return tab_cards(content)


# A4, Q05.6: a user with no rows: the Tab's empty Cards and the notice alone, no
# chart, no table and no legacy warning
@time_machine.travel(SAVED_DAY)
@pytest.mark.parametrize(
    "path, cards",
    [
        pytest.param("/summary/", [], id="balance"),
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
        _cards(content),
        _notices(content),
        re.findall(r'<table\b|<script id="chart-[\w-]+-data"', content),
    ) == (
        [(title, "&mdash;", "", "empty") for title in cards],
        (["Įrašų nėra"], 0),
        [],
    )
