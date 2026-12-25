from datetime import date
from types import SimpleNamespace

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....accounts.tests.factories import AccountFactory
from ....expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ...lib.span import ALL, FIVE
from ...services.chart_summary import (
    Charts,
    Data,
    load_service,
    monthly_means,
    year_net,
)
from ..helper import quiet_build

TODAY = date(1999, 1, 1)


@pytest.mark.django_db
def test_data_holds_the_users_own_rows_alone(main_user, second_user):
    IncomeFactory(price=10)
    ExpenseFactory(price=20)
    theirs = {
        "price": 1000,
        "account": AccountFactory(title="Their account", journal=second_user.journal),
    }
    IncomeFactory(
        income_type=IncomeTypeFactory(
            title="Theirs", type="salary", journal=second_user.journal
        ),
        **theirs,
    )
    ExpenseFactory(
        expense_type=ExpenseTypeFactory(title="Theirs", journal=second_user.journal),
        **theirs,
    )
    data = Data(main_user)

    assert [
        [row["sum"] for row in rows]
        for rows in (data.incomes, data.incomes_types, data.salary, data.expenses)
    ] == [[10], [10], [10], [20]]


@pytest.mark.django_db
def test_data_salary_keeps_only_salary_incomes(main_user):
    salary = IncomeTypeFactory(title="Alga", type="salary")
    other = IncomeTypeFactory(title="Kita", type="other")
    IncomeFactory(date=date(1999, 1, 1), price=10, income_type=salary)
    IncomeFactory(date=date(1999, 2, 1), price=5, income_type=salary)
    IncomeFactory(date=date(1999, 3, 1), price=100, income_type=other)

    actual = [(x["year"], x["sum"]) for x in Data(main_user).salary]

    assert actual == [(1999, 15)]


@pytest.mark.parametrize(
    "sums, years, today, expect",
    [
        pytest.param({2000: 12}, [2000], date(2000, 2, 5), [6], id="current_year"),
        pytest.param({2000: 12}, [2000], date(2001, 2, 5), [1], id="past_year"),
        pytest.param(
            {1999: 12, 2000: 12},
            [1999, 2000],
            date(2000, 2, 5),
            [1, 6],
            id="past_and_current_year",
        ),
        pytest.param({2001: 12}, [2001], date(2000, 2, 5), [None], id="coming_year"),
    ],
)
def test_average_of_a_year_by_months_it_has_had(sums, years, today, expect):
    actual = monthly_means(sums, years, today)

    assert actual == expect


# a year whose incomes and expenses swap reads the opposite net: its figure negated,
# a deficit's state a surplus
MIRROR = {"deficit": "surplus", "surplus": "deficit", "even": "even"}


@given(incomes=st.integers(0, 10**9), expenses=st.integers(0, 10**9))
@example(incomes=1200, expenses=700)
@example(incomes=900, expenses=900)
@example(incomes=0, expenses=0)
@example(incomes=800, expenses=0)
def test_a_year_net_mirrors_when_incomes_and_expenses_swap(incomes, expenses):
    net, swapped = year_net(incomes, expenses), year_net(expenses, incomes)

    assert (-swapped.figure, MIRROR[swapped.state]) == (net.figure, net.state)


# Q17, Q41: a year's net is its incomes less its expenses; spending more is a deficit,
# less a surplus, both equal or neither even
@pytest.mark.parametrize(
    "incomes, expenses, figure, state",
    [
        pytest.param(1200, 700, 500, "surplus", id="surplus"),
        pytest.param(700, 1200, -500, "deficit", id="deficit"),
        pytest.param(900, 900, 0, "even", id="equal"),
        pytest.param(0, 800, -800, "deficit", id="only_expenses"),
        pytest.param(0, 0, 0, "even", id="neither"),
    ],
)
def test_a_year_net_is_its_incomes_less_its_expenses(incomes, expenses, figure, state):
    net = year_net(incomes, expenses)

    assert (net.figure, net.state) == (figure, state)


def _balance(charts):
    return charts.chart_balance()


def _incomes(charts):
    return charts.chart_incomes(TODAY)


def _incomes_types(charts):
    return charts.chart_incomes_types()


BALANCE_TITLES = {
    "incomes_title": "Pajamos",
    "expenses_title": "Išlaidos",
    "year_net_title": "Likutis",
    "amounts_title": "€ per metus",
}
INCOMES_TITLES = {
    "incomes_title": "Visos pajamos",
    "salary_title": "Atlyginimas",
}
Y98 = {"sum": 12, "year": 1998}
Y99 = {"sum": 24, "year": 1999}
Y00 = {"sum": 12, "year": 2000}


# each series one figure a category, the balance chart's every year between its first
# and last; income types biggest total first, a tie by the Lithuanian key
@pytest.mark.parametrize(
    "chart, data, expect",
    [
        pytest.param(
            _incomes,
            {"incomes": [{"sum": 24, "year": 1998}], "salary": [Y98]},
            INCOMES_TITLES
            | {
                "records": 1,
                "drawn": False,
                "categories": [1998],
                "incomes": [2],
                "salary": [1],
                "figures_at": 0,
            },
            id="incomes-one_year",
        ),
        pytest.param(
            _incomes,
            {"salary": [Y98, {"sum": 10, "year": 1999}]},
            INCOMES_TITLES
            | {
                "records": 2,
                "drawn": True,
                "categories": [1998, 1999],
                "incomes": [0, 0],
                "salary": [1, 10],
                "figures_at": 1,
            },
            id="incomes-salary_years_without_incomes",
        ),
        pytest.param(
            _incomes,
            {
                "incomes": [{"sum": 24, "year": 1998}, {"sum": 12, "year": 1999}],
                "salary": [Y98, {"sum": 10, "year": 1999}],
            },
            INCOMES_TITLES
            | {
                "records": 2,
                "drawn": True,
                "categories": [1998, 1999],
                "incomes": [2, 12],
                "salary": [1, 10],
                "figures_at": 1,
            },
            id="incomes-two_years",
        ),
        pytest.param(
            _incomes,
            {
                "incomes": [{"sum": 12, "year": 1999}],
                "salary": [{"sum": 10, "year": 1999}],
            },
            INCOMES_TITLES
            | {
                "records": 1,
                "drawn": False,
                "categories": [1999],
                "incomes": [12],
                "salary": [10],
                "figures_at": 0,
            },
            id="incomes-current_year",
        ),
        # Q28: 1999's other incomes draw over their own year, its salary 0; 2000 is
        # Coming, a gap in both
        pytest.param(
            _incomes,
            {
                "incomes": [
                    {"sum": 24, "year": 1998},
                    {"sum": 36, "year": 1999},
                    {"sum": 48, "year": 2000},
                ],
                "salary": [Y98, {"sum": 60, "year": 2000}],
            },
            INCOMES_TITLES
            | {
                "records": 3,
                "drawn": True,
                "categories": [1998, 1999, 2000],
                "incomes": [2, 36, None],
                "salary": [1, 0, None],
                "figures_at": 1,
            },
            id="incomes-a_year_without_salary",
        ),
        pytest.param(
            _incomes, {}, {"records": 0, "drawn": False}, id="incomes-no_data"
        ),
        pytest.param(
            _balance,
            {"balance_years": [1998], "incomes": [Y98]},
            BALANCE_TITLES
            | {
                "records": 1,
                "drawn": False,
                "categories": [1998],
                "incomes": [12],
                "expenses": [0],
                "year_net": [12],
                "year_net_states": ["surplus"],
            },
            id="balance-one_year",
        ),
        pytest.param(
            _balance,
            {"balance_years": [1998, 1999], "incomes": [Y98, Y99]},
            BALANCE_TITLES
            | {
                "records": 2,
                "drawn": True,
                "categories": [1998, 1999],
                "incomes": [12, 24],
                "expenses": [0, 0],
                "year_net": [12, 24],
                "year_net_states": ["surplus", "surplus"],
            },
            id="balance-only_incomes",
        ),
        pytest.param(
            _balance,
            {"balance_years": [1998, 1999], "expenses": [Y98, Y99]},
            BALANCE_TITLES
            | {
                "records": 2,
                "drawn": True,
                "categories": [1998, 1999],
                "incomes": [0, 0],
                "expenses": [12, 24],
                "year_net": [-12, -24],
                "year_net_states": ["deficit", "deficit"],
            },
            id="balance-only_expenses",
        ),
        pytest.param(
            _balance,
            {
                "balance_years": [1998, 1999, 2000],
                "incomes": [Y98, Y99],
                "expenses": [Y00],
            },
            BALANCE_TITLES
            | {
                "records": 3,
                "drawn": True,
                "categories": [1998, 1999, 2000],
                "incomes": [12, 24, 0],
                "expenses": [0, 0, 12],
                "year_net": [12, 24, -12],
                "year_net_states": ["surplus", "surplus", "deficit"],
            },
            id="balance-expenses_in_a_later_year",
        ),
        pytest.param(
            _balance,
            {"balance_years": [1998, 1999], "incomes": [Y98], "expenses": [Y98, Y99]},
            BALANCE_TITLES
            | {
                "records": 2,
                "drawn": True,
                "categories": [1998, 1999],
                "incomes": [12, 0],
                "expenses": [12, 24],
                "year_net": [0, -24],
                "year_net_states": ["even", "deficit"],
            },
            id="balance-expenses_in_a_year_without_incomes",
        ),
        pytest.param(
            _balance, {}, {"records": 0, "drawn": False}, id="balance-no_data"
        ),
        pytest.param(
            _incomes_types,
            {
                "incomes_types": [
                    {"date": date(1998, 1, 1), "sum": 1, "title": "T1"},
                    {"date": date(2000, 1, 1), "sum": 2, "title": "T1"},
                    {"date": date(1999, 1, 1), "sum": 3, "title": "T2"},
                    {"date": date(2000, 1, 1), "sum": 4, "title": "T2"},
                ]
            },
            {
                "categories": [1998, 1999, 2000],
                "data": [
                    {"name": "T2", "data": [0, 3, 4]},
                    {"name": "T1", "data": [1, 0, 2]},
                ],
                "share_shown": [False, True, True],
            },
            id="incomes_types-two_types",
        ),
        # Č before D in Lithuanian, after it by code point
        pytest.param(
            _incomes_types,
            {
                "incomes_types": [
                    {"date": date(1998, 1, 1), "sum": 5, "title": "Dividendai"},
                    {"date": date(1998, 1, 1), "sum": 5, "title": "Čekiai"},
                ]
            },
            {
                "categories": [1998],
                "data": [
                    {"name": "Čekiai", "data": [5]},
                    {"name": "Dividendai", "data": [5]},
                ],
                "share_shown": [True],
            },
            id="incomes_types-a_tie",
        ),
        # T2 earned the most in one year, T1 the most over both
        pytest.param(
            _incomes_types,
            {
                "incomes_types": [
                    {"date": date(1998, 1, 1), "sum": 6, "title": "T1"},
                    {"date": date(1999, 1, 1), "sum": 5, "title": "T1"},
                    {"date": date(1998, 1, 1), "sum": 9, "title": "T2"},
                ]
            },
            {
                "categories": [1998, 1999],
                "data": [
                    {"name": "T1", "data": [6, 5]},
                    {"name": "T2", "data": [9, 0]},
                ],
                "share_shown": [True, True],
            },
            id="incomes_types-the_biggest_total_first",
        ),
        # 1999 had no incomes: no category, so no bar
        pytest.param(
            _incomes_types,
            {
                "incomes_types": [
                    {"date": date(1998, 1, 1), "sum": 7, "title": "T1"},
                    {"date": date(2000, 1, 1), "sum": 9, "title": "T1"},
                ]
            },
            {
                "categories": [1998, 2000],
                "data": [{"name": "T1", "data": [7, 9]}],
                "share_shown": [True, True],
            },
            id="incomes_types-a_year_without_incomes",
        ),
        pytest.param(
            _incomes_types,
            {},
            {"categories": [], "data": [], "share_shown": []},
            id="incomes_types-no_data",
        ),
    ],
)
def test_chart_context(chart, data, expect):
    rows = {
        "incomes": [],
        "salary": [],
        "incomes_types": [],
        "expenses": [],
        "balance_years": [],
    }
    actual = chart(Charts(SimpleNamespace(**(rows | data))))

    assert actual == expect


CHARTS = ("chart_balance", "chart_incomes", "chart_incomes_types")


def _figures(charts):
    """Each chart's categories, and each of its series' figure by year."""
    series = {
        ("chart_balance", name): charts["chart_balance"][name]
        for name in ("incomes", "expenses", "year_net", "year_net_states")
    } | {
        ("chart_incomes", name): charts["chart_incomes"][name]
        for name in ("incomes", "salary")
    }
    series |= {
        ("chart_incomes_types", kind["name"]): kind["data"]
        for kind in charts["chart_incomes_types"]["data"]
    }
    return (
        [charts[chart]["categories"] for chart in CHARTS],
        {
            key: dict(zip(charts[key[0]]["categories"], figures, strict=True))
            for key, figures in series.items()
        },
    )


# at 5 years each chart holds 2007 to 2011, each year's figure the one all years draw;
# every year has its own figures, 2009 a deficit
@pytest.mark.django_db
def test_a_span_keeps_its_years_figures_as_all_years_draw_them(main_user):
    salary = IncomeTypeFactory(title="Alga", type="salary")
    other = IncomeTypeFactory(title="Kita", type="other")
    with quiet_build(main_user):
        for step, year in enumerate(range(2000, 2012), start=1):
            IncomeFactory(date=date(year, 1, 1), price=1200 * step, income_type=salary)
            IncomeFactory(date=date(year, 2, 1), price=100 * step, income_type=other)
            ExpenseFactory(date=date(year, 1, 1), price=700 * step)
        ExpenseFactory(date=date(2009, 6, 1), price=50000)
    today = date(2011, 12, 31)
    years = list(range(2007, 2012))
    _, every_year = _figures(load_service(main_user, today, ALL))

    assert _figures(load_service(main_user, today, FIVE)) == (
        [years] * len(CHARTS),
        {
            key: {year: by_year[year] for year in years}
            for key, by_year in every_year.items()
        },
    )


# Q05.14: 2007 and 2008 had no rows, and still stand first of the five years; 2011 had
# expenses alone
@pytest.mark.django_db
def test_the_balance_keeps_a_spans_years_without_incomes(main_user):
    with quiet_build(main_user):
        for year in (2000, 2009, 2010):
            IncomeFactory(date=date(year, 1, 1), price=year)
        ExpenseFactory(date=date(2011, 1, 1), price=7)

    chart = load_service(main_user, date(2011, 12, 31), FIVE)["chart_balance"]

    assert (chart["categories"], chart["incomes"], chart["expenses"]) == (
        [2007, 2008, 2009, 2010, 2011],
        [0, 0, 2009, 2010, 0],
        [0, 0, 0, 0, 7],
    )


# Q38: Alfa earned more over every year, Beta over the last five
@pytest.mark.django_db
@pytest.mark.parametrize(
    "span, order",
    [
        pytest.param(FIVE, ["Beta", "Alfa"], id="five_years"),
        pytest.param(ALL, ["Alfa", "Beta"], id="all_years"),
    ],
)
def test_the_income_types_follow_their_total_over_the_span(main_user, span, order):
    alfa = IncomeTypeFactory(title="Alfa")
    beta = IncomeTypeFactory(title="Beta")
    with quiet_build(main_user):
        for year in range(2000, 2012):
            IncomeFactory(date=date(year, 1, 1), price=300, income_type=beta)
        IncomeFactory(date=date(2001, 1, 1), price=9000, income_type=alfa)
        IncomeFactory(date=date(2010, 1, 1), price=100, income_type=alfa)
    charts = load_service(main_user, date(2011, 12, 31), span)

    assert [kind["name"] for kind in charts["chart_incomes_types"]["data"]] == order
