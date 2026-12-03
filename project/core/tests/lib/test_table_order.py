from datetime import date

import pytest

from ...lib.table_order import Column, TableOrder

ORDER = TableOrder(
    columns=(Column("title"), Column("sum", descending=True), Column("date")),
    default="title",
)
ROWS = [
    {"title": "Beta", "sum": 5, "date": date(2026, 3, 1)},
    {"title": "Gama"},
    {"title": "Alfa", "sum": 9, "date": date(2026, 1, 1)},
]


def _titles(order):
    return [row["title"] for row in ORDER.sort(order, ROWS, lambda row: row).rows]


@pytest.mark.parametrize(
    "order",
    [
        pytest.param("title", id="ascending_smallest_first"),
        pytest.param("sum", id="descending_biggest_first"),
    ],
)
def test_a_column_runs_in_the_direction_it_declares(order):
    assert _titles(order) == ["Alfa", "Beta", "Gama"]


@pytest.mark.parametrize(
    "order, rows, expected",
    [
        pytest.param("date", ROWS, ["Alfa", "Beta", "Gama"], id="ascending"),
        pytest.param(
            "sum",
            [{"title": "Gama"}, {"title": "Beta", "sum": 5}],
            ["Beta", "Gama"],
            id="descending",
        ),
    ],
)
def test_an_absent_value_sorts_last(order, rows, expected):
    ordered = ORDER.sort(order, rows, lambda row: row)

    assert [row["title"] for row in ordered.rows] == expected


def test_equal_values_keep_the_order_they_came_in():
    rows = [{"title": "Beta", "sum": 5}, {"title": "Alfa", "sum": 5}]

    ordered = ORDER.sort("sum", rows, lambda row: row)

    assert [row["title"] for row in ordered.rows] == ["Beta", "Alfa"]


def test_the_ordered_rows_name_the_active_column():
    assert ORDER.sort("sum", ROWS, lambda row: row).active == "sum"


@pytest.mark.parametrize(
    "order",
    [pytest.param("price", id="unknown"), pytest.param("", id="missing")],
)
def test_an_unknown_or_missing_order_falls_back_to_the_default(order):
    ordered = ORDER.sort(order, ROWS, lambda row: row)

    assert (ordered.active, [row["title"] for row in ordered.rows]) == (
        "title",
        ["Alfa", "Beta", "Gama"],
    )
