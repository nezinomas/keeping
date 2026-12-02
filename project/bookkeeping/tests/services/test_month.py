from dataclasses import asdict, replace
from datetime import date

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from ....core.lib.table_columns import SAVINGS, TOTAL
from ....core.tests.utils import DAY_FIGURE_CENTS, drawn_euros
from ....expenses.tests.factories import ExpenseTypeFactory
from ....plans.lib.calc_day_sum import CalcRow, DataDto, InputRow
from ....plans.tests.factories import ExpensePlanFactory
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
# each EDGES edge, crossed by a cent
@example(fact=35000, plan=35000, more=1)
@example(fact=10000, plan=10000, more=1)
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
    assert facts == sorted(facts, reverse=True)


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


# the delta is the drawn figures' difference in cents: Per dieną one decimal, the rest
# whole euros (the cents' would be 10001, -5049, 9999, 1692, -10001)
def test_plan_fact_delta():
    fact = CardFigures(
        income=100050, saving=5049, expense=10050, per_day=3154, balance=10049
    )
    plan = CardFigures(
        income=90049, saving=0, expense=20049, per_day=4846, balance=20050
    )

    actual = plan_fact_delta(fact, plan)

    assert actual == {
        "fact": asdict(fact),
        "plan": asdict(plan),
        "delta": {
            "income": 10100,
            "saving": -5000,
            "expense": 9900,
            "per_day": 1700,
            "balance": -10100,
        },
    }


# the Plan Cards' rows, in `plan_cards`' order
PLAN_CARD_ROWS = ("income", "expense", "saving", "per_day", "balance")


def _figures_with_delta(cents):
    """Each row's fact and plan 0, and the same delta on all five."""
    return {
        "fact": dict.fromkeys(PLAN_CARD_ROWS, 0),
        "plan": dict.fromkeys(PLAN_CARD_ROWS, 0),
        "delta": dict.fromkeys(PLAN_CARD_ROWS, cents),
    }


def _whole_but_per_day(whole, per_day):
    """Each Plan Card's value, in `plan_cards`' order: Per dieną, the fourth, reads
    one decimal, the others whole euros."""
    return [per_day if row == "per_day" else whole for row in PLAN_CARD_ROWS]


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


# `plan_cards` draws any delta it is handed, a fraction of a cent too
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


# fact − plan on these rows, plan − fact on the others: above zero is the good side
FACT_LESS_PLAN = {"income", "balance"}


def _plan_cards_of(row, fact, plan):
    """The Plan Cards with `row`'s fact and plan as given, the other rows' 0."""
    facts = dict.fromkeys(PLAN_CARD_ROWS, 0) | {row: fact}
    plans = dict.fromkeys(PLAN_CARD_ROWS, 0) | {row: plan}
    return plan_cards(plan_fact_delta(CardFigures(**facts), CardFigures(**plans)))


@pytest.mark.parametrize(
    "row, fact, plan, drawn",
    [
        pytest.param(
            "per_day", 3154, 4846, ("31,5", "planas 48,5", "+17,0"), id="per_day"
        ),
        # the cents' delta, 0,01 €, reads 0,0; the drawn figures differ by 0,1
        pytest.param(
            "per_day",
            2504,
            2505,
            ("25,0", "planas 25,1", "+0,1"),
            id="per_day_cents_read_zero",
        ),
        pytest.param(
            "expense", 10050, 20049, ("101", "planas 200", "+99"), id="whole_euros"
        ),
    ],
)
def test_a_plan_cards_delta_is_its_drawn_figures_difference(row, fact, plan, drawn):
    card = _plan_cards_of(row, fact, plan)[PLAN_CARD_ROWS.index(row)]

    assert (card.value, card.note, card.delta) == drawn


@given(
    row=st.sampled_from(PLAN_CARD_ROWS), fact=DAY_FIGURE_CENTS, plan=DAY_FIGURE_CENTS
)
# a tenth apart from whole euros: 10,4 and 12,6 draw +2,2, where 10 and 13 read 3
@example(row="per_day", fact=1040, plan=1260)
# each row turned its own way
@example(row="income", fact=10050, plan=20049)
@example(row="saving", fact=10050, plan=20049)
@example(row="balance", fact=10050, plan=20049)
def test_a_plan_cards_three_figures_add_up(row, fact, plan):
    card = _plan_cards_of(row, fact, plan)[PLAN_CARD_ROWS.index(row)]
    difference = drawn_euros(card.note) - drawn_euros(card.value)
    if row in FACT_LESS_PLAN:
        difference = -difference

    assert drawn_euros(card.delta) == difference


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
    "savings, presenter, read, expected",
    [
        pytest.param(
            [],
            DienosPresenter,
            lambda dienos: (
                dienos.plans.cell(InputRow.DAY_PLAN, 4),
                dienos.plans.cell(CalcRow.EXPENSES_FREE, 4),
            ),
            (40, 2700),
            id="plans",
        ),
        pytest.param(
            [],
            DienosPresenter,
            lambda dienos: dienos.spending.spending,
            SPENDING,
            id="spending",
        ),
        pytest.param(
            [],
            PlanasPresenter,
            lambda planas: planas.totals,
            {"income": 1000, "expense": 510, "saving": 50, "avg_per_day": 5},
            id="totals",
        ),
        # the expenses' plan is the incomes' less the savings'
        pytest.param(
            [{"month": m, "amount": 70} for m in PLAN_MONTHS],
            PlanasPresenter,
            lambda planas: asdict(planas.plan_state),
            {
                "income": 3000,
                "saving": 70,
                "expense": 2930,
                "per_day": 40,
                "balance": 1430,
            },
            id="plan_state",
        ),
    ],
)
def test_a_presenter_reads_the_month(month_dto, savings, presenter, read, expected):
    dto = replace(month_dto, plans_data=replace(month_dto.plans_data, savings=savings))

    assert read(presenter(2026, 4, dto, TODAY)) == expected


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
