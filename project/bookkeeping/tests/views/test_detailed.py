import re
from datetime import date

import factory
import pytest
import time_machine
from django.db import connection
from django.db.models.signals import post_save
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ....core.lib.money_cells import NOTHING
from ....core.tests.utils import (
    SORT_PICK,
    SORT_TH_BUTTON,
    element,
    flat_figure_cells,
    hook,
    panel_heads,
    select_year,
    split_class,
)
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ...tabs import DETAILED_TABS

pytestmark = pytest.mark.django_db

HTMX = {"hx-request": "true"}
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
    "target": rf'<div {hook("sorted-table")} id="detailed-maistas-table">',
    "control": rf"<div {hook('sort-control')}",
    "box": rf"<div {hook('month-table')}>",
    "table": r"<table\b",
}


def _sequence(content, parts):
    """The names of `parts` in the order the content holds them."""
    found = "|".join(f"(?P<{name}>{pattern})" for name, pattern in parts.items())
    return [match.lastgroup for match in re.finditer(found, content)]


@pytest.mark.parametrize(
    "headers, page",
    [pytest.param({}, True, id="page"), pytest.param(HTMX, False, id="fragment")],
)
def test_view_detailed_tab_url_draws_its_page_plainly_and_its_fragment_to_htmx(
    client_logged, headers, page
):
    content = client_logged.get("/detailed/savings/", headers=headers).content.decode()

    drawn = {
        "subnav": bool(re.search(rf"<nav {hook('subnav')}>", content)),
        "any subnav mark": bool(re.search(hook("subnav"), content)),
        "html": "<html" in content,
        "open tab": "x-data=\"{ tab: 'savings' }\"" in content,
        "tab button": bool(
            re.search(r'id="tab-savings"[^>]*hx-get="/detailed/savings/"', content)
        ),
    }
    assert drawn == dict.fromkeys(drawn, page)
    assert "<title>Detali | Taupymas</title>" in content


@pytest.mark.parametrize(
    "url, title",
    [
        pytest.param("/detailed/incomes/", "Pajamos", id="incomes"),
        pytest.param("/detailed/savings/", "Taupymas", id="savings"),
        pytest.param("/detailed/expenses/", "Išlaidos", id="expenses"),
    ],
)
def test_view_detailed_browser_title_names_the_open_tab(client_logged, url, title):
    content = client_logged.get(url).content.decode()

    assert f"<title>Detali | {title}</title>" in content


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
        with CaptureQueriesContext(connection) as captured:
            client_logged.get(url)
        return len(captured)

    with factory.django.mute_signals(post_save):
        for i in range(2):
            add_row(i)
        two = queries()

        for i in range(2, 6):
            add_row(i)
        six = queries()

    assert two == six


def test_view_detailed_page_wears_the_paper_bundle(client_logged):
    content = client_logged.get(reverse("bookkeeping:detailed")).content.decode()

    assert '<link rel="stylesheet" href="/static/css/paper.min.css">' in content
    assert '<link rel="stylesheet" href="/static/css/main.min.css">' not in content
    assert re.search(hook("paper-skin"), content)
    assert not re.search(r'class="(?:[^"]* )?quick-add[" ]', content)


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
        re.findall(r"x-data=\"\{ tab: '(\w+)' \}\"", content),
        re.findall(TITLE_COLUMN.format(title="([^<]*)"), content),
        re.findall(ROW_TITLE.format(title="([^<]*)"), content),
        panel_heads(content),
        content.count("<table"),
    ) == ([tab], [title], [*rows, "Viso"], panels, 1)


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
    assert (figures[0], figures[-1]) == ("3,35", "3,35")


@factory.django.mute_signals(post_save)
def test_view_detailed_one_income_leaves_its_other_months_empty(client_logged):
    IncomeFactory()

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
def test_view_detailed_tab_without_rows_shows_the_alert(
    client_logged, main_user, url_name
):
    select_year(main_user, 1999)
    ExpenseTypeFactory()

    content = client_logged.get(reverse(url_name)).content.decode("utf-8")

    assert (
        bool(re.search(rf"<div {hook('alert')}>\s*1999 metais įrašų nėra\.", content)),
        "<table" in content,
        bool(re.search(element("section", "panel"), content)),
    ) == (True, False, False)


SORT_KEYS = ["title", *map(str, range(1, 13)), "total_col"]


@pytest.mark.parametrize(
    "order, sorted_as",
    [
        pytest.param("title", "ascending", id="title"),
        *(
            pytest.param(str(month), "descending", id=str(month))
            for month in range(1, 13)
        ),
        pytest.param("total_col", "descending", id="total_col"),
    ],
)
@factory.django.mute_signals(post_save)
def test_view_detailed_every_header_sorts_by_its_column(
    client_logged, order, sorted_as
):
    IncomeFactory()
    url = "/detailed/incomes/"

    content = client_logged.get(url, {"order": order}).content.decode()

    headers = re.findall(
        r'<th[^>]*?( aria-sort="[^"]*")?>\s*' + SORT_TH_BUTTON, content
    )

    # every header sorts; the shown order's alone states it: the name ascends, every
    # figure descends
    assert (
        [(href, target) for _, _, _, href, target, _ in headers],
        [(header_id, sort) for sort, header_id, *_ in headers if sort],
    ) == (
        [(f"{url}?order={key}", "#tab_content") for key in SORT_KEYS],
        [(f"detailed-income-table-sort-{order}", f' aria-sort="{sorted_as}"')],
    )


MONTH_NAMES = {
    "1": "Sausis", "2": "Vasaris", "3": "Kovas", "4": "Balandis", "5": "Gegužė",
    "6": "Birželis", "7": "Liepa", "8": "Rugpjūtis", "9": "Rugsėjis", "10": "Spalis",
    "11": "Lapkritis", "12": "Gruodis",
}  # fmt: skip

MONTH_OPTION = re.compile(r'<option value="(\d+)"( selected)?>([^<]*)</option>')
INCOMES_TAB = ("/detailed/incomes/", "#tab_content", "detailed-income-table")
FOOD_TABLE = (
    "/detailed/expenses/maistas/",
    "#detailed-maistas-table",
    "detailed-maistas-table",
)


# each pick's aria-pressed: name, Viso, this month
TOTAL_PRESSED = ("false", "true", "false")
MONTH_PRESSED = ("false", "false", "true")
NONE_PRESSED = ("false", "false", "false")


def _picks(this_month, pressed, sorts=INCOMES_TAB):
    url, target, prefix = sorts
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
def test_view_detailed_a_type_table_sorts_inside_its_own_panel(client_logged):
    _expense("Alpha", 1, ExpenseTypeFactory(title="Maistas"))

    content = client_logged.get("/detailed/expenses/").content.decode()

    # each header sorts the Panel's own table; the Panel opens by Viso
    assert (
        re.findall(
            rf'<button type="button" {hook("sort-th")} [^>]*hx-get="([^"]*)"'
            r' hx-target="#detailed-maistas-table">',
            content,
        ),
        re.findall(
            r'<th[^>]*? aria-sort="([^"]*)">\s*'
            rf'<button type="button" {hook("sort-th")} id="([^"]*)"',
            content,
        ),
    ) == (
        [f"/detailed/expenses/maistas/?order={key}" for key in SORT_KEYS],
        [("descending", "detailed-maistas-table-sort-total_col")],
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


@factory.django.mute_signals(post_save)
def test_view_detailed_sort_target_holds_the_control_over_the_scroll_box(
    client_logged,
):
    _expense("Alpha", 1, ExpenseTypeFactory(title="Maistas"))

    content = client_logged.get(
        reverse("bookkeeping:detailed_expenses")
    ).content.decode()

    # the control sits above the one box that scrolls, both inside what a sort swaps
    assert (
        _sequence(content, PANEL_PARTS),
        len(re.findall(element("div", "month-table"), content)),
    ) == (list(PANEL_PARTS), 1)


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

    # the target's content without the target, so a swap nests no second id
    parts = {
        "target": r'id="detailed-maistas-table"',
        "panel": hook(r"panel[\w-]*"),
        "control": rf"<div {hook('sort-control')}",
        "box": rf"<div {hook('month-table')}>",
        "table": element("table", "main", "striped", "hover") + r"[^>]*>\s*<thead>",
    }
    assert (
        bool(re.match(r"\s*" + parts["control"], fragment)),
        _sequence(fragment, parts),
        bool(re.search(element("td", "main__figure", "month-table__total"), fragment)),
        re.findall(
            rf'<button type="button" {hook("sort-th")} [^>]*hx-target="([^"]*)"',
            fragment,
        ),
    ) == (True, ["control", "box", "table"], True, ["#detailed-maistas-table"] * 14)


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
