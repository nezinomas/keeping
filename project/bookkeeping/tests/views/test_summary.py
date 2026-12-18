import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse

from ....core.tests.utils import count_queries, element, hook
from ....expenses.tests.factories import ExpenseFactory
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ..helper import quiet_build, script_json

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


# each chart is a container beside its data, drawn by a script on the page's head;
# balance and incomes need two years, incomes types draws from one
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "years, expected",
    [
        pytest.param(
            (1999, 2000),
            [
                ("chart-balance-container", "chart-balance-data"),
                ("chart-incomes-container", "chart-incomes-data"),
                ("chart-incomes-types-container", "chart-incomes-types-data"),
            ],
            id="two_years",
        ),
        pytest.param(
            (2000,),
            [("chart-incomes-types-container", "chart-incomes-types-data")],
            id="one_year",
        ),
    ],
)
def test_each_chart_is_drawn_from_its_data_by_a_page_script(
    client_logged, years, expected
):
    for year in years:
        IncomeFactory(date=date(year, 1, 1), price=1)
        ExpenseFactory(date=date(year, 1, 1), price=1)

    content = client_logged.get(reverse("bookkeeping:summary")).content.decode()
    head = content[: content.index("</head>")]

    assert (
        re.findall(
            r'<div id="(chart-[\w-]+-container)"></div>\s*'
            r'<script id="(chart-[\w-]+-data)" type="application/json">',
            content,
        ),
        re.findall(r'<script\b[^>]*src="[^"]*/(chart_summary\w*\.js)"', head),
    ) == (
        expected,
        [
            "chart_summary.js",
            "chart_summary_balance.js",
            "chart_summary_incomes.js",
            "chart_summary_incomes_types.js",
        ],
    )


# each chart sits in its Panel under a title of its own, drawn or not
@time_machine.travel("2000-1-1")
@pytest.mark.parametrize(
    "years",
    [pytest.param((2000,), id="one_year"), pytest.param((1999, 2000), id="drawn")],
)
def test_each_chart_panel_has_a_title_of_its_own(client_logged, years):
    for year in years:
        IncomeFactory(date=date(year, 1, 1), price=1)
        ExpenseFactory(date=date(year, 1, 1), price=1)

    content = client_logged.get(reverse("bookkeeping:summary")).content.decode()

    assert re.findall(element("h2", "panel__title") + r"[^>]*>([^<]*)<", content) == [
        "Pajamos ir išlaidos",
        "Vidutinės pajamos per mėnesį",
        "Pajamų rūšys",
    ]


# a paper notice's text: the Tab's, or one in place of a chart
NOTICE = re.compile(rf"<div {hook('alert')}>\s*([^<]*?)\s*</div>")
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


# the Span is spelled 5, 10 or all; any other value is no page
def test_a_path_value_no_span_spells_is_no_page(client_logged):
    assert client_logged.get("/summary/balance/7/").status_code == 404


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


@pytest.mark.parametrize(
    "path, open_span",
    [
        pytest.param("/summary/", "5", id="root"),
        pytest.param("/summary/balance/5/", "5", id="five_years"),
        pytest.param("/summary/balance/10/", "10", id="ten_years"),
        pytest.param("/summary/balance/all/", "all", id="all_years"),
    ],
)
def test_the_span_line_links_the_open_tab_at_each_span(client_logged, path, open_span):
    content = client_logged.get(path).content.decode()

    assert _span_line(content) == _spans(open_span)


# Q04.1: the page is Grafikai at every Span, its title and its heading
@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/summary/", id="root"),
        pytest.param("/summary/balance/5/", id="five_years"),
        pytest.param("/summary/balance/10/", id="ten_years"),
        pytest.param("/summary/balance/all/", id="all_years"),
    ],
)
def test_the_summary_is_named_grafikai_at_each_span(client_logged, path):
    content = client_logged.get(path).content.decode()

    assert (
        re.findall(r"<title>([^<]*)</title>", content),
        re.findall(element("h1", "visually-hidden") + r"[^>]*>([^<]*)</h1>", content),
    ) == (["Grafikai | Pajamos ir išlaidos"], ["Grafikai"])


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
            [["/summary/balance/10/"]],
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


# each Summary Tab at Visi metai
SUMMARY_TAB_URLS = {"balance": "/summary/balance/all/"}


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
