import json
import re
from contextlib import contextmanager
from datetime import date
from html import unescape

import pytest
import time_machine

from ....accounts.tests.factories import AccountFactory
from ....core.tests.utils import hook
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ..helper import NOTICE, quiet_syncs, span_items, span_line

# the Tab reads no balance
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]

# the running year 2000: the first record's 1999 and 2000 are the Span's years
TODAY = "2000-06-01"


@pytest.fixture(autouse=True)
def _today():
    with time_machine.travel(TODAY):
        yield


URL = "/summary/expenses/5/"
RESULTS = {"HX-Request": "true", "HX-Target": "div#expense-results"}
NOTHING_TICKED = "Reikia pasirinkti bent vieną kategoriją."
NO_RECORDS = "Įrašų nėra"
RELOAD = r'<div hx-get="([^"]*)" hx-target="#tab_content"'
SPANS = (("5 metai", "5"), ("10 metų", "10"), ("Visi metai", "all"))
PICKER_FORM = re.compile(r'<form id="expense-picker"[^>]*>(.*?)</form>', re.S)
PICKED = re.compile(
    r'<input type="checkbox" name="types" value="([^"]*)" id="([^"]*)"[^>]*?'
    r"( checked)?>"
    r'\s*<span data-title="[^"]*">([^<]*)</span>'
)


def _spent(type_title, name_title, price, year=1999):
    """An expense of `price` under the type and its name, made if new."""
    expense_type = ExpenseTypeFactory(title=type_title)
    name = ExpenseNameFactory(title=name_title, parent=expense_type)
    ExpenseFactory(
        date=date(year, 1, 1), expense_type=expense_type, expense_name=name, price=price
    )
    return expense_type, name


def _get(client, query="", headers=None):
    return client.get(f"{URL}{query}", headers=headers or {}).content.decode()


def _columns(content):
    """The table's head: its chosen items between *Metai* and *Viso*."""
    heads = re.findall(r"<thead\b[^>]*>(.*?)</thead>", content, re.S)
    return [re.findall(r"<th\b[^>]*>([^<]*)</th>", head)[1:-1] for head in heads]


def _drawn(content):
    """The table's columns, the notices, the picker's buttons."""
    return (
        _columns(content),
        re.findall(NOTICE, content),
        re.findall(r"<button\b[^>]*>", "".join(PICKER_FORM.findall(content))),
    )


def _seven_types(second_user):
    """Five types' totals apart, then a tie at the sixth (Q14, Q21)."""
    for title, price in (
        ("Žuvis", 700),
        ("Mėsa", 600),
        ("Duona", 500),
        ("Pienas", 400),
        ("Kava", 300),
        ("Batai", 200),
        ("Arbata", 200),
    ):
        _spent(title, "Kita", price)


def _three_types_one_at_nothing(second_user):
    _spent("Duona", "Kita", 300)
    _spent("Kava", "Kita", 100)
    ExpenseTypeFactory(title="Arbata")


def _another_users_bigger(second_user):
    _spent("Kava", "Kita", 100)
    theirs = ExpenseTypeFactory(title="Arbata", journal=second_user.journal)
    ExpenseFactory(
        expense_type=theirs,
        expense_name=ExpenseNameFactory(title="Jų", parent=theirs),
        account=AccountFactory(title="Jų sąskaita", journal=second_user.journal),
        price=900,
    )


def _only_a_type_at_nothing(second_user):
    ExpenseTypeFactory(title="Arbata")


def _a_type_at_one_cent(second_user):
    _spent("Kava", "Kita", 1)


# Q3, Q20: with no `types` the Tab opens on the user's six biggest types by all-years
# total, a tie by the Lithuanian key; drawn in the picker's order (Q37)
@pytest.mark.parametrize(
    "seed, expected",
    [
        pytest.param(
            _seven_types,
            ([["Arbata", "Duona", "Kava", "Mėsa", "Pienas", "Žuvis"]], [], []),
            id="seven_types",
        ),
        pytest.param(
            _three_types_one_at_nothing,
            ([["Duona", "Kava"]], [], []),
            id="three_types_one_at_nothing",
        ),
        pytest.param(_another_users_bigger, ([["Kava"]], [], []), id="two_users"),
        pytest.param(
            _only_a_type_at_nothing, ([], [NOTHING_TICKED], []), id="none_above_nothing"
        ),
        pytest.param(_a_type_at_one_cent, ([["Kava"]], [], []), id="one_cent"),
    ],
)
def test_a_tab_opened_with_no_types_draws_the_six_biggest(
    client_logged, second_user, seed, expected
):
    seed(second_user)

    assert _drawn(_get(client_logged)) == expected


def _chosen_items(second_user):
    """Two of the user's types, each with a name, and another user's type and name."""
    coffee, beans = _spent("Kava", "Pupelės", 300)
    bread, loaf = _spent("Duona", "Batonas", 200)
    theirs = ExpenseTypeFactory(title="Jų", journal=second_user.journal)
    their_name = ExpenseNameFactory(title="Jų vardas", parent=theirs)
    return {
        "coffee": coffee.pk,
        "beans": f"{coffee.pk}:{beans.pk}",
        "loaf_under_coffee": f"{coffee.pk}:{loaf.pk}",
        "theirs": theirs.pk,
        "their_name": f"{theirs.pk}:{their_name.pk}",
    }


def _types(*values):
    return "?" + "&".join(f"types={value}" for value in values)


def _two_names_of_one_title():
    home, home_other = _spent("Būstas", "Kita", 100)
    food, food_other = _spent("Maistas", "Kita", 200)
    return _types(f"{home.pk}:{home_other.pk}", f"{food.pk}:{food_other.pk}")


# Q3: a chosen value is one column, drawn once; one the picker does not list is
# dropped; `types=` alone is nothing ticked; no button submits the picker (A12)
@pytest.mark.parametrize(
    "query, expected, notices",
    [
        pytest.param(lambda ids: _types(ids["coffee"]), [["Kava"]], [], id="type"),
        pytest.param(
            lambda ids: _types(ids["beans"]), [["Kava / Pupelės"]], [], id="name"
        ),
        pytest.param(lambda ids: "?types=", [], [NOTHING_TICKED], id="empty"),
        pytest.param(
            lambda ids: _types(
                "abc",
                f"{ids['coffee']}:",
                f":{ids['coffee']}",
                f"%20{ids['coffee']}",
                ids["loaf_under_coffee"],
                "999999",
                ids["beans"],
            ),
            [["Kava / Pupelės"]],
            [],
            id="junk_beside_a_good_one",
        ),
        pytest.param(
            lambda ids: _types(ids["theirs"], ids["their_name"], ids["coffee"]),
            [["Kava"]],
            [],
            id="another_users",
        ),
        pytest.param(
            lambda ids: _types(ids["coffee"], ids["coffee"]),
            [["Kava"]],
            [],
            id="duplicate",
        ),
        # Q27: two names of one title under two types, each titled with its type
        pytest.param(
            lambda ids: _two_names_of_one_title(),
            [["Būstas / Kita", "Maistas / Kita"]],
            [],
            id="two_names_of_one_title",
        ),
    ],
)
def test_a_chosen_value_draws_its_column_once_if_the_picker_lists_it(
    client_logged, second_user, query, expected, notices
):
    ids = _chosen_items(second_user)

    assert _drawn(_get(client_logged, query(ids))) == (expected, notices, [])


# Q37: columns, and the chips, follow the picker's order, not the order ticked
def test_the_chosen_items_follow_the_pickers_order(client_logged):
    coffee, _ = _spent("Kava", "Kita", 300)
    bread, _ = _spent("Duona", "Kita", 200)
    content = _get(client_logged, _types(coffee.pk, bread.pk))

    assert (_columns(content), [label for _, label in _chips(content)]) == (
        [["Duona", "Kava"]],
        ["Duona", "Kava"],
    )


def _a_type_with_nothing():
    return _types(ExpenseTypeFactory(title="Arbata").pk)


def _a_type_with_nothing_beside_one_spent():
    _spent("Kava", "Kita", 300)
    return _a_type_with_nothing()


def _rows_before_the_span():
    coffee, _ = _spent("Kava", "Kita", 300, year=1990)
    return _types(coffee.pk)


def _rows_before_and_in_the_span():
    coffee, _ = _spent("Kava", "Kita", 300, year=1990)
    _spent("Kava", "Kita", 200)
    return _types(coffee.pk)


def _a_name_with_nothing_beside_one_spent():
    coffee, _ = _spent("Kava", "Kita", 300)
    ground = ExpenseNameFactory(title="Malta", parent=coffee)
    return _types(f"{coffee.pk}:{ground.pk}")


NOT_DRAWN = ([], [NO_RECORDS], [])


# C13: a choice with no rows in the Span's years draws the skin's notice and no
# table, whatever the user's other items spent
@pytest.mark.parametrize(
    "seed, expected",
    [
        pytest.param(_a_type_with_nothing, NOT_DRAWN, id="type"),
        pytest.param(
            _a_type_with_nothing_beside_one_spent, NOT_DRAWN, id="type_beside_one_spent"
        ),
        pytest.param(
            _a_name_with_nothing_beside_one_spent, NOT_DRAWN, id="name_beside_one_spent"
        ),
        # Q08.9: rows, all before the Span's years; then one inside them too
        pytest.param(_rows_before_the_span, NOT_DRAWN, id="rows_before_the_span"),
        pytest.param(
            _rows_before_and_in_the_span,
            ([["Kava"]], [], []),
            id="rows_before_and_in_the_span",
        ),
    ],
)
def test_a_choice_draws_no_records_without_rows_in_the_spans_years(
    client_logged, seed, expected
):
    assert _drawn(_get(client_logged, seed())) == expected


def _picker(content):
    """Each checkbox of the picker form: its value, its label, whether ticked."""
    return [
        (value, label, bool(checked))
        for value, _, checked, label in PICKED.findall(
            "".join(PICKER_FORM.findall(content))
        )
    ]


def _totals(content):
    return re.findall(
        rf'<span data-title="([^"]*)">[^<]*</span>\s*<span {hook("picker__total")}>'
        r"([^<]*)</span>",
        content,
    )


# the Panel titles: each Small chart's item as ticked, then the table's
LABELS = (
    ["Rūšys"],
    ["Ieškoti rūšies"] * 2,
    ["Agurkai / ėriukas", "čiulpinukai", "Išlaidos pagal metus"],
)


def _labels(content):
    """The picker's head, its search's placeholder and name, the Panels' titles."""
    search = re.findall(
        r'<input type="search" id="expense-picker-search"[^>]*'
        r'placeholder="([^"]*)" aria-label="([^"]*)"',
        content,
    )
    return (
        re.findall(rf"<summary {hook('picker__head')}>([^<]*?)\s*<", content),
        [label for pair in search for label in pair],
        re.findall(rf"<h2 {hook('panel__title')}[^>]*>([^<]*)<", content),
    )


@pytest.fixture(name="picker_tab", scope="module")
def fixture_picker_tab(django_db_setup, draw_once):
    """The Tab with a name and a type of nothing chosen, and its items' values."""
    with (
        time_machine.travel(TODAY),
        draw_once(date(1999, 1, 1)) as (_, client),
    ):
        with quiet_syncs():
            cucumbers = ExpenseTypeFactory(title="Agurkai")
            lamb = ExpenseNameFactory(title="ėriukas", parent=cucumbers)
            beans = ExpenseNameFactory(title="Fasolė", parent=cucumbers)
            ExpenseFactory(expense_type=cucumbers, expense_name=lamb, price=123_456)
            lollipops = ExpenseTypeFactory(title="čiulpinukai")
            bread = ExpenseTypeFactory(title="Duona")
        ids = {
            "cucumbers": str(cucumbers.pk),
            "names": [f"{cucumbers.pk}:{lamb.pk}", f"{cucumbers.pk}:{beans.pk}"],
            "chosen": str(lollipops.pk),
            "duona": str(bread.pk),
        }
        return _get(client, _types(ids["names"][0], lollipops.pk)), ids


# A6: every type with its total and its names under it, by the Lithuanian key, the
# chosen ones ticked
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            _picker,
            lambda ids: [
                (ids["cucumbers"], "Agurkai", False),
                (ids["names"][0], "ėriukas", True),
                (ids["names"][1], "Fasolė", False),
                (ids["chosen"], "čiulpinukai", True),
                (ids["duona"], "Duona", False),
            ],
            id="rows",
        ),
        pytest.param(
            _totals,
            lambda ids: [
                ("Agurkai", "1.235"),
                ("čiulpinukai", "–"),
                ("Duona", "–"),
            ],
            id="totals",
        ),
        # C17: each label in its Lithuanian
        pytest.param(_labels, lambda ids: LABELS, id="labels"),
        # the count and the Tab row in place: only a tick's answer lifts them out
        pytest.param(
            lambda content: re.findall(
                r'<(?:span|div) id="(picker-count|summary-spans)"[^>]*?'
                r'( hx-swap-oob="true")?>',
                content,
            ),
            lambda ids: [("summary-spans", ""), ("picker-count", "")],
            id="in_place",
        ),
    ],
)
@pytest.mark.no_main_user
def test_the_picker_lists_each_type_its_total_and_its_names(picker_tab, read, expected):
    content, ids = picker_tab

    assert read(content) == expected(ids)


def _chips(content):
    """Each chip: the value of the checkbox it labels, its label."""
    boxes = {box_id: value for value, box_id, _, _ in PICKED.findall(content)}
    return [
        (boxes.get(box_id, ""), label)
        for box_id, label in re.findall(
            rf'<label {hook("chip")} for="([^"]+)">([^<]*?)\s*'
            rf'<span {hook("chip__x")} aria-hidden="true">×</span></label>',
            content,
        )
    ]


# A11: a chip is the label of its own checkbox, read as (value, label) pairs, so its ×
# unticks that box
def test_each_chip_labels_its_own_checkbox(client_logged):
    coffee, beans = _spent("Kava", "Pupelės", 300)
    ground = ExpenseNameFactory(title="Malta", parent=coffee)
    bread, _ = _spent("Duona", "Kita", 200)
    beans_value = f"{coffee.pk}:{beans.pk}"
    ground_value = f"{coffee.pk}:{ground.pk}"
    content = _get(client_logged, _types(beans_value, ground_value, bread.pk))

    assert _chips(content) == [
        (str(bread.pk), "Duona"),
        (ground_value, "Kava / Malta"),
        (beans_value, "Kava / Pupelės"),
    ]


def _reload(content):
    return [unescape(url) for url in re.findall(RELOAD, content)]


def _other_tabs(content):
    """The tab row's other Tabs: each label, its url."""
    return [
        (label, url)
        for url, label in re.findall(
            r'role="tab"[^>]*hx-get="([^"]+)"[^>]*>\s*([^<]*?)\s*</button>', content
        )
        if "/expenses/" not in url
    ]


# a selection's query, then its types as the picker keeps them: an unknown one dropped,
# nothing ticked, or the six biggest in the picker's order
SELECTIONS = {
    "kept": ("?types={coffee}&types=abc", "{coffee}"),
    "nothing_ticked": ("?types=", ""),
    "the_six_biggest": ("", "{bread}&types={coffee}"),
}


@contextmanager
def _coffee_and_more_spent(draw_once):
    """For a module-scoped fixture: the client of a user who spent on coffee, then less
    on bread, and the two types' pks by name."""
    with (
        time_machine.travel(TODAY),
        draw_once(date(1999, 1, 1)) as (_, client),
    ):
        with quiet_syncs():
            coffee, _ = _spent("Kava", "Kita", 300)
            bread, _ = _spent("Duona", "Kita", 200)
        yield client, {"coffee": coffee.pk, "bread": bread.pk}


@pytest.fixture(name="selected_tabs", scope="module")
def fixture_selected_tabs(django_db_setup, draw_once):
    """By selection, the Tab at 10 years and the query of the selection as kept."""
    with _coffee_and_more_spent(draw_once) as (client, pks):
        return {
            name: (
                client.get(
                    f"/summary/expenses/10/{asked.format(**pks)}"
                ).content.decode(),
                "?types=" + kept.format(**pks),
            )
            for name, (asked, kept) in SELECTIONS.items()
        }


# A7: the Span items and the reload listener carry the open selection, as the picker
# kept it; the tab row's other Tabs and the picker's own form do not
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            span_line,
            lambda query: [
                (label, f"/summary/expenses/{span}/{query}", span == "10")
                for label, span in SPANS
            ],
            id="spans",
        ),
        pytest.param(
            _reload, lambda query: [f"/summary/expenses/10/{query}"], id="reload"
        ),
        pytest.param(
            _other_tabs,
            lambda query: [
                ("Pajamos ir išlaidos", "/summary/balance/10/"),
                ("Pajamos ir taupymas", "/summary/saved/10/"),
                ("Taupymas", "/summary/funds/10/"),
            ],
            id="other_tabs",
        ),
        # the form sends its own ticks: it asks the bare Tab
        pytest.param(
            lambda content: re.findall(
                r'<form id="expense-picker"[^>]*hx-get="([^"]*)"', content
            ),
            lambda query: ["/summary/expenses/10/"],
            id="picker",
        ),
    ],
)
@pytest.mark.parametrize("selection", SELECTIONS)
@pytest.mark.no_main_user
def test_only_the_span_links_and_the_reload_carry_the_selection(
    selected_tabs, read, expected, selection
):
    content, query = selected_tabs[selection]

    assert read(content) == expected(query)


@pytest.fixture(name="ticked_answer", scope="module")
def fixture_ticked_answer(django_db_setup, draw_once):
    """The answer to a tick of coffee, and coffee's pk."""
    with _coffee_and_more_spent(draw_once) as (client, pks):
        url = f"{URL}?types=&types={pks['coffee']}"
        return client.get(url, headers=RESULTS), pks["coffee"]


# a tick swaps the results alone: the chips and the table, the count, the reload and
# the Span items out of band, and the URL it pushes is the selection as kept
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda response: _picker(response.content.decode()),
            lambda coffee: [],
            id="no_picker",
        ),
        pytest.param(
            lambda response: 'id="expense-results"' in response.content.decode(),
            lambda coffee: False,
            id="no_target",
        ),
        pytest.param(
            lambda response: re.findall(
                rf'<span id="picker-count" {hook("picker__count")} '
                r'hx-swap-oob="true">([^<]*)</span>',
                response.content.decode(),
            ),
            lambda coffee: ["(1)"],
            id="count",
        ),
        pytest.param(
            lambda response: re.findall(
                r'<div hx-swap-oob="outerHTML strip:true target:#tab-reload">\s*'
                + RELOAD
                + r'[^>]* data-tab="([^"]*)"></div>',
                response.content.decode(),
            ),
            lambda coffee: [(f"/summary/expenses/5/?types={coffee}", "expenses")],
            id="reload",
        ),
        pytest.param(
            lambda response: response.headers.get("HX-Push-Url", ""),
            lambda coffee: f"/summary/expenses/5/?types={coffee}",
            id="pushed",
        ),
        # A7: the Span items, out of band, redrawn with the new selection
        pytest.param(
            lambda response: span_items(
                "".join(
                    re.findall(
                        r'<div id="summary-spans"[^>]*\shx-swap-oob="true">.*?</div>',
                        response.content.decode(),
                        re.S,
                    )
                )
            ),
            lambda coffee: [
                (label, f"/summary/expenses/{span}/?types={coffee}", span == "5")
                for label, span in SPANS
            ],
            id="spans",
        ),
        # the Tabs stay: their scroll and their open Tab are not drawn again
        pytest.param(
            lambda response: re.findall(
                r'<div id="(summary-subnav|summary-spans)"[^>]*\shx-swap-oob="true"',
                response.content.decode(),
            ),
            lambda coffee: ["summary-spans"],
            id="span_alone",
        ),
        # the address pushed is the whole page's too: Back must not draw this answer
        pytest.param(
            lambda response: "HX-Request" in response.headers["Vary"].split(", "),
            lambda coffee: True,
            id="varies",
        ),
    ],
)
@pytest.mark.no_main_user
def test_a_tick_swaps_the_results_alone(ticked_answer, read, expected):
    response, coffee = ticked_answer

    assert read(response) == expected(coffee)


def _table_rows(content):
    """Each body and total row: its first cell, then each figure cell's state and
    text."""
    return [
        (
            first,
            [
                (state, text.strip())
                for state, text in re.findall(
                    r'<td\b[^>]*data-cell="(\w*)"[^>]*>([^<]*)</td>', cells
                )
            ],
        )
        for first, cells in re.findall(
            r"<tr\b[^>]*>\s*<td>([^<]*)</td>(.*?)</tr>", content, re.S
        )
    ]


def _coffee_and_bread():
    coffee, _ = _spent("Kava", "Kita", 123_456, year=1999)
    bread, _ = _spent("Duona", "Kita", 200, year=2000)
    return _types(coffee.pk, bread.pk)


def _coffee_last_year():
    coffee, _ = _spent("Kava", "Kita", 300, year=1999)
    return _types(coffee.pk)


# Q36: the table's money as the skin's money cell prints it; Q37: a year with nothing
# of an item an empty cell; Viso the last column and the last row
@pytest.mark.parametrize(
    "today, seed, expected",
    [
        pytest.param(
            TODAY,
            _coffee_and_bread,
            [
                ("2000", [("", "2,00"), ("empty", ""), ("", "2,00")]),
                ("1999", [("empty", ""), ("", "1.234,56"), ("", "1.234,56")]),
                ("Viso", [("", "2,00"), ("", "1.234,56"), ("", "1.236,56")]),
            ],
            id="newest_first_and_viso",
        ),
        # the running year is a row from its first day, empty before its first expense
        pytest.param(
            "2000-01-10",
            _coffee_last_year,
            [
                ("2000", [("empty", ""), ("empty", "")]),
                ("1999", [("", "3,00"), ("", "3,00")]),
                ("Viso", [("", "3,00"), ("", "3,00")]),
            ],
            id="running_year_from_its_first_day",
        ),
    ],
)
def test_the_table_draws_each_year_newest_first_and_viso(
    client_logged, today, seed, expected
):
    with time_machine.travel(today):
        assert _table_rows(_get(client_logged, seed())) == expected


def _small_charts(content):
    """Each Small chart's Panel title and the item its total and container name, then
    the one script of their series, totals and y top."""
    data = re.findall(
        r'<script id="chart-small-data" type="application/json">(.*?)</script>',
        content,
    )
    return (
        re.findall(
            rf"<h2 {hook('panel__title')}>([^<]*)<span\b[^>]*"
            r'\bid="chart-small-([\w-]+)-total"[^>]*></span></h2>\s*'
            r'<div id="chart-small-\2-container"></div>',
            content,
        ),
        [json.loads(each) for each in data],
    )


def _bread_a_coffee_name_and_tea():
    """Bread and a coffee name spent in the Span, tea nothing."""
    coffee, beans = _spent("Kava", "Pupelės", 30_000, year=1999)
    bread, _ = _spent("Duona", "Kita", 20_000, year=2000)
    return bread.pk, f"{coffee.pk}:{beans.pk}", ExpenseTypeFactory(title="Arbata").pk


def _spent_nothing(tea):
    """Tea's one expense in the Span, of 0."""
    tea_type = ExpenseTypeFactory(title="Arbata")
    ExpenseFactory(
        date=date(2000, 1, 1),
        expense_type=tea_type,
        expense_name=ExpenseNameFactory(parent=tea_type),
        price=0,
    )
    return _types(tea)


def _small_chart(item, series, spent, total):
    """A chart's script data; a year prints its figure when it spent (C9)."""
    return {
        "id": item.replace(":", "-"),
        "series": series,
        "spent": spent,
        "total": total,
    }


# A1, Q37: a Small chart per chosen item in the picker's order, a flat one of total 0
# for nothing spent; one script of their series, oldest first, totals and one y top
@pytest.mark.parametrize(
    "query, expected",
    [
        pytest.param(
            lambda bread, beans, tea: _types(beans, bread, tea),
            lambda bread, beans, tea: (
                [
                    ("Arbata", str(tea)),
                    ("Duona", str(bread)),
                    ("Kava / Pupelės", beans.replace(":", "-")),
                ],
                [
                    {
                        "years": [1999, 2000],
                        "y_max": 30_000,
                        "charts": [
                            _small_chart(str(tea), [0, 0], [False, False], 0),
                            _small_chart(
                                str(bread), [0, 20_000], [False, True], 20_000
                            ),
                            _small_chart(beans, [30_000, 0], [True, False], 30_000),
                        ],
                    }
                ],
            ),
            id="a_type_a_name_and_nothing_spent",
        ),
        # A3b: an expense of 0 alone sets no y top, Highcharts' null (Avoid None 5)
        pytest.param(
            lambda bread, beans, tea: _spent_nothing(tea),
            lambda bread, beans, tea: (
                [("Arbata", str(tea))],
                [
                    {
                        "years": [1999, 2000],
                        "y_max": None,
                        "charts": [_small_chart(str(tea), [0, 0], [False, False], 0)],
                    }
                ],
            ),
            id="an_expense_of_0",
        ),
        pytest.param(
            lambda bread, beans, tea: _types(_spent("Arbata", "Kita", 1)[0].pk),
            lambda bread, beans, tea: (
                [("Arbata", str(tea))],
                [
                    {
                        "years": [1999, 2000],
                        "y_max": 1,
                        "charts": [_small_chart(str(tea), [1, 0], [True, False], 1)],
                    }
                ],
            ),
            id="one_cent",
        ),
        pytest.param(
            lambda bread, beans, tea: "?types=",
            lambda bread, beans, tea: ([], []),
            id="nothing_ticked",
        ),
        pytest.param(
            lambda bread, beans, tea: _types(
                _spent("Grikiai", "Kita", 300, 1990)[0].pk
            ),
            lambda bread, beans, tea: ([], []),
            id="no_records",
        ),
    ],
)
def test_the_results_draw_a_small_chart_per_chosen_item(client_logged, query, expected):
    items = _bread_a_coffee_name_and_tea()

    assert _small_charts(_get(client_logged, query(*items))) == expected(*items)


# Q20: a user with nothing spent ticks nothing, and the reload asks the bare Tab, so
# the first expense saved opens the six biggest
def test_a_user_with_nothing_spent_reloads_the_bare_tab(client_logged):
    ExpenseTypeFactory(title="Kava")

    assert _reload(_get(client_logged)) == [URL]


def test_the_tab_answers_no_post(client_logged):
    assert client_logged.post(URL).status_code == 405
