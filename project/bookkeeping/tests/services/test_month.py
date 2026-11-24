from dataclasses import replace
from datetime import date
from itertools import pairwise

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....core.lib.table_columns import SAVINGS
from ....expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ....plans.lib.calc_day_sum import CalcRow, DataDto, InputRow
from ....plans.tests.factories import DayPlanFactory, ExpensePlanFactory
from ...lib.make_dataframe import MakeDataFrame
from ...services.month.builders import ChartBuilder, InfoBuilder, MonthTableBuilder
from ...services.month.dtos import InfoState, PlanasDTO
from ...services.month.presenters import (
    DienosPresenter,
    PlanasPresenter,
    load_days,
)
from ...services.month.providers import MonthDataProvider

PLAN_MONTHS = range(1, 13)
TODAY = date(2026, 4, 2)


@pytest.fixture(name="month_dto")
def fixture_month_dto():
    plans = DataDto(
        incomes=[{"month": m, "amount": 3000} for m in PLAN_MONTHS],
        expenses_regular=[],
        expenses_necessary=[{"month": m, "amount": 200} for m in PLAN_MONTHS],
        savings=[],
        per_day=[{"month": m, "amount": 10 * m} for m in PLAN_MONTHS],
        necessary=[{"month": m, "amount": 100} for m in PLAN_MONTHS],
        month_len=[{"month": m, "amount": 30} for m in PLAN_MONTHS],
    )
    return PlanasDTO(
        incomes=1000,
        expenses=[
            {"date": date(2026, 4, 1), "title": "Food", "sum": 10, "exception_sum": 0},
            {"date": date(2026, 4, 1), "title": "Rent", "sum": 500, "exception_sum": 0},
        ],
        expense_types=["Food", "Rent"],
        necessary_expense_types=["Rent"],
        savings=[{"date": date(2026, 4, 1), "sum": 50, "title": "savings"}],
        plans_data=plans,
        targets={"Food": 100},
    )


@pytest.mark.parametrize(
    "targets, totals, categories, target, fact, max_category_len",
    [
        pytest.param(
            {"xxx": 6, "Taupymas": 9},
            {"xxx": 6, "Taupymas": 99},
            ["TAUPYMAS", "XXX"],
            [9, 6],
            [{"y": 99, "target": 9}, {"y": 6, "target": 6}],
            8,
            id="upper_case_names",
        ),
        pytest.param(
            {"T1": 3, "T2": 4},
            {"T1": 2, "T2": 5},
            ["T2", "T1"],
            [4, 3],
            [{"y": 5, "target": 4}, {"y": 2, "target": 3}],
            2,
            id="sorted_by_total",
        ),
        pytest.param(
            {},
            {"T1": 2, "T2": 5},
            ["T2", "T1"],
            [0, 0],
            [{"y": 5, "target": 0}, {"y": 2, "target": 0}],
            2,
            id="no_targets",
        ),
        pytest.param(
            {},
            {"savings": 5, "ab": 1},
            ["TAUPYMAS", "AB"],
            [0, 0],
            [{"y": 5, "target": 0}, {"y": 1, "target": 0}],
            8,
            id="translated_savings_name",
        ),
        pytest.param(
            {},
            {"gießen": 3},
            ["GIESSEN"],
            [0],
            [{"y": 3, "target": 0}],
            7,
            id="length_of_the_drawn_title",
        ),
    ],
)
def test_build_targets(targets, totals, categories, target, fact, max_category_len):
    actual = ChartBuilder(targets, totals).build_targets()

    assert actual == {
        "categories": categories,
        "target": target,
        "targetTitle": "Planas",
        "fact": fact,
        "factTitle": "Faktas",
        "max_category_len": max_category_len,
    }


@given(
    targets=st.dictionaries(st.text(min_size=1), st.integers(0, 10**6)),
    totals=st.dictionaries(st.text(min_size=1), st.integers(0, 10**6)),
)
@example(targets={}, totals={})
def test_build_targets_lines_each_fact_up_with_its_target_biggest_first(
    targets, totals
):
    actual = ChartBuilder(targets, totals).build_targets()

    facts = [fact["y"] for fact in actual["fact"]]
    assert all(bigger >= smaller for bigger, smaller in pairwise(facts))
    assert sorted(facts) == sorted(y for name, y in totals.items() if name != "total")
    assert [fact["target"] for fact in actual["fact"]] == actual["target"]
    assert sorted(zip(facts, actual["target"], strict=True)) == sorted(
        (y, targets.get(name, 0)) for name, y in totals.items() if name != "total"
    )
    assert len(actual["categories"]) == len(facts)
    assert actual["max_category_len"] == max(map(len, actual["categories"]), default=0)
    assert (actual["targetTitle"], actual["factTitle"]) == ("Planas", "Faktas")


@pytest.fixture(name="df_expense")
def fixture_df_expense():
    year = 1999
    month = 3
    data = [{"date": date(1999, 3, 2), "title": "A", "sum": 4, "exception_sum": 0}]
    columns = ["A", "B"]

    return MakeDataFrame.for_month(
        year=year, month=month, data=data, columns=columns
    ).data


@pytest.fixture(name="df_saving")
def fixture_df_saving():
    year = 1999
    month = 3
    data = [{"date": date(1999, 3, 3), "sum": 2, "title": "savings"}]

    return MakeDataFrame.for_month(year=year, month=month, data=data).data


def test_main_table(df_expense, df_saving):
    actual = MonthTableBuilder(df_expense, df_saving).table

    assert len(actual) == 31
    assert actual[0] == {
        "date": date(1999, 3, 1),
        "A": 0,
        "B": 0,
        "total": 0,
        "savings": 0,
    }
    assert actual[1] == {
        "date": date(1999, 3, 2),
        "A": 4,
        "B": 0,
        "total": 4,
        "savings": 0,
    }
    assert actual[2] == {
        "date": date(1999, 3, 3),
        "A": 0,
        "B": 0,
        "total": 0,
        "savings": 2,
    }


def test_main_table_total_row(df_expense, df_saving):
    obj = MonthTableBuilder(df_expense, df_saving)
    actual = obj.total_row

    assert actual == {"A": 4, "B": 0, "total": 4, "savings": 2}


def test_info_builder_delta():
    fact = InfoState(income=9, saving=8, expense=7, per_day=6, balance=5)
    plan = InfoState(income=1, saving=2, expense=3, per_day=4, balance=4)

    actual = InfoBuilder.build(fact, plan)

    assert actual["fact"] == {
        "income": 9,
        "saving": 8,
        "expense": 7,
        "per_day": 6,
        "balance": 5,
    }
    assert actual["plan"] == {
        "income": 1,
        "saving": 2,
        "expense": 3,
        "per_day": 4,
        "balance": 4,
    }
    assert actual["delta"] == {
        "income": 8,
        "saving": -6,
        "expense": -4,
        "per_day": -2,
        "balance": 1,
    }


def test_plans_property(month_dto):
    plans = DienosPresenter(2026, 4, month_dto, TODAY).plans

    assert plans.cell(InputRow.DAY_PLAN, 4) == 40
    assert plans.cell(CalcRow.EXPENSES_FREE, 4) == 2700


def test_info_context_plan_state(month_dto):
    plans = replace(
        month_dto.plans_data,
        savings=[{"month": m, "amount": 70} for m in PLAN_MONTHS],
    )
    dto = replace(month_dto, plans_data=plans)

    actual = PlanasPresenter(2026, 4, dto, TODAY).info_context["plan"]

    assert actual == {
        "income": 3000,
        "saving": 70,
        "expense": 2930,
        "per_day": 40,
        "balance": 1430,
    }


def test_spending_property(month_dto):
    spending = DienosPresenter(2026, 4, month_dto, TODAY).spending

    assert spending.spending[0] == {
        "date": date(2026, 4, 1),
        "total": 10,
        "day": 30,
        "teoretical": 2660,
        "real": 2690,
        "full": 30,
    }


def test_totals_property(month_dto):
    actual = PlanasPresenter(2026, 4, month_dto, TODAY).totals

    assert actual == {
        "income": 1000,
        "expense": 510,
        "saving": 50,
        "avg_per_day": 5,
    }


def test_charts_property(month_dto):
    charts = PlanasPresenter(2026, 4, month_dto, TODAY).charts

    assert charts.build_targets()["fact"] == [
        {"y": 500, "target": 0},
        {"y": 50, "target": 0},
        {"y": 10, "target": 100},
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "day_plan, expenses, over_plan, behind_plan",
    [
        pytest.param(0, {}, [], [], id="no_expenses"),
        pytest.param(100, {3: 150}, [3], [], id="one_day_over_its_plan"),
        pytest.param(
            100,
            {1: 300, 5: 100, 10: 200},
            [1, 10],
            [1, 2],
            id="over_and_behind_apart",
        ),
    ],
)
def test_a_day_row_is_over_or_behind_its_plan_below_zero(
    main_user, day_plan, expenses, over_plan, behind_plan
):
    DayPlanFactory(year=1999, month=12, price=day_plan)
    for day, price in expenses.items():
        ExpenseFactory(date=date(1999, 12, day), price=price)

    rows = load_days(main_user, date(1999, 12, 31))["month_table"]["expenses"]

    assert [row.date.day for row in rows if row.over_plan] == over_plan
    assert [row.date.day for row in rows if row.behind_plan] == behind_plan


@pytest.mark.django_db
@pytest.mark.parametrize(
    "today, expect_today",
    [
        pytest.param(date(2024, 1, 10), [10], id="the_users_month_is_running"),
        pytest.param(date(2024, 2, 1), [], id="the_users_month_is_over"),
    ],
)
def test_a_day_row_carries_its_calendar_states(main_user, today, expect_today):
    main_user.year = 2024
    main_user.month = 1

    rows = load_days(main_user, today)["month_table"]["expenses"]

    assert {
        "weekend": [row.date.day for row in rows if row.weekend],
        "week_start": [row.date.day for row in rows if row.week_start],
        "today": [row.date.day for row in rows if row.today],
    } == {
        "weekend": [6, 7, 13, 14, 20, 21, 27, 28],
        "week_start": [8, 15, 22, 29],
        "today": expect_today,
    }


@pytest.mark.django_db
def test_provider_reads_the_necessary_expense_types_apart(main_user):
    ExpenseTypeFactory(title="Food")
    ExpenseTypeFactory(title="Rent", necessary=True)

    actual = MonthDataProvider(main_user).planas_data()

    assert sorted(actual.expense_types) == ["Food", "Rent"]
    assert actual.necessary_expense_types == ["Rent"]


@pytest.mark.django_db
def test_provider_targets_every_expense_type_one_without_a_plan_too(main_user):
    ExpenseTypeFactory(title="Food")
    ExpensePlanFactory(
        expense_type=ExpenseTypeFactory(title="Rent"), year=1999, month=12, price=7
    )

    actual = MonthDataProvider(main_user).planas_data()

    assert actual.targets == {"Food": 0, "Rent": 7, SAVINGS: 0}
