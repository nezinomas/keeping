from datetime import date

import pytest

from ....expenses.models import ExpenseType
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....incomes.tests.factories import IncomeFactory, IncomeTypeFactory
from ....savings.tests.factories import SavingFactory, SavingTypeFactory
from ...services.detailed.builders import DetailedTableBuilder
from ...services.detailed.dtos import DetailedDto
from ...services.detailed.presenters import SortControl, build_context, load_service
from ..helper import quiet_build
from ..signals.helpers import buy

MONTH_KEYS = [str(month) for month in range(1, 13)]


def _row(title, months, total):
    return {
        "title": title,
        **dict.fromkeys(MONTH_KEYS, 0),
        **months,
        "total_col": total,
    }


def _total(months, total):
    return {**dict.fromkeys(MONTH_KEYS, 0), **months, "total_col": total}


TWO_TITLES = DetailedDto(
    data=[
        {"date": date(1999, 1, 1), "sum": 4, "title": "Y"},
        {"date": date(1999, 2, 1), "sum": 8, "title": "Y"},
        {"date": date(1999, 1, 1), "sum": 1, "title": "X"},
        {"date": date(1999, 2, 1), "sum": 2, "title": "X"},
    ]
)
FEBRUARY_ONLY = DetailedDto(data=[{"date": date(1999, 2, 1), "sum": 2, "title": "X"}])
EMPTY = DetailedDto(data=[])


@pytest.mark.parametrize(
    "read, dto, expect",
    [
        pytest.param(
            lambda builder: builder.table,
            TWO_TITLES,
            [_row("X", {"1": 1, "2": 2}, 3), _row("Y", {"1": 4, "2": 8}, 12)],
            id="table",
        ),
        pytest.param(
            lambda builder: builder.table,
            FEBRUARY_ONLY,
            [_row("X", {"2": 2}, 2)],
            id="table_of_february_only",
        ),
        pytest.param(lambda builder: builder.table, EMPTY, [], id="table_no_data"),
        pytest.param(
            lambda builder: builder.total_row,
            TWO_TITLES,
            _total({"1": 5, "2": 10}, 15),
            id="total_row",
        ),
        pytest.param(
            lambda builder: builder.total_row, EMPTY, {}, id="total_row_no_data"
        ),
    ],
)
def test_builder_draws_the_table_and_its_total_row(read, dto, expect):
    assert read(DetailedTableBuilder(dto, 1999)) == expect


def _incomes(*rows):
    for title, day, price in rows:
        IncomeFactory(income_type=IncomeTypeFactory(title=title), date=day, price=price)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "order, expected_titles, expected_active",
    [
        ("title", ["Alpha", "Bravo", "Charlie"], "title"),
        ("1", ["Bravo", "Charlie", "Alpha"], "1"),
        ("2", ["Alpha", "Charlie", "Bravo"], "2"),
        ("total_col", ["Bravo", "Charlie", "Alpha"], "total_col"),
        ("", ["Bravo", "Charlie", "Alpha"], "total_col"),
        ("nonsense", ["Bravo", "Charlie", "Alpha"], "total_col"),
        ("-1", ["Bravo", "Charlie", "Alpha"], "total_col"),
    ],
)
def test_load_service_sorts_by_order(
    main_user, order, expected_titles, expected_active
):
    main_user.year = 1999
    with quiet_build(main_user):
        _incomes(
            ("Alpha", date(1999, 1, 15), 10),
            ("Alpha", date(1999, 2, 15), 50),
            ("Bravo", date(1999, 1, 15), 100),
            ("Charlie", date(1999, 1, 15), 30),
            ("Charlie", date(1999, 2, 15), 40),
            ("Delta", date(1998, 1, 15), 500),
        )
        buy(SavingTypeFactory(title="Fund"), 1, when=date(1999, 1, 15))

    (table,) = load_service(main_user, "income", order)

    assert ([row["title"] for row in table["data"]], table["order"]) == (
        expected_titles,
        expected_active,
    )


def test_build_context_empty_data():
    result = build_context(
        title="Test Title", url_title="test-title", dto=EMPTY, year=2026, order=""
    )

    assert result == {}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "category, title, expect",
    [
        pytest.param(
            "income",
            "Pajamos",
            [_row("Salary", {"3": 700}, 700)],
            id="income",
        ),
        pytest.param(
            "saving",
            "Taupymas",
            [_row("Fund", {"3": 300}, 300)],
            id="saving",
        ),
    ],
)
def test_load_service_reads_the_categorys_own_rows_of_the_year(
    main_user, category, title, expect
):
    main_user.year = 1999
    with quiet_build(main_user):
        IncomeFactory(
            income_type=IncomeTypeFactory(title="Salary"),
            date=date(1999, 3, 1),
            price=700,
        )
        IncomeFactory(
            income_type=IncomeTypeFactory(title="Old"), date=date(1998, 3, 1), price=1
        )
        buy(SavingTypeFactory(title="Fund"), 300, when=date(1999, 3, 1))
        buy(SavingTypeFactory(title="Old fund"), 1, when=date(1998, 3, 1))

    (table,) = load_service(main_user, category=category)

    assert (table["title"], table["data"]) == (title, expect)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "category, type_slug",
    [
        pytest.param("non_existent_slug", "", id="unknown_category"),
        pytest.param("expenses", "nonsense", id="unknown_type_slug"),
    ],
)
def test_load_service_unknown_input_is_empty(main_user, category, type_slug):
    IncomeFactory()
    _expense("Beta", "Alpha")

    assert load_service(main_user, category, type_slug=type_slug) == []


def _expense(type_title, name_title, **fields):
    expense_type = ExpenseTypeFactory(title=type_title)
    ExpenseFactory(
        expense_type=expense_type,
        expense_name=ExpenseNameFactory(title=name_title, parent=expense_type),
        **fields,
    )


def _titles(user):
    return [context["title"] for context in load_service(user, "expenses")]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "first, second, expect",
    [
        pytest.param(("Zeta", 1000), ("Beta", 1000), ["Beta", "Zeta"], id="by_title"),
        pytest.param(
            ("Šildymas", 1000), ("Zeta", 1000), ["Zeta", "Šildymas"], id="code_point"
        ),
        pytest.param(("A", 10000), ("B", 30000), ["B", "A"], id="biggest_total_first"),
    ],
)
def test_load_service_orders_the_expense_types(main_user, first, second, expect):
    _expense(first[0], "Alpha", price=first[1])
    _expense(second[0], "Omega", price=second[1])

    assert _titles(main_user) == expect


@pytest.mark.django_db
@pytest.mark.parametrize(
    "names, other, expect",
    [
        pytest.param(
            (("Beta", 10000), ("Alpha", 5000)),
            lambda: _expense("B", "Omega", price=30000),
            ["Beta", "Alpha"],
            id="by_total_below_a_bigger_type",
        ),
        pytest.param(
            (("Zulu", 5000), ("Alpha", 5000)),
            lambda: (),
            ["Alpha", "Zulu"],
            id="equal_totals_by_title",
        ),
    ],
)
def test_load_service_orders_a_types_rows(main_user, names, other, expect):
    expense_type = ExpenseTypeFactory(title="A")
    for title, price in names:
        ExpenseFactory(
            price=price,
            expense_type=expense_type,
            expense_name=ExpenseNameFactory(title=title, parent=expense_type),
        )
    other()

    tables = {table["title"]: table for table in load_service(main_user, "expenses")}

    assert [row["title"] for row in tables["A"]["data"]] == expect


@pytest.mark.django_db
@pytest.mark.parametrize(
    "other",
    [
        pytest.param(lambda: (IncomeFactory(), SavingFactory()), id="not_incomes"),
        pytest.param(lambda: ExpenseTypeFactory(title="Empty"), id="not_empty_types"),
    ],
)
def test_load_service_expenses_are_the_types_with_rows_alone(main_user, other):
    _expense("Beta", "Alpha")
    other()

    assert _titles(main_user) == ["Beta"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "store, url, table_id",
    [
        pytest.param(
            lambda: 0,
            "/detailed/expenses/zeta-type/",
            "detailed-zeta-type-table",
            id="own",
        ),
        pytest.param(
            lambda: ExpenseType.objects.update(slug="stored"),
            "/detailed/expenses/stored/",
            "detailed-stored-table",
            id="stored",
        ),
    ],
)
def test_load_service_expense_type_table_is_named_by_its_slug(
    main_user, store, url, table_id
):
    _expense("Zeta Type", "Alpha")
    store()

    (table,) = load_service(main_user, "expenses")

    assert (table["url"], table["table_id"]) == (url, table_id)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "seed, slug, title, rows",
    [
        pytest.param(
            lambda: (_expense("Income", "Alpha"), IncomeFactory()),
            "income",
            "Income",
            ["Alpha"],
            id="not_the_incomes",
        ),
        pytest.param(
            lambda: (_expense("Beta", "Alpha"), _expense("Zeta", "Omega")),
            "zeta",
            "Zeta",
            ["Omega"],
            id="not_another_type",
        ),
    ],
)
def test_load_service_type_slug_reads_its_own_type(main_user, seed, slug, title, rows):
    seed()

    (table,) = load_service(main_user, "expenses", type_slug=slug)

    assert (table["title"], [row["title"] for row in table["data"]]) == (title, rows)


# a pick sorts as its header does: one column list, the control's own labels aside
def test_sort_control_picks_and_months_take_their_headers_direction():
    control = SortControl.of(11)

    assert [
        (column.key, column.descending) for column in control.picks + control.months
    ] == [
        ("title", False),
        ("total_col", True),
        ("11", True),
        *((str(month), True) for month in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12)),
    ]
