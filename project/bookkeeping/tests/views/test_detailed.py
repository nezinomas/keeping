import re
from datetime import date

import factory
import pytest
import time_machine
from django.db.models.signals import post_save
from django.urls import reverse

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import (
    OPEN_TAB,
    PAPER_TABLE_HOOKS,
    SORT_PICK,
    count_queries,
    element,
    flat_figure_cells,
    hook,
    nav_tabs,
    page_headings,
    panel_heads,
    select_year,
    split_class,
    table_shells,
)
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ...tabs import DETAILED_TABS
from ..helper import TAB_CONTENT_SYNC_VALUE, tab_content_requests, tab_reload
from ..signals.helpers import buy

pytestmark = pytest.mark.django_db

HTMX = {"hx-request": "true"}


@pytest.fixture(autouse=True)
def _the_year(main_user):
    # the selected year: the seeds below are dated 1999, unless a test selects its own
    select_year(main_user, 1999)


PANEL = element("section", "panel", "panel--table")
FIGURE_CELL = rf"<td {hook('main__figure')}"


def _expense(name, price, expense_type, month=1):
    ExpenseFactory(
        date=date(1999, month, 1),
        price=price,
        expense_type=expense_type,
        expense_name=ExpenseNameFactory(title=name, parent=expense_type),
    )


def _income(i):
    IncomeFactory(income_type=IncomeTypeFactory(title=f"Type {i}"))


def _saving(i):
    SavingFactory(saving_type=SavingTypeFactory(title=f"Type {i}"))


def _expense_of_type(i):
    _expense(f"Name {i}", 1, expense_type=ExpenseTypeFactory(title=f"Type {i}"))


ADD_ROW = {"incomes": _income, "savings": _saving, "expenses": _expense_of_type}


TITLE_COLUMN = r"<tr>\s*<th>\s*<button [^>]*>{title}</button>"
ROW_TITLE = "<td>{title}</td>"


# what a Detailed Panel holds, in the order it holds them
PANEL_PARTS = {
    "panel": r'id="detailed-maistas">',
    # its sorts push an address, and the last one pressed on it wins
    "target": (
        rf'<div {hook("sorted-table")} id="detailed-maistas-table"'
        r' hx-push-url:inherited="true"'
        r' hx-sync:inherited="#detailed-maistas-table:replace">'
    ),
    "control": rf"<div {hook('sort-control')}",
    "box": rf"<div {hook('month-table')}>",
    "table": element("table", "main", "striped", "hover") + r"[^>]*>\s*<thead>",
}


def _sequence(content, parts):
    """The names of `parts` in the order the content holds them."""
    found = "|".join(f"(?P<{name}>{pattern})" for name, pattern in parts.items())
    return [match.lastgroup for match in re.finditer(found, content)]


DETAILED_TABS_ROW = [(f"tab-{tab.name}", "get", True) for tab in DETAILED_TABS]
# the table's sort control (its picks, this month's among them, and its month list),
# then its headers
INCOMES_SORTS = [
    (f"detailed-income-table-{control}", "get", True)
    for control in (
        "pick-title",
        "pick-total_col",
        "pick-3",
        "months",
        "sort-title",
        *(f"sort-{month}" for month in range(1, 13)),
        "sort-total_col",
    )
]


# a clicked GET into the Tab content replaces the one in flight, so the last click is
# drawn
@pytest.mark.parametrize(
    "headers, requests",
    [
        pytest.param(
            {},
            [*DETAILED_TABS_ROW, tab_reload("/detailed/incomes/"), *INCOMES_SORTS],
            id="page",
        ),
        pytest.param(
            HTMX, [tab_reload("/detailed/incomes/"), *INCOMES_SORTS], id="fragment"
        ),
    ],
)
@time_machine.travel("1999-03-15")
def test_each_get_into_the_tab_content_replaces_the_one_in_flight(
    client_logged, headers, requests
):
    # in the user's year, so the table and its sorts are drawn
    _one_income()

    response = client_logged.get("/detailed/incomes/", headers=headers)

    assert tab_content_requests(response.content.decode()) == requests


def _name_of_food(i):
    _expense(f"Name {i}", 1, expense_type=ExpenseTypeFactory(title="Maistas"))


@pytest.mark.parametrize(
    "url, add_row",
    [
        *(
            pytest.param(tab.url, ADD_ROW[tab.name], id=tab.name)
            for tab in DETAILED_TABS
        ),
        # the table a sort swaps in
        pytest.param("/detailed/expenses/maistas/", _name_of_food, id="sorted_table"),
    ],
)
def test_view_detailed_query_count_does_not_grow(client_logged, url, add_row):
    def queries():
        return count_queries(lambda: client_logged.get(url))

    with factory.django.mute_signals(post_save):
        for i in range(2):
            add_row(i)
        two = queries()

        for i in range(2, 6):
            add_row(i)
        six = queries()

    assert two == six


@pytest.mark.parametrize(
    "url_name, tab, title, rows, panels",
    [
        pytest.param(
            "bookkeeping:detailed",
            "incomes",
            "Pajamos",
            ["Alga"],
            [],
            id="opens",
        ),
        pytest.param(
            "bookkeeping:detailed_savings",
            "savings",
            "Taupymas",
            ["Fondas A"],
            [],
            id="savings",
        ),
        pytest.param(
            "bookkeeping:detailed_expenses",
            "expenses",
            "Maistas",
            ["Alpha"],
            [("Maistas", "100% metų sumos")],
            id="expenses",
        ),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_tab_is_open_and_holds_only_its_own_table(
    client_logged, url_name, tab, title, rows, panels
):
    IncomeFactory(income_type=IncomeTypeFactory(title="Alga"))
    SavingFactory(saving_type=SavingTypeFactory(title="Fondas A"))
    _expense("Alpha", 1, ExpenseTypeFactory(title="Maistas"))

    content = client_logged.get(reverse(url_name)).content.decode()

    assert (
        OPEN_TAB.findall(content),
        re.findall(r"x-data=\"\{ tab: '(\w+)' \}\"", content),
        re.findall(TITLE_COLUMN.format(title="([^<]*)"), content),
        re.findall(ROW_TITLE.format(title="([^<]*)"), content),
        panel_heads(content),
        content.count("<table"),
    ) == ([tab], [tab], [title], [*rows, "Viso"], panels, 1)


# the page heads itself once by its name, and each Tab carries its label and loads its
# own URL
def test_view_detailed_page_names_itself_and_each_tabs_url(client_logged):
    content = client_logged.get("/detailed/").content.decode()

    assert (
        page_headings(content),
        nav_tabs(content),
    ) == (
        [(("visually-hidden",), "Detali")],
        [
            ("incomes", "/detailed/incomes/", "Pajamos"),
            ("savings", "/detailed/savings/", "Taupymas"),
            ("expenses", "/detailed/expenses/", "Išlaidos"),
        ],
    )


@factory.django.mute_signals(post_save)
def test_view_detailed_table_frames_its_rows_by_title_and_total(client_logged):
    IncomeFactory()

    content = client_logged.get("/detailed/incomes/").content.decode()

    total_cells = element("td", "main__figure", "month-table__total")
    assert (
        bool(
            re.search(
                rf"<div {hook('month-table')}>\s*" + element("table", "main"), content
            )
        ),
        re.findall(TITLE_COLUMN.format(title="([^<]*)"), content),
        re.findall(
            rf"<th {hook('month-table__total')} aria-sort=\"descending\">\s*"
            r"<button [^>]*>([^<]*)</button>",
            content,
        ),
        re.findall(
            rf"<tfoot>\s*<tr {hook('main__total')}>\s*<td>([^<]*)</td>", content
        ),
        len(re.findall(total_cells, content)),
    ) == (True, ["Pajamos"], ["Viso"], ["Viso"], 2)


def _two_incomes():
    january = date(1999, 1, 1)
    IncomeFactory(date=january, price=110, income_type=IncomeTypeFactory(title="Aaa"))
    IncomeFactory(date=january, price=225, income_type=IncomeTypeFactory(title="Bbb"))


def _two_expenses_of_one_type():
    food = ExpenseTypeFactory(title="Maistas")
    _expense("Aaa", 110, food)
    _expense("Bbb", 225, food)


# Išlaidos draws a Panel per type, each with its own total row
@pytest.mark.parametrize(
    "url, add_rows",
    [
        pytest.param("/detailed/incomes/", _two_incomes, id="incomes"),
        pytest.param("/detailed/expenses/", _two_expenses_of_one_type, id="expenses"),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_total_row_sums_its_rows(client_logged, url, add_rows):
    add_rows()

    content = flat_figure_cells(client_logged.get(url).content.decode())

    total_row = re.search(r"<tfoot>(.*?)</tfoot>", content, re.S).group(1)
    figures = re.findall(rf"{FIGURE_CELL}[^>]*>\s*(\S+)\s*</td>", total_row)
    # January's two rows, eleven empty months, the year's total
    assert figures == ["3,35", *[NOTHING] * 11, "3,35"]


@factory.django.mute_signals(post_save)
def test_view_detailed_one_income_leaves_its_other_months_empty(client_logged):
    _one_income()

    content = flat_figure_cells(
        client_logged.get("/detailed/incomes/").content.decode()
    )

    # eleven empty months in its row and in the total row, each the empty mark
    assert (
        len(re.findall(rf'{FIGURE_CELL} data-cell="empty">{NOTHING}</td>', content))
        == 22
    )


def test_view_detailed_heads_the_months_with_the_quarter_band(client_logged):
    IncomeFactory()

    content = client_logged.get(
        reverse("bookkeeping:detailed_incomes")
    ).content.decode()

    head = content.split("<thead")[1].split("</thead>")[0]
    band, months = re.findall(r"<tr[^>]*>(.*?)</tr>", head, re.S)
    quarter = (("month-table__quarter",), ' colspan="3"')
    assert re.findall(r"<button [^>]*>(.*?)</button>", months) == [
        "Pajamos", "Saus.", "Vas.", "Kov.", "Bal.", "Geg.", "Birž.",
        "Liep.", "Rugp.", "Rugs.", "Spal.", "Lapkr.", "Gruod.", "Viso",
    ]  # fmt: skip
    cells = re.findall(r"<th([^>]*)>(.*?)</th>", band)
    assert [
        (split_class(attrs, "month-table__quarter"), text) for attrs, text in cells
    ] == [
        (((), ""), ""),
        (quarter, "I ketv."),
        (quarter, "II ketv."),
        (quarter, "III ketv."),
        (quarter, "IV ketv."),
        (((), ""), ""),
    ]


@pytest.mark.parametrize(
    "url_name",
    [
        pytest.param("bookkeeping:detailed", id="incomes"),
        pytest.param("bookkeeping:detailed_expenses", id="expenses"),
    ],
)
def test_view_detailed_tab_without_rows_shows_the_alert(client_logged, url_name):
    ExpenseTypeFactory()

    content = client_logged.get(reverse(url_name)).content.decode("utf-8")

    assert (
        bool(re.search(rf"<div {hook('alert')}>\s*1999 metais įrašų nėra\.", content)),
        "<table" in content,
        bool(re.search(element("section", "panel"), content)),
    ) == (True, False, False)


SORT_KEYS = ["title", *map(str, range(1, 13)), "total_col"]
# (url, target, header id prefix, the headers' own hx-sync) of the incomes Tab's sorts
INCOMES_TAB = (
    "/detailed/incomes/",
    "#tab_content",
    "detailed-income-table",
    TAB_CONTENT_SYNC_VALUE,
)
# a Panel's header swaps only its Panel, whose own queue it takes from around it
FOOD_TABLE = (
    "/detailed/expenses/maistas/",
    "#detailed-maistas-table",
    "detailed-maistas-table",
    "",
)


def _one_income():
    IncomeFactory(date=date(1999, 1, 1))


def _one_saving():
    buy(SavingTypeFactory(), 1, when=date(1999, 1, 1))


def _food():
    _expense("Alpha", 1, ExpenseTypeFactory(title="Maistas"))


# (its th's aria-sort, id, url, target, hx-sync) of each sort header
SORT_HEADER = re.compile(
    r'<th[^>]*?(?: aria-sort="([^"]*)")?>\s*'
    rf'<button type="button" {hook("sort-th")} id="([^"]*)"[^>]*? hx-get="([^"]*)"'
    r' hx-target="([^"]*)"(?: hx-sync="([^"]*)")?>'
)


# every header sorts its own table (on Išlaidos, its Panel's); the shown order's
# alone states it: the name ascends, every figure descends, and a table opens by Viso
@pytest.mark.parametrize(
    "page, add_row, sorts, order, sorted_key, sorted_as",
    [
        pytest.param(
            "/detailed/incomes/", _one_income, INCOMES_TAB, "title", "title",
            "ascending", id="title",
        ),
        *(
            pytest.param(
                "/detailed/incomes/", _one_income, INCOMES_TAB, key, key,
                "descending", id=key,
            )
            for key in (*map(str, range(1, 13)), "total_col")
        ),
        pytest.param(
            "/detailed/expenses/", _food, FOOD_TABLE, "", "total_col", "descending",
            id="panel_opens_by_total",
        ),
    ],
)  # fmt: skip
@factory.django.mute_signals(post_save)
def test_view_detailed_every_header_sorts_by_its_column(
    client_logged, page, add_row, sorts, order, sorted_key, sorted_as
):
    url, target, prefix, sync = sorts
    add_row()

    content = client_logged.get(page, {"order": order}).content.decode()

    headers = SORT_HEADER.findall(content)
    assert (
        [(href, to, synced) for _, _, href, to, synced in headers],
        [(header_id, sort) for sort, header_id, *_ in headers if sort],
    ) == (
        [(f"{url}?order={key}", target, sync) for key in SORT_KEYS],
        [(f"{prefix}-sort-{sorted_key}", sorted_as)],
    )


TAB_RELOAD = re.compile(r'<div hx-get="([^"]*)"[^>]* id="tab-reload"')
MONTH_LIST_URL = re.compile(
    rf'<select {hook("sort-control__month")}[^>]* hx-get="([^"]*)"'
)


# a save asks for the Tab at the order shown, and each sort still adds one of its own;
# only a Type table, which a sort swaps alone, carries its order in a field
@pytest.mark.parametrize(
    "url, add_row, order, reload, sort_url, fields",
    [
        pytest.param(
            "/detailed/incomes/", _one_income, "3", "?order=3", "/detailed/incomes/", [],
            id="incomes",
        ),
        pytest.param(
            "/detailed/savings/", _one_saving, "title", "?order=title",
            "/detailed/savings/", [],
            id="savings",
        ),
        pytest.param(
            "/detailed/expenses/", _food, "3", "?order=3", "/detailed/expenses/maistas/",
            ["order-maistas"],
            id="expenses",
        ),
    ],
)  # fmt: skip
@factory.django.mute_signals(post_save)
def test_view_detailed_reloads_at_the_order_shown(
    client_logged, url, add_row, order, reload, sort_url, fields
):
    add_row()

    content = client_logged.get(url, {"order": order}).content.decode()

    assert (
        TAB_RELOAD.findall(content),
        [href for _, _, href, *_ in SORT_HEADER.findall(content)],
        MONTH_LIST_URL.findall(content),
        re.findall(r'<input type="hidden" name="(|order-[^"]*)"', content),
    ) == (
        [f"{url}{reload}"],
        [f"{sort_url}?order={key}" for key in SORT_KEYS],
        [sort_url],
        fields,
    )


TABLE_ORDER = re.compile(r'<input type="hidden" name="(order-[^"]*)" value="([^"]*)">')


# each Type table is drawn at its own order and carries it for the save's reload
@pytest.mark.parametrize(
    "url, params, orders",
    [
        pytest.param(
            "/detailed/expenses/",
            {"order-maistas": "title", "order-pre-order-namai": "3"},
            {"maistas": "title", "pre-order-namai": "3"},
            id="each_its_own",
        ),
        pytest.param(
            "/detailed/expenses/",
            {"order-pre-order-namai": "title"},
            {"maistas": "total_col", "pre-order-namai": "title"},
            id="one_never_sorted",
        ),
        pytest.param(
            "/detailed/expenses/",
            {"order-maistas": "nonsense", "order-pre-order-namai": "title"},
            {"maistas": "total_col", "pre-order-namai": "title"},
            id="made_up",
        ),
        pytest.param(
            "/detailed/expenses/",
            {"order": "title", "order-pre-order-namai": "3"},
            {"maistas": "title", "pre-order-namai": "3"},
            id="over_the_tabs_order",
        ),
        pytest.param(
            "/detailed/expenses/maistas/",
            {"order": "3"},
            {"maistas": "3"},
            id="sorted_table",
        ),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_type_tables_keep_their_own_orders(
    client_logged, url, params, orders
):
    # Maistas has the larger total, so its table comes first; the other's slug holds
    # the field's own prefix
    _expense("Alpha", 9, ExpenseTypeFactory(title="Maistas"))
    _expense("Beta", 1, ExpenseTypeFactory(title="Pre-order namai"))

    content = client_logged.get(url, params).content.decode()

    assert (
        [header_id for sort, header_id, *_ in SORT_HEADER.findall(content) if sort],
        TABLE_ORDER.findall(content),
    ) == (
        [f"detailed-{slug}-table-sort-{key}" for slug, key in orders.items()],
        [(f"order-{slug}", key) for slug, key in orders.items()],
    )


# a Tab of one table reads `order` alone, the one its reload keeps
@pytest.mark.parametrize(
    "url, add_row, table",
    [
        pytest.param("/detailed/incomes/", _one_income, "income", id="incomes"),
        pytest.param("/detailed/savings/", _one_saving, "saving", id="savings"),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_a_tab_of_one_table_reads_no_type_tables_order(
    client_logged, url, add_row, table
):
    add_row()

    content = client_logged.get(
        url, {f"order-{table}": "title", "order": "3"}
    ).content.decode()

    assert [
        header_id for sort, header_id, *_ in SORT_HEADER.findall(content) if sort
    ] == [f"detailed-{table}-table-sort-3"]


MONTH_NAMES = {
    "1": "Sausis", "2": "Vasaris", "3": "Kovas", "4": "Balandis", "5": "Gegužė",
    "6": "Birželis", "7": "Liepa", "8": "Rugpjūtis", "9": "Rugsėjis", "10": "Spalis",
    "11": "Lapkritis", "12": "Gruodis",
}  # fmt: skip

MONTH_OPTION = re.compile(r'<option value="(\d+)"( selected)?>([^<]*)</option>')


# each pick's aria-pressed: name, Viso, this month
TOTAL_PRESSED = ("false", "true", "false")
MONTH_PRESSED = ("false", "false", "true")
NONE_PRESSED = ("false", "false", "false")


def _picks(this_month, pressed, sorts=INCOMES_TAB):
    url, target, prefix, _ = sorts
    picks = [("title", "Pavadinimas"), ("total_col", "Viso"), (this_month, "Šis mėnuo")]
    return [
        (
            f"{prefix}-pick-{key}",
            is_pressed,
            f"{url}?order={key}",
            target,
            label,
        )
        for (key, label), is_pressed in zip(picks, pressed, strict=True)
    ]


CONTROL_PARTS = {
    "label": hook("sort-control__label"),
    "pick": hook("sort-control__pick"),
    "list": hook("sort-control__month"),
}


def _months(this_month, chosen):
    return [
        (key, " selected" if key == chosen else "", name)
        for key, name in MONTH_NAMES.items()
        if key != this_month
    ]


# Šis mėnuo is today's month in the year the table shows; Kitas mėnuo lists the other
# eleven
@pytest.mark.parametrize(
    "sorts, today, order, expected",
    [
        pytest.param(
            INCOMES_TAB,
            date(2024, 11, 20),
            "",
            (_picks("11", TOTAL_PRESSED), _months("11", "")),
            id="opens_by_total",
        ),
        pytest.param(
            INCOMES_TAB,
            date(2024, 11, 20),
            "11",
            (_picks("11", MONTH_PRESSED), _months("11", "")),
            id="this_month_pressed",
        ),
        pytest.param(
            INCOMES_TAB,
            date(2024, 3, 5),
            "3",
            (_picks("3", MONTH_PRESSED), _months("3", "")),
            id="this_month_follows_today",
        ),
        pytest.param(
            INCOMES_TAB,
            date(2024, 11, 20),
            "3",
            (_picks("11", NONE_PRESSED), _months("11", "3")),
            id="other_month_chosen",
        ),
        pytest.param(
            FOOD_TABLE,
            date(2024, 3, 5),
            "",
            (_picks("3", TOTAL_PRESSED, FOOD_TABLE), _months("3", "")),
            id="sorted_table_follows_today",
        ),
        # a past year shown: the same calendar month of that year
        pytest.param(
            INCOMES_TAB,
            date(2025, 11, 20),
            "",
            (_picks("11", TOTAL_PRESSED), _months("11", "")),
            id="past_year_takes_the_same_month",
        ),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_sort_control_picks(
    client_logged, main_user, sorts, today, order, expected
):
    select_year(main_user, 2024)
    IncomeFactory(date=date(2024, 1, 15))
    food = ExpenseTypeFactory(title="Maistas")
    ExpenseFactory(
        date=date(2024, 1, 15),
        expense_type=food,
        expense_name=ExpenseNameFactory(parent=food),
    )

    # the travel stays behind the session's date, so the login holds
    with time_machine.travel(today, tick=False):
        content = client_logged.get(sorts[0], {"order": order}).content.decode()

    # the label, the three picks, then the list under its own label
    assert (
        re.findall(rf"<span {hook('sort-control__label')}>([^<]*)</span>", content),
        SORT_PICK.findall(content),
        re.findall(r'<option value="" disabled selected>([^<]*)</option>', content),
        MONTH_OPTION.findall(content),
        _sequence(content, CONTROL_PARTS),
    ) == (
        ["Rūšiuoti:"],
        expected[0],
        ["Kitas mėnuo"],
        expected[1],
        ["label", "pick", "pick", "pick", "list"],
    )


@factory.django.mute_signals(post_save)
def test_view_detailed_expenses_one_panel_per_type(client_logged):
    _expense("Alpha", 1, expense_type=ExpenseTypeFactory(title="Beta"))
    _expense("Omega", 1, expense_type=ExpenseTypeFactory(title="Zeta"))

    content = client_logged.get(
        reverse("bookkeeping:detailed_expenses")
    ).content.decode()

    panels = re.findall(
        PANEL + r'[^>]* id="([^"]*)">\s*' + rf"<h2 {hook('panel__title')}>([^<]*)</h2>",
        content,
    )
    assert (len(re.findall(PANEL, content)), panels) == (
        2,
        [("detailed-beta", "Beta"), ("detailed-zeta", "Zeta")],
    )


@factory.django.mute_signals(post_save)
def test_view_detailed_escapes_expense_name(client_logged):
    ExpenseFactory(expense_name=ExpenseNameFactory(title="A <b>B</b>"))

    url = reverse("bookkeeping:detailed_expenses")
    content = client_logged.get(url).content.decode("utf-8")

    assert ROW_TITLE.format(title="A &lt;b&gt;B&lt;/b&gt;") in content
    assert "<b>B</b>" not in content


# the control sits above the one box that scrolls, both inside what a sort swaps; the
# fragment is the target's content without the target, so a swap nests no second id
@pytest.mark.parametrize(
    "url, headers, parts, panel, targets",
    [
        pytest.param(
            "/detailed/expenses/", {}, list(PANEL_PARTS), True, 1, id="page"
        ),
        pytest.param(
            "/detailed/expenses/maistas/", HTMX, ["control", "box", "table"], False,
            0, id="fragment",
        ),
    ],
)  # fmt: skip
@factory.django.mute_signals(post_save)
def test_view_detailed_sort_target_holds_the_control_over_the_scroll_box(
    client_logged, url, headers, parts, panel, targets
):
    _food()

    content = client_logged.get(url, headers=headers).content.decode()

    assert (
        _sequence(content, PANEL_PARTS),
        len(re.findall(element("div", "month-table"), content)),
        bool(re.search(hook(r"panel[\w-]*"), content)),
        content.count('id="detailed-maistas-table"'),
    ) == (parts, 1, panel, targets)


# the order reaches the sorted table; each order's rows are services'
# test_load_service_sorts_by_order
@factory.django.mute_signals(post_save)
def test_view_detailed_type_sorted_by_column(client_logged):
    food = ExpenseTypeFactory(title="Maistas")
    _expense("Aaa", 20, food)
    _expense("Bbb", 9, food, month=3)
    url = reverse("bookkeeping:detailed_type", kwargs={"type_slug": "maistas"})

    content = client_logged.get(f"{url}?order=3", headers=HTMX).content.decode()

    assert (
        content.count("<table"),
        re.findall(ROW_TITLE.format(title="([^<]*)"), content),
    ) == (1, ["Bbb", "Aaa", "Viso"])


@factory.django.mute_signals(post_save)
def test_view_detailed_type_fragment_is_its_targets_content(client_logged):
    _expense("Alpha", 1, ExpenseTypeFactory(title="Maistas"))
    url = reverse("bookkeeping:detailed_type", kwargs={"type_slug": "maistas"})

    fragment = client_logged.get(url, headers=HTMX).content.decode()

    # it opens on the control; its table has its total row and sorts into its target;
    # its shell is a paper table's whose head is never pinned: no sticky-table
    assert (
        bool(re.match(rf"\s*<div {hook('sort-control')}", fragment)),
        bool(re.search(element("td", "main__figure", "month-table__total"), fragment)),
        re.findall(
            rf'<button type="button" {hook("sort-th")} [^>]*hx-target="([^"]*)"',
            fragment,
        ),
        table_shells(*PAPER_TABLE_HOOKS)(fragment),
    ) == (
        True,
        True,
        ["#detailed-maistas-table"] * 14,
        [(("hover", "main", "striped"), "")],
    )


@factory.django.mute_signals(post_save)
def test_view_detailed_type_without_rows_renders_nothing(client_logged):
    ExpenseTypeFactory(title="Maistas")
    # another type's rows, which a slug read wrong would draw
    _expense("Alpha", 1, ExpenseTypeFactory(title="Kita"))
    url = reverse("bookkeeping:detailed_type", kwargs={"type_slug": "maistas"})

    content = client_logged.get(url).content.decode("utf-8")

    assert content.strip() == ""


def _expenses_page(client):
    return client.get(reverse("bookkeeping:detailed_expenses")).content.decode()


@factory.django.mute_signals(post_save)
def test_view_detailed_expenses_render_no_cards(client_logged):
    _expense("a1", 30000, expense_type=ExpenseTypeFactory(title="A"))
    _expense("b1", 70000, expense_type=ExpenseTypeFactory(title="B"))

    content = _expenses_page(client_logged)

    assert not re.search(hook("stat-cards"), content)


def _two_types(a, b):
    def build():
        _expense("a1", a, expense_type=ExpenseTypeFactory(title="A"))
        _expense("b1", b, expense_type=ExpenseTypeFactory(title="B"))

    return build


@pytest.mark.parametrize(
    "url_name, build, shares",
    [
        pytest.param(
            "bookkeeping:detailed_expenses",
            _two_types(30000, 70000),
            ["70% metų sumos", "30% metų sumos"],
            id="whole",
        ),
        pytest.param(
            "bookkeeping:detailed_expenses",
            _two_types(10, 9990),
            ["&gt; 99% metų sumos", "&lt; 1% metų sumos"],
            id="edges",
        ),
        pytest.param("bookkeeping:detailed_incomes", IncomeFactory, [], id="incomes"),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_panels_carry_a_share_only_on_expenses(
    client_logged, url_name, build, shares
):
    build()

    content = client_logged.get(reverse(url_name)).content.decode()

    # no subtitle on any other element either
    assert (
        [subtitle for _title, subtitle in panel_heads(content)],
        len(re.findall(hook("panel__subtitle"), content)),
    ) == (shares, len(shares))
