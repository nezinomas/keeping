from dataclasses import asdict, replace
from datetime import date
from itertools import pairwise

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....core.lib.table_columns import SAVINGS, TOTAL
from ....expenses.tests.factories import ExpenseFactory, ExpenseTypeFactory
from ....plans.lib.calc_day_sum import CalcRow, DataDto, InputRow
from ....plans.tests.factories import DayPlanFactory, ExpensePlanFactory
from ...lib.make_dataframe import MakeDataFrame
from ...services.month.builders import (
    ChartBuilder,
    MonthTableBuilder,
    plan_cards,
    plan_chart_state,
    plan_fact_delta,
)
from ...services.month.dtos import CardFigures, PlanasDTO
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
    "targets, totals, categories, target, fact",
    [
        pytest.param(
            {"xxx": 6, "Taupymas": 9},
            {"xxx": 6, "Taupymas": 99},
            ["Taupymas", "xxx"],
            [9, 6],
            [
                {"y": 99, "target": 9, "state": "over"},
                {"y": 6, "target": 6, "state": "within"},
            ],
            id="names_as_written",
        ),
        pytest.param(
            {"T1": 3, "T2": 4},
            {"T1": 2, "T2": 5},
            ["T2", "T1"],
            [4, 3],
            [
                {"y": 5, "target": 4, "state": "over"},
                {"y": 2, "target": 3, "state": "within"},
            ],
            id="sorted_by_total",
        ),
        pytest.param(
            {},
            {"T1": 2, "T2": 5},
            ["T2", "T1"],
            [0, 0],
            [
                {"y": 5, "target": 0, "state": "over"},
                {"y": 2, "target": 0, "state": "over"},
            ],
            id="no_targets",
        ),
        # a type planned but not spent draws no bar
        pytest.param(
            {"T1": 3, "T2": 4},
            {"T1": 2},
            ["T1"],
            [3],
            [{"y": 2, "target": 3, "state": "within"}],
            id="planned_unspent",
        ),
        pytest.param(
            {},
            {"savings": 5, "Maistas": 1},
            ["Taupymas", "Maistas"],
            [0, 0],
            [
                {"y": 5, "target": 0, "state": "over"},
                {"y": 1, "target": 0, "state": "over"},
            ],
            id="translated_savings_name",
        ),
    ],
)
def test_build_plan_chart(targets, totals, categories, target, fact):
    actual = ChartBuilder(targets, totals).build_plan_chart()

    assert actual == {
        "categories": categories,
        "target": target,
        "targetTitle": "Planas",
        "fact": fact,
        "factTitle": "Faktas",
    }


CALM_FIRST = ("within", "near", "over")
# (fact, plan) at each edge, compared in whole cents: a cent past plan or past 110 %
# moves a state
EDGES = {
    (35000, 35000): "within",
    (10001, 10000): "near",
    (11000, 10000): "near",
    (11001, 10000): "over",
    (1, 0): "over",
    (0, 0): "within",
}


def test_a_plan_state_moves_a_cent_past_each_edge():
    assert {edge: plan_chart_state(*edge) for edge in EDGES} == EDGES


@given(
    fact=st.integers(0, 10**7), plan=st.integers(0, 10**6), more=st.integers(0, 10**6)
)
@example(fact=35000, plan=35000, more=1)
@example(fact=11000, plan=10000, more=1)
@example(fact=0, plan=0, more=1)
def test_a_plan_state_never_calms_as_its_fact_grows(fact, plan, more):
    calm = CALM_FIRST.index

    assert calm(plan_chart_state(fact, plan)) <= calm(
        plan_chart_state(fact + more, plan)
    )


# every type planned, so a target is the plan's own; a type with none is a row of
# test_build_plan_chart; "savings" is drawn under its translated name
TYPE_NAMES = st.text(min_size=1).filter(lambda name: name not in (TOTAL, SAVINGS))
TYPE_PLANS = st.dictionaries(
    TYPE_NAMES, st.tuples(st.integers(0, 10**6), st.integers(0, 10**6))
)


@given(plans=TYPE_PLANS, total=st.integers(0, 10**6))
@example(plans={}, total=0)
def test_build_plan_chart_draws_the_biggest_fact_first(plans, total):
    totals = {name: fact for name, (fact, _) in plans.items()}
    actual = ChartBuilder({}, {**totals, TOTAL: total}).build_plan_chart()

    facts = [fact["y"] for fact in actual["fact"]]
    assert all(bigger >= smaller for bigger, smaller in pairwise(facts))


@given(plans=TYPE_PLANS, total=st.integers(0, 10**6))
@example(plans={}, total=0)
def test_build_plan_chart_lines_each_type_up_with_its_fact_and_target(plans, total):
    targets = {name: target for name, (_, target) in plans.items()}
    totals = {name: fact for name, (fact, _) in plans.items()}
    actual = ChartBuilder(targets, {**totals, TOTAL: total}).build_plan_chart()

    assert sorted(
        zip(
            actual["categories"],
            [fact["y"] for fact in actual["fact"]],
            [fact["target"] for fact in actual["fact"]],
            actual["target"],
            strict=True,
        )
    ) == sorted((name, fact, target, target) for name, (fact, target) in plans.items())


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


MAIN_TABLE_EMPTY = {"A": 0, "B": 0, "total": 0, "savings": 0}
MAIN_TABLE_FILLED = {2: {"A": 4, "total": 4}, 3: {"savings": 2}}


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda builder: builder.table,
            [
                {
                    "date": date(1999, 3, day),
                    **MAIN_TABLE_EMPTY,
                    **MAIN_TABLE_FILLED.get(day, {}),
                }
                for day in range(1, 32)
            ],
            id="table",
        ),
        pytest.param(
            lambda builder: builder.total_row,
            {"A": 4, "B": 0, "total": 4, "savings": 2},
            id="total_row",
        ),
    ],
)
def test_main_table(df_expense, df_saving, read, expected):
    assert read(MonthTableBuilder(df_expense, df_saving)) == expected


def test_plan_fact_delta():
    fact = CardFigures(income=9, saving=8, expense=7, per_day=6, balance=5)
    plan = CardFigures(income=1, saving=2, expense=3, per_day=4, balance=4)

    actual = plan_fact_delta(fact, plan)

    assert actual == {
        "fact": {"income": 9, "saving": 8, "expense": 7, "per_day": 6, "balance": 5},
        "plan": {"income": 1, "saving": 2, "expense": 3, "per_day": 4, "balance": 4},
        "delta": {
            "income": 8,
            "saving": -6,
            "expense": -4,
            "per_day": -2,
            "balance": 1,
        },
    }


def _figures_with_delta(cents):
    """Each row's fact and plan 0, and the same delta on all five."""
    rows = ("income", "expense", "saving", "per_day", "balance")
    return {
        "fact": dict.fromkeys(rows, 0),
        "plan": dict.fromkeys(rows, 0),
        "delta": dict.fromkeys(rows, cents),
    }


def _whole_but_per_day(whole, per_day):
    """Each Plan Card's value, in `plan_cards`' order: Per dieną, the fourth, reads
    one decimal, the others whole euros."""
    return [whole] * 3 + [per_day, whole]


@pytest.mark.parametrize(
    "cents, drawn",
    [
        pytest.param(
            19800,
            _whole_but_per_day(("+198", "gain"), ("+198,0", "gain")),
            id="gain",
        ),
        pytest.param(
            -211250,
            _whole_but_per_day(("-2.113", "loss"), ("-2.112,5", "loss")),
            id="loss",
        ),
        pytest.param(0, _whole_but_per_day(("0", ""), ("0,0", "")), id="zero"),
        # whole euros read 0,40 as 0, and 0 wears no sign; one decimal reads 0,4
        pytest.param(
            40, _whole_but_per_day(("0", ""), ("+0,4", "gain")), id="forty_cents"
        ),
        pytest.param(
            -60,
            _whole_but_per_day(("-1", "loss"), ("-0,6", "loss")),
            id="over_half_a_euro",
        ),
    ],
)
def test_a_plan_cards_delta_wears_the_sign_of_the_figure_it_draws(cents, drawn):
    cards = plan_cards(_figures_with_delta(cents))

    assert [(card.delta, card.sign) for card in cards] == drawn


# Per dieną's fact is an average, so its delta can hold a fraction of a cent
@given(cents=st.floats(min_value=-1e8, max_value=1e8))
@example(cents=0.6)
@example(cents=-40)
@example(cents=-0.4)
# one decimal reads 0,04 as 0,0, which wears no sign
@example(cents=-4)
def test_a_plan_cards_sign_is_the_one_its_drawn_delta_reads(cents):
    cards = plan_cards(_figures_with_delta(cents))
    read = {"+": "gain", "-": "loss"}

    assert [card.sign for card in cards] == [
        read.get(card.delta[0], "") for card in cards
    ]
    zero = _whole_but_per_day("0", "0,0")
    assert [card.delta == z for card, z in zip(cards, zero, strict=True)] == [
        not card.sign for card in cards
    ]


def test_plan_state(month_dto):
    plans = replace(
        month_dto.plans_data,
        savings=[{"month": m, "amount": 70} for m in PLAN_MONTHS],
    )
    dto = replace(month_dto, plans_data=plans)

    actual = asdict(PlanasPresenter(2026, 4, dto, TODAY).plan_state)

    assert actual == {
        "income": 3000,
        "saving": 70,
        "expense": 2930,
        "per_day": 40,
        "balance": 1430,
    }


# April's days 2 to 30, with nothing spent after the 1st
TEORETICAL = [
    2620, 2580, 2540, 2500, 2460, 2420, 2380, 2340, 2300, 2260,
    2220, 2180, 2140, 2100, 2060, 2020, 1980, 1940, 1900, 1860,
    1820, 1780, 1740, 1700, 1660, 1620, 1580, 1540, 1500,
]  # fmt: skip
FULL = [
    70, 110, 150, 190, 230, 270, 310, 350, 390, 430,
    470, 510, 550, 590, 630, 670, 710, 750, 790, 830,
    870, 910, 950, 990, 1030, 1070, 1110, 1150, 1190,
]  # fmt: skip


# April's day plan is 40; the 1st spends 10 of it, no other day spends
SPENDING = [
    {
        "date": date(2026, 4, 1),
        "total": 10,
        "day": 30,
        "teoretical": 2660,
        "real": 2690,
        "full": 30,
    },
    *[
        {
            "date": date(2026, 4, day),
            "total": 0,
            "day": 40,
            "teoretical": teoretical,
            "real": 2690,
            "full": full,
        }
        for day, teoretical, full in zip(range(2, 31), TEORETICAL, FULL, strict=True)
    ],
]


@pytest.mark.parametrize(
    "presenter, read, expected",
    [
        pytest.param(
            DienosPresenter,
            lambda dienos: (
                dienos.plans.cell(InputRow.DAY_PLAN, 4),
                dienos.plans.cell(CalcRow.EXPENSES_FREE, 4),
            ),
            (40, 2700),
            id="plans",
        ),
        pytest.param(
            DienosPresenter,
            lambda dienos: dienos.spending.spending,
            SPENDING,
            id="spending",
        ),
        pytest.param(
            PlanasPresenter,
            lambda planas: planas.totals,
            {"income": 1000, "expense": 510, "saving": 50, "avg_per_day": 5},
            id="totals",
        ),
        pytest.param(
            PlanasPresenter,
            lambda planas: planas.charts.build_plan_chart()["fact"],
            [
                {"y": 500, "target": 0, "state": "over"},
                {"y": 50, "target": 0, "state": "over"},
                {"y": 10, "target": 100, "state": "within"},
            ],
            id="charts",
        ),
    ],
)
def test_a_presenter_reads_the_month(month_dto, presenter, read, expected):
    assert read(presenter(2026, 4, month_dto, TODAY)) == expected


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
    main_user.year, main_user.month = 2003, 3
    DayPlanFactory(year=2003, month=3, price=day_plan)
    for day, price in expenses.items():
        ExpenseFactory(date=date(2003, 3, day), price=price)

    rows = load_days(main_user, date(2003, 3, 31))["day_table"]["expenses"]

    assert (
        [row.date.day for row in rows if row.over_plan],
        [row.date.day for row in rows if row.behind_plan],
    ) == (over_plan, behind_plan)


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

    rows = load_days(main_user, today)["day_table"]["expenses"]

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
    main_user.year, main_user.month = 2003, 3
    ExpenseTypeFactory(title="Food")
    ExpensePlanFactory(
        expense_type=ExpenseTypeFactory(title="Rent"), year=2003, month=3, price=7
    )

    actual = MonthDataProvider(main_user).planas_data()

    assert actual.targets == {"Food": 0, "Rent": 7, SAVINGS: 0}
