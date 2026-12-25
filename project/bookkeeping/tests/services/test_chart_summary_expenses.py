from datetime import date

import pytest

from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ...lib.span import ALL, FIVE, TEN
from ...services.chart_summary_expenses import (
    Picker,
    PickerName,
    PickerType,
    expense_table,
    load_service,
)
from ..helper import quiet_build

X = PickerType(1, "X", 0, ())
Y = PickerType(2, "Y", 0, ())
# a chosen type with no rows at all
Z = PickerType(3, "Z", 0, ())
A = PickerName(1, 11, "A", "X")
B = PickerName(2, 12, "B", "Y")

# X's and its name A's expenses in 2000 and 2002, Y's and its name B's in 2000 and 2001
ROWS = [
    {"year": 2000, "expense_type": 1, "expense_name": 11, "sum": 5},
    {"year": 2002, "expense_type": 1, "expense_name": 11, "sum": 15},
    {"year": 2001, "expense_type": 2, "expense_name": 12, "sum": 12},
    {"year": 2000, "expense_type": 2, "expense_name": 12, "sum": 2},
]
YEARS = [2000, 2001, 2002]


def _cells(row):
    """A row's cells and its Viso, an empty cell as ""."""
    return ["" if cell.empty else cell.cents for cell in (*row.cells, row.total)]


def _drawn(table):
    return [(row.year, _cells(row)) for row in table.rows]


# a cell per chosen item and year, newest first, Viso last; Q37: a year with nothing of
# an item is an empty cell, and Viso counts a name inside a ticked type once
@pytest.mark.parametrize(
    "items, expected",
    [
        pytest.param(
            [X, Y],
            [(2002, [15, "", 15]), (2001, ["", 12, 12]), (2000, [5, 2, 7])],
            id="types",
        ),
        pytest.param(
            [A, B],
            [(2002, [15, "", 15]), (2001, ["", 12, 12]), (2000, [5, 2, 7])],
            id="names",
        ),
        pytest.param(
            [X, A, Y, B],
            [
                (2002, [15, 15, "", "", 15]),
                (2001, ["", "", 12, 12, 12]),
                (2000, [5, 5, 2, 2, 7]),
            ],
            id="a_type_with_its_name",
        ),
        pytest.param(
            [X, Z],
            [(2002, [15, "", 15]), (2001, ["", "", ""]), (2000, [5, "", 5])],
            id="an_item_with_no_rows",
        ),
    ],
)
def test_a_table_draws_a_cell_per_chosen_item_and_year(items, expected):
    assert _drawn(expense_table(ROWS, items, YEARS)) == expected


# the total row sums each column's years, then the years' Viso; an item with no rows
# in the years shown totals an empty cell (Q08.3)
@pytest.mark.parametrize(
    "items, years, expected",
    [
        pytest.param([X, Y], YEARS, [20, 14, 34], id="types"),
        pytest.param(
            [X, A, Y, B], YEARS, [20, 20, 14, 14, 34], id="a_type_with_its_name"
        ),
        pytest.param([X, Z], YEARS, [20, "", 20], id="an_item_with_no_rows"),
        pytest.param([X, Y], [2002], [15, "", 15], id="an_item_with_rows_outside"),
    ],
)
def test_a_tables_total_row_sums_its_years(items, years, expected):
    assert _cells(expense_table(ROWS, items, years).total) == expected


TODAY = date(2010, 6, 1)


def _twelve_years():
    """One type's expense in each year from 1999, the first record, to 2010, 1999's
    1,00 and each later year's 1,00 more."""
    spent = ExpenseTypeFactory(title="Spent")
    name = ExpenseNameFactory(title="Name", parent=spent)
    for year in range(1999, 2011):
        ExpenseFactory(
            date=date(year, 1, 1),
            expense_type=spent,
            expense_name=name,
            price=(year - 1998) * 100,
        )


def _years_and_total(user, span):
    picker = Picker.load(user)
    context = load_service(user, TODAY, span, picker, picker.biggest())
    return (
        [(row.year, _cells(row)) for row in context["expense_rows"]],
        _cells(context["expense_total"]),
    )


# C8: a Span keeps its years, newest first, each drawn as at every Span; the total row
# sums the years shown
@pytest.mark.django_db
@pytest.mark.parametrize(
    "span, expected",
    [
        pytest.param(
            FIVE,
            (
                [
                    (year, [cents, cents])
                    for year, cents in zip(
                        range(2010, 2005, -1), range(1200, 700, -100), strict=True
                    )
                ],
                [5000, 5000],
            ),
            id="five",
        ),
        pytest.param(
            TEN,
            (
                [
                    (year, [cents, cents])
                    for year, cents in zip(
                        range(2010, 2000, -1), range(1200, 200, -100), strict=True
                    )
                ],
                [7500, 7500],
            ),
            id="ten",
        ),
        pytest.param(
            ALL,
            (
                [
                    (year, [cents, cents])
                    for year, cents in zip(
                        range(2010, 1998, -1), range(1200, 0, -100), strict=True
                    )
                ],
                [7800, 7800],
            ),
            id="all",
        ),
    ],
)
def test_a_span_keeps_its_years_each_drawn_as_at_every_span(main_user, span, expected):
    with quiet_build(main_user):
        _twelve_years()

    assert _years_and_total(main_user, span) == expected


def _picker_rows(picker):
    return [
        (expense_type.title, [name.title for name in expense_type.names])
        for expense_type in picker.types
    ]


# Q21: types, and names under each, by the Lithuanian key: Č after C, an accented
# letter its own place, case folded; another journal's type is not listed
@pytest.mark.django_db
def test_the_picker_lists_types_and_names_by_the_lithuanian_key(main_user, second_user):
    for title in ("Duona", "čiulpinukai", "Cukrus", "Agurkai"):
        ExpenseTypeFactory(title=title)
    for title in ("Fasolė", "ėriukas"):
        ExpenseNameFactory(title=title, parent=ExpenseTypeFactory(title="Agurkai"))
    ExpenseTypeFactory(title="Bulvės", journal=second_user.journal)

    assert _picker_rows(Picker.load(main_user)) == [
        ("Agurkai", ["ėriukas", "Fasolė"]),
        ("Cukrus", []),
        ("čiulpinukai", []),
        ("Duona", []),
    ]


# a type's all-years total is every expense of it, every year
@pytest.mark.django_db
def test_a_picker_type_totals_every_year_of_its_expenses(main_user):
    spent = ExpenseTypeFactory(title="Spent")
    for year, price in ((1999, 100), (2005, 250)):
        ExpenseFactory(
            date=date(year, 1, 1),
            expense_type=spent,
            expense_name=ExpenseNameFactory(title=f"Name {year}", parent=spent),
            price=price,
        )

    assert [
        (expense_type.title, expense_type.total)
        for expense_type in Picker.load(main_user).types
    ] == [("Spent", 350)]


def _seed_types(user):
    """The first record in 2001, Duona's only expense; Bulvės' largest column in 2003,
    before the 5-year Span; Agurkai's (and its name Marinuoti's) in 2008, inside it,
    a year Bulvės spends in too; Cukrus' one expense of 0; Ėriena's in 2011, after the
    running year."""
    user.journal.first_record = date(2001, 1, 1)
    user.journal.save()
    for title, name_title, spent in (
        ("Bulvės", "Bulvės", {2003: 9000, 2007: 300, 2008: 300, 2010: 100}),
        ("Agurkai", "Marinuoti", {2002: 50, 2008: 500, 2009: 200}),
        ("Cukrus", "Cukrus", {2008: 0}),
        ("Duona", "Duona", {2001: 700}),
        ("Ėriena", "Ėriena", {2011: 800}),
    ):
        expense_type = ExpenseTypeFactory(title=title)
        name = ExpenseNameFactory(title=name_title, parent=expense_type)
        for year, price in spent.items():
            ExpenseFactory(
                date=date(year, 1, 1),
                expense_type=expense_type,
                expense_name=name,
                price=price,
            )


def _small_charts(user, span, columns):
    picker = Picker.load(user)
    values = {item.column: item.value for item in picker.items}
    chosen = [values[column] for column in columns]
    charts = load_service(user, TODAY, span, picker, chosen)["small_charts"]
    return (
        charts.years,
        [
            (chart.item.column, list(chart.series), chart.total)
            for chart in charts.charts
        ],
        charts.y_max,
    )


FIVE_YEARS = (2006, 2007, 2008, 2009, 2010)
AGURKAI_FIVE = [0, 0, 500, 200, 0]


# per chosen item, in the Picker's order, the Span's years oldest first and their sum;
# one y top, the largest column among them (not a year's sum), 0 when nothing is drawn
@pytest.mark.django_db
@pytest.mark.parametrize(
    "span, columns, expected",
    [
        pytest.param(
            FIVE,
            ["Duona", "Bulvės", "Agurkai"],
            (
                FIVE_YEARS,
                [
                    ("Agurkai", AGURKAI_FIVE, 700),
                    ("Bulvės", [0, 300, 300, 0, 100], 700),
                    # Q37: no rows in the Span, 0s and a total of 0
                    ("Duona", [0, 0, 0, 0, 0], 0),
                ],
                500,
            ),
            id="five",
        ),
        pytest.param(
            ALL,
            ["Duona", "Bulvės", "Agurkai"],
            (
                tuple(range(2001, 2011)),
                [
                    ("Agurkai", [0, 50, 0, 0, 0, 0, 0, 500, 200, 0], 750),
                    ("Bulvės", [0, 0, 9000, 0, 0, 0, 300, 300, 0, 100], 9700),
                    ("Duona", [700, 0, 0, 0, 0, 0, 0, 0, 0, 0], 700),
                ],
                9000,
            ),
            id="all",
        ),
        pytest.param(FIVE, [], (FIVE_YEARS, [], 0), id="nothing_chosen"),
        pytest.param(
            FIVE,
            ["Cukrus"],
            (FIVE_YEARS, [("Cukrus", [0, 0, 0, 0, 0], 0)], 0),
            id="an_expense_of_0",
        ),
        # Q04.6: a year after the running one stays in the Span
        pytest.param(
            FIVE,
            ["Ėriena", "Agurkai"],
            (
                (*FIVE_YEARS, 2011),
                [
                    ("Agurkai", [*AGURKAI_FIVE, 0], 700),
                    ("Ėriena", [0, 0, 0, 0, 0, 800], 800),
                ],
                800,
            ),
            id="a_coming_year",
        ),
        pytest.param(
            FIVE,
            ["Agurkai / Marinuoti", "Agurkai"],
            (
                FIVE_YEARS,
                [
                    ("Agurkai", AGURKAI_FIVE, 700),
                    ("Agurkai / Marinuoti", AGURKAI_FIVE, 700),
                ],
                500,
            ),
            id="a_type_with_its_name",
        ),
    ],
)
def test_small_charts_draw_the_spans_years_on_one_y_top(
    main_user, span, columns, expected
):
    with quiet_build(main_user):
        _seed_types(main_user)

    assert _small_charts(main_user, span, columns) == expected
