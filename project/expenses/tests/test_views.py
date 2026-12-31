import json
import re
from datetime import date

import pytest
import time_machine
from django.urls import reverse, reverse_lazy

from ...accounts.tests.factories import AccountFactory
from ...core.lib.money_cells import NOTHING
from ...core.mixins import kwargs as core_kwargs
from ...core.tests.utils import (
    ANY_URL,
    FIGURE_STATE,
    IMAGE_MODAL,
    INVALID_CHOICE,
    MAIN_NAV,
    MONTH_NAMES,
    OPTIONS,
    PAGE_TITLE,
    PAPER_PARTS,
    PAPER_TABLE_HOOKS,
    PICK,
    SEARCH_FORM,
    acts_both_ways,
    both_ways,
    clean_content,
    count_queries,
    delete_question,
    divider,
    edit_row_opening,
    element,
    field_errors,
    first_cell,
    flat_figure_cells,
    form_posts_to,
    hook,
    hooks_of,
    last_cell,
    lead_cell_forms,
    lead_content,
    lead_link,
    lead_text,
    nav_tabs,
    page_links,
    panel_heads,
    paper_page_parts,
    quick_add_pills,
    render_cotton,
    row_widths,
    select_year,
    split_class,
    stat_card_figures,
    stat_card_tooltips,
    stat_cards,
    table_shells,
    view_for,
)
from .. import models
from ..forms_import import ReviewLineForm
from ..views import expenses as expense_views
from ..views import expenses_import
from ..views.expenses import Lists, LoadExpenseName
from ..views.expenses_type import TabTypes
from .factories import ExpenseFactory, ExpenseNameFactory, ExpenseTypeFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]


DATE_CELL = re.compile(lead_link("main__date", r"(\d{4}-\d\d-\d\d)"))
# an Expense row's double click and its Lead cell's acts; a type's or a name's, its
# edit alone
EXPENSE_ACTS = lead_cell_forms("expenses:update", "expenses:delete")
TYPE_ACTS = lead_cell_forms("expenses:type_update")
NAME_ACTS = lead_cell_forms("expenses:name_update")
# a Lead cell's content, its edit link's inner markup captured
LEAD_CONTENT = re.compile(rf"\s*{lead_content(r'(.*?)')}\s*", re.S)


def _active_tab(name):
    return rf'id="tab-{name}"(?=[^>]*{hook("tab")})(?=[^>]*{hook("active")})'


def _marked(month):
    return rf'aria-current="true" hx-get="/expenses/data/{month}/" hx-push-url="true"'


def _open_month(month):
    # each pattern names the element that carries the url: the filter line lists
    # every month, and the Reset button and the tab's reload share the tab's url
    return [
        rf'id="data"[^>]*hx-get="/expenses/list/{month}/"',
        rf'{hook("button-secondary")}\s+hx-get="/expenses/data/{month}/"',
        _marked(month),
        rf'<div hx-get="/expenses/data/{month}/" hx-target="#tab_content"',
    ]


# the travel's month, which the subnav's Duomenys opens from any month's page
SUBNAV_DUOMENYS_AT_TODAY = r'id="tab-data"[^>]*hx-get="/expenses/data/2/"'


@pytest.mark.parametrize(
    "url_name, kwargs, query, expected, absent",
    [
        pytest.param(
            "expenses:index",
            {},
            {},
            [_active_tab("index")],
            [_active_tab("data")],
            id="overview",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "2"},
            {},
            [_active_tab("data"), *_open_month(2)],
            [_active_tab("index"), _marked(3)],
            id="data_this_month",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "3"},
            {},
            [_active_tab("data"), *_open_month(3), SUBNAV_DUOMENYS_AT_TODAY],
            [_marked(2)],
            id="nav_month",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "3"},
            {"month": "5"},
            [_active_tab("data"), *_open_month(3)],
            [_marked(5)],
            id="the_path_wins_over_a_query",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "all"},
            {},
            [_active_tab("data"), *_open_month("all"), SUBNAV_DUOMENYS_AT_TODAY],
            [_marked(2)],
            id="all",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "13"},
            {},
            [_active_tab("data"), *_open_month(2)],
            [_marked("all"), _marked(13)],
            id="13_falls_back",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "3"},
            {"search": "zzz"},
            [_active_tab("data"), _marked("all")],
            [_marked(3)],
            id="a_search_marks_all_records",
        ),
    ],
)
@time_machine.travel("1999-02-08")
def test_the_page_opens_the_tab_and_month_its_url_names(
    client_logged, url_name, kwargs, query, expected, absent
):
    url = reverse(url_name, kwargs=kwargs)
    content = client_logged.get(url, query).content.decode()

    assert (
        [pattern for pattern in expected if not re.search(pattern, content)],
        [pattern for pattern in absent if re.search(pattern, content)],
    ) == ([], [])


@pytest.mark.parametrize("path", ["/expenses/data/", "/expenses/list/", "/expenses/3/"])
def test_duomenys_and_its_list_have_no_route_without_a_month(client_logged, path):
    assert client_logged.get(path).status_code == 404


@pytest.mark.parametrize(
    "headers, whole",
    [
        pytest.param({}, True, id="page"),
        pytest.param({"HX-Request": "true"}, False, id="fragment"),
    ],
)
def test_a_tab_url_returns_the_whole_page_or_the_fragment_alone(
    client_logged, headers, whole
):
    url = reverse("expenses:tab_index")
    content = client_logged.get(url, headers=headers).content.decode()

    # the tablist on its element, then it and the quick-add bar anywhere on the response
    assert (
        paper_page_parts(content),
        len(re.findall(rf'<div {hook("tabs")} role="tablist"', content)),
        content.count('role="tablist"'),
        len(re.findall(hook("quick-add"), content)),
        PAGE_TITLE.findall(content),
    ) == (
        dict.fromkeys(PAPER_PARTS, whole),
        int(whole),
        int(whole),
        int(whole),
        ["Išlaidos | Apžvalga"],
    )


def _expense_under_its_own_name(i, account):
    expense_type = ExpenseTypeFactory(title=f"T{i}")
    name = ExpenseNameFactory(title=f"N{i}", parent=expense_type)
    ExpenseFactory(
        date=date(1999, 1, 3),
        price=100,
        expense_type=expense_type,
        expense_name=name,
        account=account,
    )


# the six Expenses are read on each tab: an empty tab gives equal counts too
@pytest.mark.parametrize(
    "url_name, kwargs, read, drawn",
    [
        pytest.param(
            "expenses:tab_index",
            {},
            lambda content: stat_card_figures(content)["Šiais metais"],
            "6",
            id="expenses:tab_index",
        ),
        pytest.param(
            "expenses:list",
            {"month": "all"},
            DATE_CELL.findall,
            ["1999-01-03"] * 6,
            id="expenses:list",
        ),
        pytest.param(
            "expenses:tab_types",
            {},
            # each type's share of the year
            re.compile(
                element("td", "main__figure") + r"[^>]*>\s*(17%)\s*</td>"
            ).findall,
            ["17%"] * 6,
            id="expenses:tab_types",
        ),
    ],
)
def test_tab_query_count_does_not_grow_with_the_expenses(
    client_logged, main_user, url_name, kwargs, read, drawn
):
    select_year(main_user, 1999)
    url = reverse(url_name, kwargs=kwargs)
    account = AccountFactory()
    for i in range(2):
        _expense_under_its_own_name(i, account)
    fragment = {"HX-Request": "true"}
    two = count_queries(lambda: client_logged.get(url, headers=fragment))

    for i in range(2, 6):
        _expense_under_its_own_name(i, account)
    six = count_queries(lambda: client_logged.get(url, headers=fragment))
    content = client_logged.get(url, headers=fragment).content.decode()

    assert (six, read(content)) == (two, drawn)


@time_machine.travel("1999-02-08")
def test_nav_offers_every_tab(client_logged):
    content = client_logged.get(reverse("expenses:index")).content.decode()

    assert nav_tabs(content) == [
        ("index", "/expenses/index/", "Apžvalga"),
        ("data", "/expenses/data/2/", "Duomenys"),
        ("types", "/expenses/types/", "Rūšys"),
    ]


def _spend(name, cents, when):
    ExpenseFactory(date=when, price=cents, expense_type=name.parent, expense_name=name)


TYPES_CELL_HOOKS = ("main__child", "main__figure", "main__share")


def _types_cell(attrs, text):
    """(its hooks, "lead-cell" among them when it holds a Lead cell's content, its
    states: [] when it has none, its text: a Lead cell's, its edit link's) of a cell."""
    hooks, _ = split_class(attrs, *TYPES_CELL_HOOKS)
    states = re.findall(r'\sdata-cell="([^"]*)"', attrs)
    if lead := LEAD_CONTENT.fullmatch(text):
        return tuple(sorted((*hooks, "lead-cell"))), states, lead[1]
    return hooks, states, text


def _types_table(content):
    """Each tbody's rows, then the tfoot's: (the row's hooks, each of its cells)."""
    table = re.search(r"<table\b.*?</table>", content, re.S)[0]
    return [
        [
            (
                split_class(row_attrs, "main__group", "main__total")[0],
                [
                    _types_cell(attrs, text)
                    for attrs, text in re.findall(r"<td\b([^>]*)>(.*?)</td>", row, re.S)
                ],
            )
            for row_attrs, row in re.findall(r"<tr\b([^>]*)>(.*?)</tr>", section, re.S)
        ]
        for section in re.findall(
            r"<(?:tbody|tfoot)>(.*?)</(?:tbody|tfoot)>", table, re.S
        )
    ]


def test_types_tab_lists_each_type_with_its_names_beneath(client_logged, main_user):
    select_year(main_user, 1999)
    food = ExpenseTypeFactory(title="Maistas")
    milk = ExpenseNameFactory(title="Pienas", parent=food)
    bread = ExpenseNameFactory(title="Duona", parent=food)
    ExpenseNameFactory(title="Sūris", parent=food)
    soap = ExpenseNameFactory(
        title="Muilas", parent=ExpenseTypeFactory(title="Buitinės")
    )
    ExpenseTypeFactory(title="Tuščia")
    _spend(milk, 60_000, date(1999, 2, 5))
    _spend(milk, 20_000, date(1998, 1, 1))
    _spend(bread, 30_000, date(1999, 3, 7))
    _spend(soap, 10_000, date(1999, 4, 1))

    content = flat_figure_cells(
        client_logged.get(reverse("expenses:tab_types")).content.decode()
    )

    # each cell as (its hooks, its states, its text): the empty mark's is ["empty"]
    def figure(text):
        return (("main__figure",), [""], text)

    def share(text):
        return (("main__figure", "main__share"), [""], text)

    def day(text):
        return ((), [""], text)

    empty = (("main__figure",), ["empty"], NOTHING)
    empty_share = (("main__figure", "main__share"), ["empty"], NOTHING)
    no_day = ((), ["empty"], NOTHING)
    group, child = ("main__group",), ()

    # a type's title and a name open their row's form from their Lead cell
    def title(text):
        return (("lead-cell",), [], text)

    def name(text):
        return (("lead-cell", "main__child"), [], text)

    def total(text):
        return ((), [], text)

    assert _types_table(content) == [
        [
            (
                group,
                [
                    title("Buitinės"),
                    figure("100"),
                    empty,
                    figure("10%"),
                    day("1999-04-01"),
                ],
            ),
            (
                child,
                [
                    name("Muilas"),
                    figure("100"),
                    empty,
                    share("100%"),
                    day("1999-04-01"),
                ],
            ),
        ],
        [
            (
                group,
                [
                    title("Maistas"),
                    figure("900"),
                    figure("200"),
                    figure("90%"),
                    day("1999-03-07"),
                ],
            ),
            (
                child,
                [name("Duona"), figure("300"), empty, share("33%"), day("1999-03-07")],
            ),
            (
                child,
                [
                    name("Pienas"),
                    figure("600"),
                    figure("200"),
                    share("67%"),
                    day("1999-02-05"),
                ],
            ),
            (child, [name("Sūris"), empty, empty, empty_share, no_day]),
        ],
        [(group, [title("Tuščia"), empty, empty, empty, no_day])],
        [
            (
                ("main__total",),
                [
                    total("Viso"),
                    figure("1.000"),
                    figure("200"),
                    figure("100%"),
                    total(""),
                ],
            )
        ],
    ]


# (the type's title cells that hold its title alone, the text of each caption mark)
@pytest.mark.parametrize(
    "necessary, expected",
    [(True, ([], ["būtinos"])), (False, (["Būstas"], []))],
    ids=["necessary_reads_its_caption", "other_has_none"],
)
def test_types_tab_captions_a_necessary_type(client_logged, necessary, expected):
    ExpenseTypeFactory(title="Būstas", necessary=necessary)

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    assert (
        re.findall(lead_link("", "(Būstas)"), content),
        re.findall(rf"<span {hook('main__mark')}>([^<]*)</span>", content),
    ) == expected


def test_types_tab_of_a_past_year_shows_its_own_last_expense(client_logged, main_user):
    select_year(main_user, 1999)
    milk = ExpenseNameFactory(title="Pienas", parent=ExpenseTypeFactory(title="M"))
    _spend(milk, 100, date(1999, 5, 5))
    _spend(milk, 100, date(2000, 2, 2))

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    # each row's last expense: the type's, its name's, the totals' none
    last_expenses = [cells[-1] for rows in _types_table(content) for _, cells in rows]
    assert (last_expenses, content.count("2000-02-02")) == (
        [((), [""], "1999-05-05"), ((), [""], "1999-05-05"), ((), [], "")],
        0,
    )


@pytest.mark.parametrize(
    "pattern, expected",
    [
        pytest.param(
            lead_text(
                "main__child", rf"([^<]*) <span {hook('main__year')}>(\d+)</span>"
            ),
            [("Šių metų", "1999"), ("Senas", "1998")],
            id="names_with_their_year",
        ),
        pytest.param(hook("filter-line"), [], id="no_filter_line"),
    ],
)
def test_types_tab_lists_each_name_with_its_year_and_no_filter_line(
    client_logged, pattern, expected
):
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseNameFactory(title="Senas", parent=food, valid_for=1998)
    ExpenseNameFactory(title="Šių metų", parent=food, valid_for=1999)

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    assert re.findall(pattern, content) == expected


# (url, row hooks) of each row a double-click edits
EDITED_ROW = re.compile(edit_row_opening(ANY_URL) + r'(?: class="([^"]*)")?>')


def test_types_tab_edits_each_type_and_name_from_its_row(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    milk = ExpenseNameFactory(title="Pienas", parent=food)
    type_link = reverse("expenses:type_update", kwargs={"pk": food.pk})
    name_link = reverse("expenses:name_update", kwargs={"pk": milk.pk})

    content = client_logged.get(reverse("expenses:tab_types")).content.decode()

    rows = [
        (url, hooks_of(classes, "main__group"))
        for url, classes in EDITED_ROW.findall(content)
    ]
    assert (rows, acts_both_ways(content)) == (
        [(type_link, ("main__group",)), (name_link, ())],
        both_ways(TYPE_ACTS(food.pk) + NAME_ACTS(milk.pk)),
    )


def _type_update_url():
    return reverse("expenses:type_update", kwargs={"pk": ExpenseTypeFactory().pk})


def _name_update_url():
    return reverse("expenses:name_update", kwargs={"pk": ExpenseNameFactory().pk})


@pytest.mark.parametrize(
    "url_of, with_parent",
    [
        pytest.param(lambda: reverse("expenses:type_new"), False, id="type_new"),
        pytest.param(_type_update_url, False, id="type"),
        pytest.param(lambda: reverse("expenses:name_new"), True, id="name_new"),
        pytest.param(_name_update_url, True, id="name"),
    ],
)
def test_type_and_name_forms_reload_the_open_tab(client_logged, url_of, with_parent):
    data = {"title": "TTT"}
    if with_parent:
        data["parent"] = ExpenseTypeFactory(title="P").pk

    response = client_logged.post(url_of(), data, headers={"HX-Request": "true"})

    assert response.headers["HX-Trigger"] == '{"reload": {}}'


# the day the overview is read, and the expenses of Maistas behind it
OVERVIEW_YEARS = {
    "a_running_year_to_its_boundary": (
        "1999-09-15",
        [
            (date(1999, 2, 5), 90_000),
            (date(1999, 11, 5), 60_000),
            (date(1998, 1, 5), 80_000),
            (date(1998, 12, 5), 5_000),
        ],
    ),
    "a_past_year_reads_the_whole_year": (
        "2000-06-01",
        [(date(1999, 3, 5), 60_000), (date(1998, 12, 5), 5_000)],
    ),
    "an_empty_year_is_three_empty_cards": ("2000-06-01", [(date(1998, 3, 5), 10_000)]),
}
CARD_TIPS = [
    "Metų suma, padalinta iš prabėgusių mėnesių",
    "Didžiausią šių metų dalį sudaranti išlaidų rūšis",
]


def _overview_of(client, user, case):
    select_year(user, 1999)
    today, expenses = OVERVIEW_YEARS[case]
    food = ExpenseTypeFactory(title="Maistas")
    for expense_date, price in expenses:
        ExpenseFactory(date=expense_date, price=price, expense_type=food)

    with time_machine.travel(today):
        return client.get(reverse("expenses:tab_index")).content.decode()


OVERVIEW_CARDS = {
    "a_running_year_to_its_boundary": [
        ("Šiais metais", "900", "Pernai 800"),
        ("Per mėnesį", "100", "9 mėnesiai"),
        ("Didžiausia rūšis", "Maistas", "100% metų sumos"),
    ],
    "a_past_year_reads_the_whole_year": [
        ("Šiais metais", "600", "Pernai 50"),
        ("Per mėnesį", "50", "12 mėnesių"),
        ("Didžiausia rūšis", "Maistas", "100% metų sumos"),
    ],
    "an_empty_year_is_three_empty_cards": [
        ("Šiais metais", "&mdash;", ""),
        ("Per mėnesį", "&mdash;", ""),
        ("Didžiausia rūšis", "&mdash;", ""),
    ],
}


OVERVIEW_TIPS = {
    "a_running_year_to_its_boundary": CARD_TIPS,
    "a_past_year_reads_the_whole_year": CARD_TIPS,
    "an_empty_year_is_three_empty_cards": [],
}


OVERVIEW_EMPTY_CARDS = {
    "a_running_year_to_its_boundary": [],
    "a_past_year_reads_the_whole_year": [],
    "an_empty_year_is_three_empty_cards": ["&mdash;", "&mdash;", "&mdash;"],
}


def _empty_cards(content):
    """The text of each Card value marked empty."""
    return re.findall(
        element("div", "trend-card__value--empty") + r"[^>]*>\s*([^<]*?)\s*<", content
    )


# one seed, three readers (Q340's split by read, folded back into rows): the figures,
# the tips of two Cards, the empty marks of an empty year
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(stat_cards, OVERVIEW_CARDS, id="cards"),
        pytest.param(stat_card_tooltips, OVERVIEW_TIPS, id="tips"),
        pytest.param(_empty_cards, OVERVIEW_EMPTY_CARDS, id="empty_marks"),
    ],
)
@pytest.mark.parametrize("case", OVERVIEW_YEARS)
def test_overview_cards_read_their_year(client_logged, main_user, case, read, expected):
    content = _overview_of(client_logged, main_user, case)

    assert read(content) == expected[case]


def _this_and_last_years_months(content):
    chart = json.loads(
        re.search(r'id="chart-months-data"[^>]*>(.*?)</script>', content)[1]
    )
    data = {series["name"]: series["data"] for series in chart["series"]}
    return data["1999"], data["1998"]


def _duomenys_links(content):
    """(url, label) of each link that opens Duomenys."""
    return re.findall(r'<a\b[^>]*\shref="(/expenses/data/[^"]*)"[^>]*>([^<]*)', content)


DUOMENYS_AT_EACH_MONTH_AND_ALL = [
    *zip(
        (f"/expenses/data/{month}/" for month in range(1, 13)),
        MONTH_NAMES,
        strict=True,
    ),
    ("/expenses/data/all/", "Visi įrašai"),
]


# the title of the panel the months chart is drawn in
MONTHS_PANEL_TITLE = re.compile(
    rf"<h2 {hook('panel__title')}>([^<]*)</h2>\s*" r'<div id="chart-months-container">'
)


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            _this_and_last_years_months,
            (
                [0.0, 900.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 800.0],
            ),
            id="the_year_against_last_year_to_the_same_day",
        ),
        pytest.param(
            MONTHS_PANEL_TITLE.findall, ["Išlaidos per mėnesį"], id="months_panel_title"
        ),
        pytest.param(
            quick_add_pills,
            [
                ("button", "", 'hx-get="/expenses/new/"', "Pridėti išlaidas"),
                (
                    "button",
                    "types",
                    'hx-get="/expenses/type/new/"',
                    "Pridėti išlaidų rūšį",
                ),
                (
                    "button",
                    "types",
                    'hx-get="/expenses/name/new/"',
                    "Pridėti išlaidų pavadinimą",
                ),
                ("a", "", 'href="/expenses/import/"', "Importuoti čekį"),
            ],
            id="quick_add_offers_its_pills",
        ),
        pytest.param(
            lambda content: _duomenys_links(MAIN_NAV.search(content)[1]),
            DUOMENYS_AT_EACH_MONTH_AND_ALL,
            id="the_navbar_opens_duomenys_at_each_month_and_all",
        ),
        # the whole page: no link but the navbar's opens Duomenys
        pytest.param(
            _duomenys_links,
            DUOMENYS_AT_EACH_MONTH_AND_ALL,
            id="no_other_link_opens_duomenys",
        ),
    ],
)
@time_machine.travel("1999-09-15")
def test_the_overview_page_draws(client_logged, main_user, read, expected):
    select_year(main_user, 1999)
    ExpenseFactory(date=date(1999, 2, 5), price=90_000)
    ExpenseFactory(date=date(1998, 9, 10), price=80_000)
    ExpenseFactory(date=date(1998, 9, 20), price=5_000)

    content = client_logged.get(reverse("expenses:tab_index")).content.decode()

    assert read(content) == expected


YEAR_DATES = [date(1998, 1, 1), date(1999, 1, 1), date(1999, 2, 1)]


@pytest.mark.parametrize(
    "today, dates, kwargs, query, expected",
    [
        pytest.param(
            "1999-02-08",
            [date(1999, 1, 1), date(1999, 2, 7)],
            {"month": "1"},
            {"month": "2"},
            [date(1999, 1, 1)],
            id="the_path_wins_over_a_query",
        ),
        pytest.param(
            "1999-01-01",
            YEAR_DATES,
            {"month": "1"},
            {},
            [date(1999, 1, 1)],
            id="month_in_user_year",
        ),
        pytest.param(
            "1999-01-01",
            YEAR_DATES,
            {"month": "all"},
            {},
            [date(1999, 1, 1), date(1999, 2, 1)],
            id="all_is_the_year",
        ),
    ],
)
def test_expenses_list_filters_by_month(
    client_logged, main_user, today, dates, kwargs, query, expected
):
    select_year(main_user, 1999)
    for expense_date in dates:
        ExpenseFactory(date=expense_date)

    url = reverse("expenses:list", kwargs=kwargs)
    with time_machine.travel(today):
        content = client_logged.get(url, query).content.decode()

    listed = DATE_CELL.findall(content)
    assert sorted(listed) == [day.isoformat() for day in expected]


@pytest.mark.parametrize(
    "url_name, kwargs, read, expected",
    [
        pytest.param(
            "expenses:tab_index",
            {},
            lambda content: [
                card for card in stat_cards(content) if card[0] == "Per mėnesį"
            ],
            [("Per mėnesį", "100", "3 mėnesiai")],
            id="overview",
        ),
        pytest.param(
            "expenses:tab_data",
            {"month": "13"},
            lambda content: bool(re.search(_open_month(3)[0], content)),
            True,
            id="duomenys",
        ),
        pytest.param(
            "expenses:list",
            {"month": "13"},
            DATE_CELL.findall,
            ["1999-03-05"],
            id="list",
        ),
    ],
)
def test_a_page_reads_the_views_today(
    client_logged, main_user, mocker, url_name, kwargs, read, expected
):
    select_year(main_user, 1999)
    mocker.patch.object(
        core_kwargs, "date", mocker.Mock(today=lambda: date(1999, 3, 8))
    )
    ExpenseFactory(date=date(1999, 3, 5), price=30_000)
    ExpenseFactory(date=date(1999, 11, 5))

    content = client_logged.get(reverse(url_name, kwargs=kwargs)).content.decode()

    assert read(content) == expected


@pytest.mark.parametrize(
    "url, query, expected",
    [
        pytest.param("/expenses/list/1/", {}, "Sausio mėnesį įrašų nėra.", id="month"),
        pytest.param("/expenses/list/all/", {}, "1999 metais įrašų nėra.", id="all"),
        pytest.param(
            "/expenses/list/13/", {}, "Vasario mėnesį įrašų nėra.", id="13_today"
        ),
        pytest.param(
            "/expenses/search/", {"search": "xxx"}, "Nieko nerasta", id="no_match"
        ),
        pytest.param(
            "/expenses/search/",
            {"page": 2, "search": "xxx"},
            "Nieko nerasta",
            id="no_match_on_page_2",
        ),
        pytest.param("/expenses/search/", {}, "Nieko nerasta", id="no_search_given"),
        pytest.param(
            "/expenses/search/",
            {"search": "-y -5"},
            "Nieko nerasta",
            id="below_the_first_year",
        ),
        pytest.param(
            "/expenses/search/",
            {"search": "-y 10000"},
            "Nieko nerasta",
            id="above_the_last_year",
        ),
    ],
)
@time_machine.travel("1999-02-08")
def test_an_empty_list_draws_the_paper_notice(
    client_logged, main_user, url, query, expected
):
    main_user.year = 1999
    main_user.save()
    ExpenseFactory(date=date(1998, 5, 5))

    actual = client_logged.get(url, query).content.decode("utf-8")

    assert (
        bool(
            re.search(
                rf"<div {hook('alert')}>{re.escape(expected)}</div>",
                clean_content(actual),
            )
        ),
        bool(re.search(element(r"\w+", "alert-warning"), actual)),
    ) == (True, False)


@pytest.mark.parametrize(
    "pattern, expected",
    [
        pytest.param(
            lead_text(("main__date", "exception")),
            ["1999-01-03"],
            id="exception_mark",
        ),
        pytest.param(r'hx-trigger="([^"]*reload from:body)', [], id="no_reload"),
    ],
)
def test_a_duomenys_list_draws(client_logged, main_user, pattern, expected):
    select_year(main_user, 1999)
    ExpenseFactory(date=date(1999, 1, 3), exception=True)

    url = reverse("expenses:list", kwargs={"month": 1})
    content = client_logged.get(url).content.decode("utf-8")

    assert re.findall(pattern, content) == expected


# a row's cells in order: date, type, name, quantity, price, remark, attachment,
# account
ATTACHMENT_CELL, ACCOUNT_CELL = 6, 7
# the Image button: its url, target, the image it opens and its label
IMAGE_BUTTON = re.compile(
    r'<button type="button"[^>]*hx-get="([^"]*)"[^>]*hx-target="([^"]*)"'
    r'[^>]*data-url="([^"]*)">([^<]*)</button>'
)
# the Pdf link: its file, where it opens, its rel and its label
PDF_LINK = re.compile(
    r'<a role="button"[^>]*href="([^"]*)"[^>]*target="([^"]*)"'
    r'[^>]*rel="([^"]*)"[^>]*>([^<]*)</a>'
)


def _row_cells(content):
    (row,) = re.findall(r"<tbody>\s*<tr\b.*?</tr>", content, re.S)
    return [cell.strip() for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]


@pytest.mark.parametrize(
    "expense_kwargs, read, expected",
    [
        pytest.param(
            lambda: {"attachment": "receipt.jpg"},
            lambda cells: IMAGE_BUTTON.findall(cells[ATTACHMENT_CELL]),
            [("/modal/image/", "#imgModal", "/media/receipt.jpg", "Paveikslėlis")],
            id="image",
        ),
        pytest.param(
            lambda: {"attachment": "receipt.pdf"},
            lambda cells: PDF_LINK.findall(cells[ATTACHMENT_CELL]),
            [("/media/receipt.pdf", "_blank", "noopener noreferrer", "Pdf failas")],
            id="pdf",
        ),
        pytest.param(
            lambda: {"attachment": ""},
            lambda cells: cells[ATTACHMENT_CELL],
            "",
            id="no_attachment",
        ),
        pytest.param(
            lambda: {"account": AccountFactory(title="Kasa")},
            lambda cells: cells[ACCOUNT_CELL],
            "Kasa",
            id="account",
        ),
    ],
)
def test_a_list_row_draws_what_its_expense_holds(
    client_logged, main_user, expense_kwargs, read, expected
):
    select_year(main_user, 1999)
    ExpenseFactory(date=date(1999, 1, 3), **expense_kwargs())

    url = reverse("expenses:list", kwargs={"month": 1})
    content = client_logged.get(url).content.decode("utf-8")

    assert read(_row_cells(content)) == expected


@pytest.mark.parametrize(
    "read, expected_of",
    [
        pytest.param(
            SEARCH_FORM.findall,
            lambda url: [(url, "#tab_content", "search")],
            id="search_form",
        ),
        # the page's own, so the Tab draws no second
        pytest.param(
            IMAGE_MODAL.findall,
            lambda url: [("imgModalContainer", "imgModal")],
            id="no_second_image_modal",
        ),
    ],
)
def test_the_data_tab_draws(client_logged, read, expected_of):
    url = reverse("expenses:tab_data", kwargs={"month": 1})
    content = client_logged.get(url).content.decode("utf-8")

    assert read(content) == expected_of(url)


@pytest.mark.parametrize(
    "url",
    ["/expenses/list/1/", "/expenses/load_expense_name/", "/expenses/import/"],
    ids=["list", "load_expense_name", "import"],
)
def test_anonymous_is_sent_to_login(client, url):
    # a view that serves anonymous crashes on its user: read that as a status, not an
    # error
    client.raise_request_exception = False
    response = client.get(url)

    assert response.status_code == 302
    assert response.url == f"{reverse('users:login')}?next={url}"


@time_machine.travel("1974-08-08")
def test_a_new_expense_form_dates_today_in_the_users_year(main_user, client_logged):
    main_user.year = 3000
    main_user.save()

    content = client_logged.get(reverse("expenses:new")).content.decode("utf-8")

    assert re.findall(
        r'<input type="(\w+)" name="date"(?: value="([^"]*)")?', content
    ) == [("text", "3000-08-08")]


# (id, label) of each submit button in the form's footer
SUBMIT_BUTTONS = re.compile(
    r'<button type="submit" id="(\w+)"[^>]*>\s*([^<]*?)\s*</button>'
)


# the file control's button speaks the app's language; the name shown with no file
# chosen is core's test_a_file_input_reads_no_file_chosen_until_one_is
FILE_BUTTON = re.compile(rf"<span {hook('file-input__button')}>([^<]*)</span>")


def _new_url(expense):
    return reverse("expenses:new")


def _update_url(expense):
    return reverse("expenses:update", kwargs={"pk": expense.pk})


@pytest.mark.parametrize(
    "url_of, expected",
    [
        pytest.param(
            _new_url,
            [("_new", "Įrašyti ir kitą"), ("_close", "Įrašyti ir uždaryti")],
            id="new",
        ),
        pytest.param(
            _update_url,
            [("_close", "Atnaujinti ir uždaryti")],
            id="update",
        ),
    ],
)
def test_an_expense_form_offers_its_buttons(client_logged, url_of, expected):
    content = client_logged.get(url_of(ExpenseFactory())).content.decode("utf-8")

    assert SUBMIT_BUTTONS.findall(content) == expected


def test_an_expense_form_names_its_file_button(client_logged):
    content = client_logged.get(reverse("expenses:new")).content.decode("utf-8")

    assert FILE_BUTTON.findall(content) == ["Pasirinkti failą"]


@pytest.mark.parametrize(
    "url_of",
    [pytest.param(_new_url, id="new"), pytest.param(_update_url, id="update")],
)
def test_a_save_without_htmx_lands_on_duomenys_at_the_saved_month(
    client_logged, url_of
):
    expense = ExpenseFactory(date=date(1999, 1, 1))

    response = client_logged.post(
        url_of(expense), _update_data(expense, date="1999-05-03")
    )

    assert response.status_code == 302
    assert response["Location"] == "/expenses/data/5/"


def _form_values(content):
    """The value of each field a person fills: a text or number input's (type,
    value), whether a checkbox is checked, a textarea's text, a select's selected
    (value, label)."""
    inputs = [
        (name, (kind, value))
        for kind, name, value in re.findall(
            r'<input type="(text|number)" name="(\w+)" value="([^"]*)"', content
        )
    ]
    checkboxes = [
        (name, attrs.endswith(" checked"))
        for name, attrs in re.findall(
            r'<input type="checkbox" name="(\w+)"([^>]*)>', content
        )
    ]
    textareas = re.findall(
        r'<textarea name="(\w+)"[^>]*>\s*([^<]*?)</textarea>', content
    )
    selects = [
        (
            name,
            [
                (value, label)
                for value, chosen, label in OPTIONS.findall(body)
                if chosen
            ],
        )
        for name, body in re.findall(
            r'<select name="(\w+)"[^>]*>(.*?)</select>', content, re.S
        )
    ]
    return dict(inputs + checkboxes + textareas + selects)


def _expense_to_update():
    food = ExpenseTypeFactory(title="Maistas")
    expense = ExpenseFactory(
        date=date(1999, 1, 3),
        price=1,
        quantity=7,
        remark="Pastaba",
        exception=True,
        account=AccountFactory(title="Kasa"),
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )
    return _update_url(expense), {
        "date": ("text", "1999-01-03"),
        "account": [(str(expense.account.pk), "Kasa")],
        "expense_type": [(str(food.pk), "Maistas")],
        "expense_name": [(str(expense.expense_name.pk), "Duona")],
        "quantity": ("number", "7"),
        "price": ("text", "0.01"),
        "remark": "Pastaba",
        "exception": True,
    }


def _type_to_update():
    home = ExpenseTypeFactory(title="Būstas", necessary=True)
    url = reverse("expenses:type_update", kwargs={"pk": home.pk})
    return url, {"title": ("text", "Būstas"), "necessary": True}


def _name_to_update():
    food = ExpenseTypeFactory(title="Maistas")
    name = ExpenseNameFactory(title="Duona", parent=food)
    url = reverse("expenses:name_update", kwargs={"pk": name.pk})
    return url, {"parent": [(str(food.pk), "Maistas")], "title": ("text", "Duona")}


@pytest.mark.parametrize(
    "make",
    [_expense_to_update, _type_to_update, _name_to_update],
    ids=["expense", "type", "name"],
)
def test_an_update_form_loads_the_rows_values(client_logged, make):
    url, expected = make()

    form = client_logged.get(url).content.decode()

    assert _form_values(form) == expected


def _update_data(expense, **overrides):
    return {
        "price": 150,
        "quantity": 33,
        "date": expense.date,
        "remark": "Pastaba",
        "account": expense.account.pk,
        "expense_type": expense.expense_type.pk,
        "expense_name": expense.expense_name.pk,
        **overrides,
    }


@pytest.mark.parametrize(
    "url_of, rows, created, price, posted_date, expected_price",
    [
        pytest.param(_new_url, 2, {}, 0.01, "1999-01-01", 1, id="new"),
        pytest.param(
            _update_url, 1, {}, 150, "1999-12-31", 15_000, id="saves_posted_values"
        ),
        pytest.param(
            _update_url, 1, {}, 150, "2010-12-31", 15_000, id="to_another_year"
        ),
        pytest.param(
            _update_url,
            1,
            {"date": date(2000, 3, 3), "price": 477},
            4.89,
            "2000-03-04",
            489,
            id="float_price_is_whole_cents",
        ),
    ],
)
def test_a_posted_expense_is_stored_as_posted(
    client_logged,
    url_of,
    rows,
    created,
    price,
    posted_date,
    expected_price,
):
    expense = ExpenseFactory(**created)
    new_account = AccountFactory(title="Kitas")
    new_type = ExpenseTypeFactory(title="XXX")
    new_name = ExpenseNameFactory(title="YYY", parent=new_type)
    data = _update_data(
        expense,
        price=price,
        date=posted_date,
        account=new_account.pk,
        expense_type=new_type.pk,
        expense_name=new_name.pk,
    )

    client_logged.post(url_of(expense), data)

    # the last expense: a new one, or the factory's when an update stored no other
    actual = models.Expense.objects.order_by("pk").last()
    assert (
        models.Expense.objects.count(),
        actual.date,
        actual.price,
        actual.quantity,
        actual.account,
        actual.expense_type.title,
        actual.expense_name.title,
        actual.remark,
    ) == (
        rows,
        date.fromisoformat(posted_date),
        expected_price,
        33,
        new_account,
        "XXX",
        "YYY",
        "Pastaba",
    )


@pytest.mark.parametrize(
    "cents, shown", [(150_050, "1500.50"), (1200, "12.00")], ids=["tenths", "whole"]
)
def test_an_update_form_saved_untouched_keeps_its_price(client_logged, cents, shown):
    expense = ExpenseFactory(price=cents)
    url = _update_url(expense)

    _, price = _form_values(client_logged.get(url).content.decode())["price"]
    client_logged.post(url, _update_data(expense, price=price))

    # the posted quantity shows the save was taken
    stored = models.Expense.objects.values_list("price", "quantity").get()
    assert (price, stored) == (shown, (cents, 33))


NAME_REFUSED = [("expense_name", INVALID_CHOICE)]
BEFORE_THE_UPDATE = (date(1998, 6, 1), 555, "N-1998")


@pytest.mark.parametrize(
    "posted_date, posted_name, errors, stored",
    [
        pytest.param(
            "1998-06-01",
            "N-1998",
            [],
            (date(1998, 6, 1), 15_000, "N-1998"),
            id="its_year",
        ),
        pytest.param(
            "1998-06-01",
            "N-1999",
            NAME_REFUSED,
            BEFORE_THE_UPDATE,
            id="the_selected_year",
        ),
        pytest.param(
            "1997-06-01",
            "N-1998",
            NAME_REFUSED,
            BEFORE_THE_UPDATE,
            id="the_year_it_leaves",
        ),
        pytest.param(
            "1997-06-01",
            "N-1997",
            [],
            (date(1997, 6, 1), 15_000, "N-1997"),
            id="the_year_it_moves_to",
        ),
    ],
)
def test_an_update_takes_only_a_name_of_the_expense_year(
    main_user, client_logged, posted_date, posted_name, errors, stored
):
    select_year(main_user, 1999)
    parent = ExpenseTypeFactory()
    names = {
        f"N-{year}": ExpenseNameFactory(
            title=f"N-{year}", parent=parent, valid_for=year
        )
        for year in (1997, 1998, 1999)
    }
    expense = ExpenseFactory(
        date=date(1998, 6, 1),
        price=555,
        expense_type=parent,
        expense_name=names["N-1998"],
    )

    response = client_logged.post(
        _update_url(expense),
        _update_data(expense, date=posted_date, expense_name=names[posted_name].pk),
    )

    assert (
        field_errors(response.content.decode()),
        models.Expense.objects.values_list(
            "date", "price", "expense_name__title"
        ).get(),
    ) == (errors, stored)


@pytest.mark.parametrize(
    "valid_for, errors, stored",
    [
        pytest.param(
            1998, [], [(date(1998, 6, 1), 15_000, "Dovanos")], id="the_posted_year"
        ),
        pytest.param(1999, NAME_REFUSED, [], id="the_selected_year"),
    ],
)
def test_a_new_expense_takes_only_a_name_of_its_posted_year(
    main_user, client_logged, valid_for, errors, stored
):
    select_year(main_user, 1999)
    name = ExpenseNameFactory(title="Dovanos", valid_for=valid_for)
    data = {
        "date": "1998-06-01",
        "price": 150,
        "quantity": 1,
        "account": AccountFactory().pk,
        "expense_type": name.parent.pk,
        "expense_name": name.pk,
    }

    response = client_logged.post(reverse("expenses:new"), data)

    assert (
        field_errors(response.content.decode()),
        list(
            models.Expense.objects.values_list("date", "price", "expense_name__title")
        ),
    ) == (errors, stored)


@pytest.mark.parametrize(
    "url_of, posted_date, closed, stored",
    [
        pytest.param(
            _new_url,
            "1998-06-01",
            1998,
            [
                (date(1998, 1, 3), 555, "Kasa"),
                (date(1998, 6, 1), 15_000, "Uždaryta"),
            ],
            id="new",
        ),
        pytest.param(
            _update_url,
            "1997-06-01",
            1997,
            [(date(1997, 6, 1), 15_000, "Uždaryta")],
            id="update",
        ),
    ],
)
def test_an_expense_is_stored_on_an_account_open_in_its_posted_year(
    main_user, client_logged, url_of, posted_date, closed, stored
):
    select_year(main_user, 1999)
    expense = ExpenseFactory(
        date=date(1998, 1, 3), price=555, account=AccountFactory(title="Kasa")
    )
    account = AccountFactory(title="Uždaryta", closed=closed)

    response = client_logged.post(
        url_of(expense), _update_data(expense, date=posted_date, account=account.pk)
    )

    assert (
        field_errors(response.content.decode()),
        list(
            models.Expense.objects.order_by("pk").values_list(
                "date", "price", "account__title"
            )
        ),
    ) == ([], stored)


def _expense_of(journal):
    return ExpenseFactory(
        expense_type=ExpenseTypeFactory(title="yyy", journal=journal),
        account=AccountFactory(title="a2", journal=journal),
    )


def _other_journals_type(journal):
    return ExpenseTypeFactory(title="yyy", journal=journal)


def _other_journals_name(journal):
    return ExpenseNameFactory(parent=ExpenseTypeFactory(title="yyy", journal=journal))


@pytest.mark.parametrize(
    "url_name, other_row",
    [
        pytest.param("expenses:update", _expense_of, id="expense"),
        pytest.param("expenses:delete", _expense_of, id="expense_delete"),
        pytest.param("expenses:type_update", _other_journals_type, id="type"),
        pytest.param("expenses:name_update", _other_journals_name, id="name"),
    ],
)
def test_a_form_does_not_load_another_journals_row(
    client_logged, second_user, url_name, other_row
):
    other = other_row(second_user.journal)

    response = client_logged.get(reverse(url_name, kwargs={"pk": other.pk}))

    assert response.status_code == 404


@pytest.mark.parametrize(
    "query, data_url, tab_url",
    [
        pytest.param(
            "?search=zzz",
            "/expenses/search/?search=zzz",
            "/expenses/data/all/?search=zzz",
            id="search",
        ),
        pytest.param(
            "?search=zzz&page=2",
            "/expenses/search/?search=zzz&amp;page=2",
            "/expenses/data/all/?search=zzz&amp;page=2",
            id="search_page",
        ),
    ],
)
def test_duomenys_search_lives_in_its_url(client_logged, query, data_url, tab_url):
    url = reverse("expenses:tab_data", kwargs={"month": "all"})
    content = client_logged.get(f"{url}{query}", headers={"HX-Request": "true"})
    content = content.content.decode("utf-8")

    assert (
        re.findall(r'id="data"[^>]*hx-get="([^"]*)"', content),
        re.findall(r'<div hx-get="([^"]*)" hx-target="#tab_content"', content),
    ) == ([data_url], [tab_url])


# a row's or the totals' quantity and price cells, the price's state between
QUANTITY_AND_PRICE = FIGURE_STATE + r"\s*" + FIGURE_STATE


@pytest.mark.parametrize(
    "price, quantity, expected",
    [
        pytest.param(7777, 13, ("", "13", "", "77,77"), id="converted"),
        pytest.param(100_000, 13, ("", "13", "", "1.000,00"), id="with_thousands"),
        pytest.param(0, 13, ("", "13", "empty", NOTHING), id="zero"),
        # a quantity of 0 is the empty mark too (Q44.10b)
        pytest.param(7777, 0, ("empty", NOTHING, "", "77,77"), id="no_quantity"),
        # a quantity in whole numbers, grouped as the totals' (Q61.1)
        pytest.param(7777, 1234, ("", "1.234", "", "77,77"), id="quantity_thousands"),
    ],
)
def test_expenses_list_price_converted(
    client_logged, main_user, price, quantity, expected
):
    select_year(main_user, 1999)
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseFactory(
        date=date(1999, 1, 3),
        price=price,
        quantity=quantity,
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:list", kwargs={"month": 1})
    content = flat_figure_cells(client_logged.get(url).content.decode("utf-8"))

    assert re.findall(
        rf"<tr hx-get=[^>]*>\s*{lead_text('main__date')}\s*"
        r"<td\b[^>]*>([^<]*)</td>\s*<td\b[^>]*>([^<]*)</td>\s*" + QUANTITY_AND_PRICE,
        content,
    ) == [("1999-01-03", "Maistas", "Duona", *expected)]


def test_view_expenses_delete_load_form(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    expense = ExpenseFactory(
        date=date(1999, 1, 3),
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:delete", kwargs={"pk": expense.pk})
    response = client_logged.get(url)

    actual = response.content.decode("utf-8")

    assert delete_question(actual) == ["1999-01-03/Maistas/Duona"]


@pytest.mark.parametrize(
    "journal, kept",
    [
        pytest.param("own", False, id="own"),
        pytest.param("other", True, id="other_journal"),
    ],
)
def test_a_delete_post_takes_only_its_own_journals_expense(
    client_logged, main_user, second_user, journal, kept
):
    owner = {"own": main_user, "other": second_user}[journal]
    expense = _expense_of(owner.journal)

    client_logged.post(reverse("expenses:delete", kwargs={"pk": expense.pk}))

    assert models.Expense.objects.filter(pk=expense.pk).exists() == kept


@pytest.mark.parametrize(
    "url_of, form_id",
    [
        pytest.param(lambda: reverse("expenses:new"), "generic-form", id="new"),
        pytest.param(
            lambda: _update_url(ExpenseFactory()), "generic-form", id="update"
        ),
        pytest.param(
            lambda: reverse("expenses:delete", kwargs={"pk": ExpenseFactory().pk}),
            "delete-form",
            id="delete",
        ),
        pytest.param(
            lambda: reverse("expenses:type_new"), "generic-form", id="type_new"
        ),
        pytest.param(
            lambda: reverse("expenses:name_new"), "generic-form", id="name_new"
        ),
        pytest.param(_type_update_url, "generic-form", id="type_update"),
        pytest.param(_name_update_url, "generic-form", id="name_update"),
    ],
)
def test_each_form_posts_to_its_url(client_logged, url_of, form_id):
    url = url_of()
    actual = client_logged.get(url).content.decode("utf-8")

    assert form_posts_to(actual, form_id) == url


@pytest.mark.parametrize(
    "url_of, year",
    [
        pytest.param(lambda: reverse("expenses:name_new"), 1999, id="new"),
        pytest.param(_name_update_url, 1999, id="update"),
        pytest.param(_name_update_url, 1973, id="before_the_pickers_first_year"),
        pytest.param(_name_update_url, 2060, id="past_the_pickers_last_year"),
    ],
)
def test_a_posted_expense_name_is_stored_as_posted(client_logged, url_of, year):
    url = url_of()
    food = ExpenseTypeFactory(title="Maistas")

    client_logged.post(url, {"title": "TTT", "valid_for": year, "parent": food.pk})

    # the one name: the new one, or the one the update stored over
    actual = models.ExpenseName.objects.get()
    assert (actual.title, actual.parent, actual.valid_for) == ("TTT", food, year)


def _name_options(response):
    content = response.content.decode()
    # the empty choice opens every rendered dropdown, so a blank page is not "no names"
    assert content.lstrip().startswith(f'<option value="">{PICK}</option>')
    return re.findall(r'<option value="\d+">([^<]*)</option>', content)


def _pk(expense_type):
    return expense_type.pk


def _names_row(names, type_field, params, expected, *, value_of=_pk, journal="own", id):
    """A load_expense_name case: the names under a type of `journal`, the query's
    type field, the type's value in it (`value_of` the type), the other params and
    the names listed."""
    return pytest.param(names, journal, type_field, value_of, params, expected, id=id)


@pytest.mark.parametrize(
    "names, journal, type_field, value_of, params, expected",
    [
        _names_row(
            [{"title": "N"}],
            "expense_type",
            {},
            [],
            value_of=lambda expense_type: "abc",
            id="type_not_integer",
        ),
        _names_row(
            [{"title": "N"}],
            "expense_type",
            {},
            [],
            journal="other",
            id="other_journal_type",
        ),
        _names_row(
            [{"title": "N"}],
            "form-3-expense_type",
            {"prefix": "form-3"},
            ["N"],
            id="prefix",
        ),
        _names_row(
            [{"title": "N"}],
            "expense_type",
            {"prefix": "form-3"},
            [],
            id="prefix_reads_only_prefixed_field",
        ),
        _names_row(
            [
                {"title": "N-default"},
                {"title": "N-1999", "valid_for": 1999},
                {"title": "N-1998", "valid_for": 1998},
            ],
            "expense_type",
            {},
            ["N-default", "N-1999"],
            id="user_year",
        ),
        _names_row(
            [
                {"title": "N-default"},
                {"title": "N-1999", "valid_for": 1999},
                {"title": "N-2005", "valid_for": 2005},
            ],
            "expense_type",
            {"year": 2005},
            ["N-default", "N-2005"],
            id="year",
        ),
        _names_row(
            [
                {"title": "N-1999", "valid_for": 1999},
                {"title": "N-2005", "valid_for": 2005},
            ],
            "expense_type",
            {"year": "abc"},
            ["N-1999"],
            id="year_not_integer_falls_back_to_user_year",
        ),
    ],
)
def test_load_expense_name_reads_the_type_prefix_and_year(
    client_logged,
    main_user,
    second_user,
    names,
    journal,
    type_field,
    value_of,
    params,
    expected,
):
    select_year(main_user, 1999)
    owner = {"own": main_user, "other": second_user}[journal]
    expense_type = ExpenseTypeFactory(journal=owner.journal)
    for name in names:
        ExpenseNameFactory(parent=expense_type, **name)
    # a name every year has, under a type nobody asks for
    ExpenseNameFactory(
        title="Other",
        parent=ExpenseTypeFactory(title="Other", journal=main_user.journal),
    )

    url = reverse("expenses:load_expense_name")
    response = client_logged.get(url, {type_field: value_of(expense_type)} | params)

    assert _name_options(response) == expected


@pytest.mark.parametrize(
    "url, query, dates, rows",
    [
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "pastaba"},
            ["2000-01-15", "1999-01-15"],
            [("", "2000-01-15"), ("table-group-divider", "1999-01-15")],
            id="search_two_januaries",
        ),
        pytest.param(
            reverse_lazy("expenses:list", kwargs={"month": "all"}),
            {},
            ["1999-01-15", "1999-02-15", "1999-02-20"],
            [
                ("", "1999-02-20"),
                ("", "1999-02-15"),
                ("table-group-divider", "1999-01-15"),
            ],
            id="year_list_two_months",
        ),
    ],
)
def test_a_divider_opens_each_new_month(
    client_logged, main_user, url, query, dates, rows
):
    select_year(main_user, 1999)
    for on in dates:
        ExpenseFactory(date=date.fromisoformat(on), remark="Pastaba")

    content = client_logged.get(url, query).content.decode("utf-8")

    found = re.findall(
        r'<tr hx-get="[^"]*"[^>]*class="([^"]*)">\s*'
        + lead_link("main__date", r"([\d-]+)"),
        content,
    )
    assert [(divider(classes), day) for classes, day in found] == rows


def test_search_found(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseFactory(
        date=date(1999, 1, 3),
        remark="Pastaba",
        expense_type=food,
        expense_name=ExpenseNameFactory(title="Duona", parent=food),
    )

    url = reverse("expenses:search")
    response = client_logged.get(url, {"search": "maist"})
    # the rows' text cells, the date in its Lead cell: the foot's Viso is TOTALS_ROW's
    rows = response.content.decode("utf-8").split("<tfoot>")[0]

    found = re.findall(
        rf"{lead_text('main__date')}"
        rf"|<td (?![^>]*\bmain__date\b){hook('text-left')}>([^<]*)</td>",
        rows,
    )
    assert ["".join(cell) for cell in found] == [
        "1999-01-03",
        "Maistas",
        "Duona",
        "Pastaba",
    ]


def _page_links(content):
    """(url, text, title, target) of each page link. A page of only a query lands on
    the Duomenys url the search was pushed to, and reloads its tab."""
    return [
        (link["url"], link["text"], link["title"], link["target"])
        for link in page_links(content)
    ]


def _two_pages_of_maistas(_):
    account = AccountFactory()
    expense_type = ExpenseTypeFactory(title="Maistas")
    expense_name = ExpenseNameFactory(parent=expense_type)
    expenses = ExpenseFactory.build_batch(
        51, account=account, expense_type=expense_type, expense_name=expense_name
    )
    models.Expense.objects.bulk_create(expenses)


# the search list's footer: Viso, two empty cells, the quantity and the price, the
# columns past them left blank, the bins' too
TOTALS_ROW = re.compile(
    rf"<tfoot>\s*<tr {hook('main__total')}>\s*<td\b[^>]*>Viso</td>"
    r"\s*<td></td>\s*<td></td>\s*" + QUANTITY_AND_PRICE + r"\s*"
    r'<td colspan="4"></td>\s*</tr>'
)
CAPTION = re.compile(r"<caption>([^<]*)</caption>")
SEARCH_CHART_DATA = re.compile(r'<script id="chart-search-data"[^>]*>(.*?)</script>')


def _statistic(content):
    """(how many Cards, how many chart data scripts) a list draws."""
    return (
        len(re.findall(element("div", "trend-card"), content)),
        len(SEARCH_CHART_DATA.findall(content)),
    )


@pytest.mark.parametrize(
    "url, query, read, expected, rows",
    [
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "xxx"},
            TOTALS_ROW.findall,
            [("", "5", "", "5,00")],
            2,
            id="search_totals",
        ),
        # the head, the rows and the total row span the same columns
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "xxx"},
            row_widths,
            [[9]],
            2,
            id="search_columns",
        ),
        # rows summing to 0 still draw the total row, its price the empty mark
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "zero"},
            TOTALS_ROW.findall,
            [("", "1", "empty", NOTHING)],
            1,
            id="search_zero_totals",
        ),
        # rows with no quantity draw the quantity's total as the empty mark
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "noqty"},
            TOTALS_ROW.findall,
            [("empty", NOTHING, "", "4,00")],
            1,
            id="search_no_quantity_totals",
        ),
        # the Cards and the chart are a search's alone, beside the month list's and
        # Month's opened day's absent ones, so a page that threw reads red too
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "xxx"},
            _statistic,
            (3, 0),
            2,
            id="search_cards",
        ),
        # a miss draws the notice alone (A5)
        pytest.param(
            reverse_lazy("expenses:search"),
            {"search": "nothing"},
            lambda content: (*_statistic(content), content.count("Nieko nerasta")),
            (0, 0, 1),
            0,
            id="miss_cards",
        ),
        pytest.param(
            reverse_lazy("expenses:list", kwargs={"month": 1}),
            {},
            _statistic,
            (0, 0),
            5,
            id="month_cards",
        ),
        pytest.param(
            reverse_lazy(
                "bookkeeping:expand_day_expenses", kwargs={"date": date(1999, 1, 3)}
            ),
            {},
            _statistic,
            (0, 0),
            5,
            id="opened_day_cards",
        ),
        pytest.param(
            reverse_lazy("expenses:list", kwargs={"month": 1}),
            {},
            lambda content: content.count("<tfoot>"),
            0,
            5,
            id="month_totals",
        ),
        pytest.param(
            reverse_lazy("expenses:list", kwargs={"month": 1}),
            {},
            lambda content: content.count("<caption>"),
            0,
            5,
            id="month_average",
        ),
    ],
)
def test_a_search_alone_sums_its_rows(
    client_logged, main_user, url, query, read, expected, rows
):
    select_year(main_user, 1999)
    ExpenseFactory(date=date(1999, 1, 3), price=100)
    ExpenseFactory(date=date(1999, 1, 3), price=200, quantity=2, remark="xxx")
    ExpenseFactory(date=date(1999, 1, 3), price=300, quantity=3, remark="xxx")
    ExpenseFactory(date=date(1999, 1, 3), price=0, quantity=1, remark="zero")
    ExpenseFactory(date=date(1999, 1, 3), price=400, quantity=0, remark="noqty")

    content = client_logged.get(url, query).content.decode("utf-8")

    assert (DATE_CELL.findall(content), read(flat_figure_cells(content))) == (
        ["1999-01-03"] * rows,
        expected,
    )


def _match(when, cents, quantity, **kwargs):
    ExpenseFactory(date=when, price=cents, quantity=quantity, remark="xxx", **kwargs)


def _over_years(second_user):
    # 18600 cents over 100 units: 1,86 a unit
    _match(date(1997, 3, 1), 10000, 60)
    _match(date(1999, 2, 1), 8600, 40)
    # another journal's match counts nowhere: 1998 would not be 0
    journal = second_user.journal
    _match(
        date(1998, 5, 5),
        99900,
        1,
        expense_type=ExpenseTypeFactory(title="yyy", journal=journal),
        account=AccountFactory(title="a2", journal=journal),
    )


def _in_a_past_year(_):
    _match(date(1998, 1, 1), 1200, 1)
    _match(date(1998, 3, 1), 2400, 2)


def _one_year_finished(_):
    _match(date(1998, 1, 1), 1200, 1)
    _match(date(1999, 1, 5), 600, 1)


def _in_a_coming_year(_):
    _match(date(2000, 1, 1), 1200, 1)
    _match(date(2000, 2, 1), 600, 1)


def _in_this_year(_):
    _match(date(1999, 1, 3), 1200, 1)
    _match(date(1999, 2, 5), 600, 1)


def _twelve_in_a_month(_):
    for _day in range(12):
        _match(date(1999, 1, 3), 100, 1)


def _with_no_quantity(_):
    _match(date(1999, 1, 3), 500, 0)


def _over_two_pages_of_one_month(_):
    expense_type = ExpenseTypeFactory()
    models.Expense.objects.bulk_create(
        ExpenseFactory.build_batch(
            51,
            date=date(1999, 1, 3),
            price=100,
            quantity=1,
            remark="xxx",
            account=AccountFactory(),
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(parent=expense_type),
        )
    )


def _search_chart(content):
    """(the Panel titles, the chart's categories and texts) a search draws."""
    data = SEARCH_CHART_DATA.findall(content)
    chart = json.loads(data[0]) if data else {}
    return (
        panel_heads(content),
        chart.get("categories", []),
        chart.get("text", {}),
    )


@pytest.mark.parametrize(
    "seed, query, read, expected",
    [
        pytest.param(
            _two_pages_of_maistas,
            {"search": "maistas"},
            lambda content: content.count("<tr hx-get="),
            50,
            id="first_page",
        ),
        pytest.param(
            _two_pages_of_maistas,
            {"page": 2, "search": "maistas"},
            lambda content: content.count("<tr hx-get="),
            1,
            id="second_page",
        ),
        pytest.param(
            _two_pages_of_maistas,
            {"search": "maistas"},
            _page_links,
            [
                ("?page=2&search=maistas", "2", "", "#tab_content"),
                ("?page=2&search=maistas", "", "Kitas puslapis", "#tab_content"),
            ],
            id="page_links",
        ),
        pytest.param(
            _two_pages_of_maistas,
            {"page": 2, "search": "maistas"},
            _page_links,
            [
                ("?page=1&search=maistas", "", "Ankstesnis puslapis", "#tab_content"),
                ("?page=1&search=maistas", "1", "", "#tab_content"),
            ],
            id="second_page_links",
        ),
        # the table's caption went; the Cards hold the unit price
        pytest.param(
            _over_years,
            {"search": "xxx"},
            CAPTION.findall,
            [],
            id="search_has_no_caption",
        ),
        # Q18.2: no money Card wears the unit
        pytest.param(
            _over_years,
            {"search": "xxx"},
            lambda content: content.count("trend-card__unit"),
            0,
            id="search_cards_unit",
        ),
        pytest.param(
            _over_years,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", "100", "1997–1999"),
                ("Suma", "186", "2 įrašai"),
                ("Vidutinė vieneto kaina", "1,86", "suma / kiekis"),
                ("Vidurkis per metus", "50", "1997–1998"),
            ],
            id="cards_over_years",
        ),
        pytest.param(
            _in_a_past_year,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", "3", "1998"),
                ("Suma", "36", "2 įrašai"),
                ("Vidutinė vieneto kaina", "12,00", "suma / kiekis"),
                ("Vidurkis per mėnesį", "3", "12 mėnesių"),
            ],
            id="cards_in_a_year",
        ),
        # today's year: the average reads the months reached, January and February
        pytest.param(
            _in_this_year,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", "2", "1999"),
                ("Suma", "18", "2 įrašai"),
                ("Vidutinė vieneto kaina", "9,00", "suma / kiekis"),
                ("Vidurkis per mėnesį", "9", "2 mėnesiai"),
            ],
            id="cards_in_this_year",
        ),
        pytest.param(
            _twelve_in_a_month,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", "12", "1999-01"),
                ("Suma", "12", "12 įrašų"),
                ("Vidutinė vieneto kaina", "1,00", "suma / kiekis"),
            ],
            id="cards_of_twelve_records",
        ),
        # page 2 shows one row; the Cards count all 51, and one month has no average
        pytest.param(
            _over_two_pages_of_one_month,
            {"search": "xxx", "page": 2},
            stat_cards,
            [
                ("Kiekis", "51", "1999-01"),
                ("Suma", "51", "51 įrašas"),
                ("Vidutinė vieneto kaina", "1,00", "suma / kiekis"),
            ],
            id="cards_on_page_2",
        ),
        # 1998 alone is finished: its own year is the note
        pytest.param(
            _one_year_finished,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", "2", "1998–1999"),
                ("Suma", "18", "2 įrašai"),
                ("Vidutinė vieneto kaina", "9,00", "suma / kiekis"),
                ("Vidurkis per metus", "12", "1998"),
            ],
            id="cards_with_one_year_finished",
        ),
        # Q18.4: no month of a Coming year is reached, so it has no average
        pytest.param(
            _in_a_coming_year,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", "2", "2000"),
                ("Suma", "18", "2 įrašai"),
                ("Vidutinė vieneto kaina", "9,00", "suma / kiekis"),
            ],
            id="cards_in_a_coming_year",
        ),
        pytest.param(
            _with_no_quantity,
            {"search": "xxx"},
            stat_cards,
            [
                ("Kiekis", NOTHING, "1999-01"),
                ("Suma", "5", "1 įrašas"),
                ("Vidutinė vieneto kaina", "&mdash;", ""),
            ],
            id="cards_with_no_quantity",
        ),
        pytest.param(
            _over_years,
            {"search": "xxx"},
            _search_chart,
            (
                [("Suma per metus", "")],
                ["1997", "1998", "1999"],
                {
                    "sum": "Suma",
                    "average": "Vidurkis per metus",
                    "unfinished": "neįskaičiuota į vidurkį",
                },
            ),
            id="chart_over_years",
        ),
        pytest.param(
            _in_a_past_year,
            {"search": "xxx"},
            _search_chart,
            (
                [("Suma per mėnesį", "")],
                MONTH_NAMES,
                {
                    "sum": "Suma",
                    "average": "Vidurkis per mėnesį",
                    "unfinished": "neįskaičiuota į vidurkį",
                },
            ),
            id="chart_in_a_year",
        ),
        pytest.param(
            _over_two_pages_of_one_month,
            {"search": "xxx"},
            _search_chart,
            ([], [], {}),
            id="no_chart_in_a_month",
        ),
    ],
)
# early in 1999: a clock 40 days off reads 1998 as unfinished
@time_machine.travel("1999-02-08")
def test_a_search_draws_its_rows_cards_and_chart(
    client_logged, second_user, seed, query, read, expected
):
    seed(second_user)

    content = client_logged.get(reverse("expenses:search"), query).content.decode()

    assert read(content) == expected


def test_a_searchs_statistic_costs_the_same_queries_for_2_matches_as_for_6(
    client_logged,
):
    def search():
        client_logged.get(reverse("expenses:search"), {"search": "xxx"})

    for year in (1997, 1998):
        _match(date(year, 1, 1), 100, 1)
    two = count_queries(search)

    for year in (1999, 2000, 2001, 2002):
        _match(date(year, 2, 1), 100, 1)

    assert count_queries(search) == two


def _get(view):
    return view.get(view.request)


def _import_save(rf, user):
    request = rf.post("/")
    request.user = user

    return expenses_import.ImportSave().post(request)


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda rf, u: view_for(rf, u, expense_views.TabIndex).get_context_data(),
            id="tab_index",
        ),
        pytest.param(
            lambda rf, u: view_for(rf, u, TabTypes).get_context_data(), id="tab_types"
        ),
        pytest.param(lambda rf, u: view_for(rf, u, Lists).get_queryset(), id="list"),
        pytest.param(
            lambda rf, u: _get(view_for(rf, u, LoadExpenseName, "/?expense_type=1")),
            id="load_expense_name",
        ),
        pytest.param(lambda rf, u: _import_save(rf, u), id="import_save"),
        pytest.param(
            lambda rf, u: ReviewLineForm(user=u, year=1999), id="review_line_form"
        ),
    ],
)
def test_a_user_with_no_year_raises(rf, main_user, call):
    main_user.year = None

    with pytest.raises(ValueError, match="has no year"):
        call(rf, main_user)


@pytest.mark.parametrize(
    "read, expected_of",
    [
        pytest.param(
            lambda content: re.findall(edit_row_opening(ANY_URL), content),
            lambda expense: [reverse("expenses:update", kwargs={"pk": expense.pk})],
            id="row_opens_its_update_form",
        ),
        # the date and the bin hold the acts, and no other control is drawn
        pytest.param(
            acts_both_ways,
            lambda expense: both_ways(EXPENSE_ACTS(expense.pk)),
            id="row_date_and_bin_open_its_own_forms",
        ),
    ],
)
def test_a_month_list_opens_its_rows_acts(client_logged, main_user, read, expected_of):
    select_year(main_user, 1999)
    expense = ExpenseFactory(date=date(1999, 1, 3))

    url = reverse("expenses:list", kwargs={"month": "1"})
    content = client_logged.get(url).content.decode("utf-8")

    assert read(content) == expected_of(expense)


def _markup(html):
    """`html` with each run of whitespace one space, none beside a tag's brackets."""
    return re.sub(r"\s+", " ", re.sub(r"\s*([<>])\s*", r"\1", html)).strip()


# the list writes its first and last cells by hand (permitted-deviations.md, One obvious
# way)
@pytest.mark.parametrize(
    "exception, cell_class",
    [(False, "text-left main__date"), (True, "text-left main__date exception")],
    ids=["plain", "exception"],
)
def test_a_listed_expense_draws_its_acts_cells_as_the_components_would(
    client_logged, main_user, exception, cell_class
):
    select_year(main_user, 1999)
    expense = ExpenseFactory(date=date(1999, 1, 3), exception=exception)

    url = reverse("expenses:list", kwargs={"month": "1"})
    content = client_logged.get(url).content.decode("utf-8")

    row = re.search(r"<tbody>(.*?)</tr>", content, re.S)[1]
    lead = render_cotton(
        '<c-lead-cell :url="url" :class="cell_class">1999-01-03</c-lead-cell>',
        url=reverse("expenses:update", kwargs={"pk": expense.pk}),
        cell_class=cell_class,
    )
    bin_ = render_cotton(
        '<c-bin-cell :url="url" />',
        url=reverse("expenses:delete", kwargs={"pk": expense.pk}),
    )
    assert (_markup(first_cell(row)), _markup(last_cell(row))) == (
        _markup(lead),
        _markup(bin_),
    )


TABLE_HOOKS = ("expenses-table", *PAPER_TABLE_HOOKS)


@pytest.mark.parametrize(
    ("url", "hooks"),
    [
        (reverse_lazy("expenses:list", kwargs={"month": 1}), TABLE_HOOKS),
        (reverse_lazy("expenses:tab_types"), PAPER_TABLE_HOOKS),
    ],
    ids=["list", "types"],
)
def test_each_list_draws_its_table_shell(client_logged, main_user, url, hooks):
    select_year(main_user, 1999)
    ExpenseFactory(date=date(1999, 1, 1))

    actual = client_logged.get(url).content.decode("utf-8")

    assert [shell for shell, _ in table_shells(*TABLE_HOOKS)(actual)] == [hooks]
