from dataclasses import asdict, fields, replace
from datetime import date

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from ....core.lib.table_columns import SAVINGS, TOTAL
from ....core.tests.utils import DAY_FIGURE_CENTS, drawn_euros
from ....expenses.tests.factories import (
    ExpenseFactory,
    ExpenseNameFactory,
    ExpenseTypeFactory,
)
from ....plans.lib.calc_day_sum import DataDto
from ....plans.tests.factories import ExpensePlanFactory
from ....savings.tests.factories import SavingTypeFactory
from ...lib.make_dataframe import MakeDataFrame
from ...services.month.builders import (
    ChartBuilder,
    DayTableBuilder,
    plan_cards,
    plan_chart_state,
    plan_fact_delta,
)
from ...services.month.dtos import CardFigures, PlanasDTO
from ...services.month.presenters import (
    DienosPresenter,
    PlanasPresenter,
    load_plan,
)
from ...services.month.providers import MonthDataProvider
from ..helper import quiet_build
from ..signals.helpers import buy

PLAN_MONTHS = range(1, 13)
TODAY = date(2026, 4, 2)


def _april_dto():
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
            _food(1, 10),
            {"date": date(2026, 4, 1), "title": "Rent", "sum": 500, "exception_sum": 0},
        ],
        expense_types=["Food", "Rent"],
        necessary_expense_types=["Rent"],
        savings=[{"date": date(2026, 4, 1), "sum": 50, "title": "savings"}],
        plans_data=plans,
        targets={"Food": 100},
    )


@pytest.fixture(name="month_dto")
def fixture_month_dto():
    return _april_dto()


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


DAY_TABLE_EMPTY = {"A": 0, "B": 0, "total": 0, "savings": 0}
DAY_TABLE_FILLED = {2: {"A": 4, "total": 4}, 3: {"savings": 2}}


@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda builder: builder.table,
            [
                {
                    "date": date(1999, 3, day),
                    **DAY_TABLE_EMPTY,
                    **DAY_TABLE_FILLED.get(day, {}),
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
def test_day_table_builder(df_expense, df_saving, read, expected):
    assert read(DayTableBuilder(df_expense, df_saving)) == expected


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
    """Each Plan Card's `(delta, sign)` pair, or its delta alone, in `plan_cards`'
    order: Per dieną, the fourth, reads one decimal, the others whole euros."""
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


def _any_delta(test):
    """`test` over any delta `plan_cards` is handed, a fraction of a cent too."""
    test = example(cents=0.6)(test)
    test = example(cents=-40)(test)
    test = example(cents=-0.4)(test)
    # one decimal reads 0,04 as 0,0, which wears no sign
    test = example(cents=-4)(test)
    # a float too small for floatformat to round is drawn as 0, with no sign
    test = example(cents=1.925747028097564e-251)(test)
    test = example(cents=-1.925747028097564e-251)(test)
    return given(cents=st.floats(min_value=-1e8, max_value=1e8))(test)


@_any_delta
def test_a_plan_cards_sign_is_the_one_its_drawn_delta_reads(cents):
    cards = plan_cards(_figures_with_delta(cents))
    read = {"+": "gain", "-": "loss"}

    assert [card.sign for card in cards] == [
        read.get(card.delta[0], "") for card in cards
    ]


@_any_delta
def test_a_plan_card_wears_no_sign_on_a_delta_drawn_as_0(cents):
    cards = plan_cards(_figures_with_delta(cents))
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


# the cents' delta, 0,01 €, reads 0,0; the drawn figures differ by 0,1
def test_a_per_day_cards_delta_is_its_drawn_figures_difference():
    card = _plan_cards_of("per_day", 2504, 2505)[PLAN_CARD_ROWS.index("per_day")]

    assert (card.value, card.note, card.delta) == ("25,0", "planas 25,1", "+0,1")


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


# Food unplanned, Rent planned for March 2003, Tax necessary and unplanned
@pytest.mark.django_db
@pytest.mark.parametrize(
    "read, expected",
    [
        pytest.param(
            lambda planas: (
                sorted(planas.expense_types),
                sorted(planas.necessary_expense_types),
            ),
            (["Food", "Rent", "Tax"], ["Tax"]),
            id="the_necessary_types_apart",
        ),
        pytest.param(
            lambda planas: planas.targets,
            {"Food": 0, "Rent": 7, "Tax": 0, SAVINGS: 0},
            id="a_target_for_every_type_one_without_a_plan_too",
        ),
    ],
)
def test_provider_reads_the_months_expense_types(main_user, read, expected):
    main_user.year, main_user.month = 1999, 1
    ExpenseTypeFactory(title="Food")
    ExpenseTypeFactory(title="Tax", necessary=True)
    ExpensePlanFactory(
        expense_type=ExpenseTypeFactory(title="Rent"),
        year=2003,
        month=3,
        price=7,
    )

    assert read(MonthDataProvider(main_user, 2003, 3).planas_data()) == expected


# April's free money is 2700, its Day plan 40; Food spends 10 on the 1st
APRIL_PLAN = [2700 - 40 * day for day in range(1, 31)]
# 10 spent over 26 days, a fraction of a cent a day, for the 4 days left: 40/26
APRIL_PROJECTION = [{"x": 26, "y": 2690}, {"x": 30, "y": 2690 - 20 / 13}]
# every plan empty; the provider counts each month's days whatever the plans
NO_PLANS = replace(
    DataDto(**{field.name: [] for field in fields(DataDto)}),
    month_len=[{"month": m, "amount": 30} for m in PLAN_MONTHS],
)


def _food(day: int, cents: int) -> dict:
    """An April 2026 Food expense row, as the provider hands it."""
    return {
        "date": date(2026, 4, day),
        "title": "Food",
        "sum": cents,
        "exception_sum": 0,
    }


# today's fact and the projection read the last day drawn, not the 1st
FOOD_ON_THE_3RD = _food(3, 260)
# spent after today, the 26th: on no line
FOOD_AFTER_TODAY = _food(28, 300)


def _free_money(dto, today, expenses=()):
    dto = replace(dto, expenses=[*dto.expenses, *expenses])
    return PlanasPresenter(2026, 4, dto, today).free_money_chart


# each month's lines: today's draws its fact to today, a projection to the month's end
# and its day; a past one its whole fact; a coming one its plan alone
@pytest.mark.parametrize(
    "today, expenses, lines",
    [
        pytest.param(
            date(2026, 4, 26),
            [FOOD_ON_THE_3RD],
            {
                "plan": APRIL_PLAN,
                "fact": [2690] * 2 + [2430] * 24,
                # 270 spent over 26 days, for the 4 days left: 1080/26
                "projection": [{"x": 26, "y": 2430}, {"x": 30, "y": 2430 - 540 / 13}],
                "state": "today",
                "today": 26,
            },
            id="todays_month",
        ),
        pytest.param(
            date(2026, 4, 26),
            [FOOD_AFTER_TODAY],
            {
                "plan": APRIL_PLAN,
                "fact": [2690] * 26,
                "projection": APRIL_PROJECTION,
                "state": "today",
                "today": 26,
            },
            id="an_expense_after_today_is_not_drawn",
        ),
        # the month's 1st is today's month: 10 spent that day, 10 a day for the 29 left
        pytest.param(
            date(2026, 4, 1),
            [],
            {
                "plan": APRIL_PLAN,
                "fact": [2690],
                "projection": [{"x": 1, "y": 2690}, {"x": 30, "y": 2400}],
                "state": "today",
                "today": 1,
            },
            id="the_months_first_day",
        ),
        # nothing is left to project on the month's last day
        pytest.param(
            date(2026, 4, 30),
            [],
            {
                "plan": APRIL_PLAN,
                "fact": [2690] * 30,
                "projection": [],
                "state": "today",
                "today": 30,
            },
            id="the_months_last_day",
        ),
        # neither a past nor a coming month has a day
        pytest.param(
            date(2026, 5, 3),
            [],
            {
                "plan": APRIL_PLAN,
                "fact": [2690] * 30,
                "projection": [],
                "state": "past",
            },
            id="past_month",
        ),
        pytest.param(
            date(2026, 3, 31),
            [],
            {"plan": APRIL_PLAN, "fact": [], "projection": [], "state": "coming"},
            id="coming_month",
        ),
        # the 30th is April's last day: a coming month read as today projects
        # nothing, so it goes red by its today mark, not by an IndexError
        pytest.param(
            date(2026, 3, 30),
            [],
            {"plan": APRIL_PLAN, "fact": [], "projection": [], "state": "coming"},
            id="coming_month_on_a_day_it_has",
        ),
    ],
)
def test_planas_hands_the_free_money_chart_its_months_lines(
    month_dto, today, expenses, lines
):
    chart = _free_money(month_dto, today, expenses=expenses)

    assert {key: chart[key] for key in chart if not key.endswith("Title")} == lines


# April 1999 against April 1998: Rent is an Exception, Fuel is spent only last year,
# and each year spends Food on the 19th and the 20th; (date, type, cents, exception)
THIS_APRIL = [
    (date(1999, 4, 1), "Rent", 50000, True),
    (date(1999, 4, 19), "Food", 1000, False),
    (date(1999, 4, 20), "Food", 3000, False),
]
LAST_APRIL = [
    (date(1998, 4, 1), "Rent", 48000, True),
    (date(1998, 4, 10), "Fuel", 2500, False),
    (date(1998, 4, 19), "Food", 400, False),
    (date(1998, 4, 20), "Food", 600, False),
    (date(1998, 4, 25), "Fuel", 100, False),
]
THIS_APRIL_SAVED = [(date(1999, 4, 2), 7000)]
LAST_APRIL_SAVED = [(date(1998, 4, 5), 9000)]
BOTH_APRILS = (THIS_APRIL, THIS_APRIL_SAVED, LAST_APRIL, LAST_APRIL_SAVED)
APRIL_19 = date(1999, 4, 19)
MAY_3 = date(1999, 5, 3)
ROWS = ["Rent", "Taupymas", "Food", "Fuel"]
THIS_APRIL_TO_19 = [50000, 7000, 1000, 0]
LAST_APRIL_WHOLE = [48000, 9000, 1000, 2600]
APRIL_YEARS = {"year": 1999, "lastYearNumber": 1998}
# the legend's and the tooltip's names: today's month counts to its day and names the
# mark; a past or a coming month names each year alone
TO_APRIL_19 = {
    "thisYearTitle": "1999 iki 19 d.",
    "lastYearTitle": "1998 iki 19 d.",
    "wholeMonthTitle": "1998, visas mėnuo",
}
WHOLE_APRILS = {"thisYearTitle": "1999", "lastYearTitle": "1998"}
# a past or a coming month: last year's whole month on its bars, no mark
WHOLE_LAST_APRIL = {
    "categories": ROWS,
    "lastYear": LAST_APRIL_WHOLE,
    "lastYearWhole": [],
    **APRIL_YEARS,
    **WHOLE_APRILS,
}


def _seed_aprils(user, spent, saved):
    user.year, user.month = 1999, 4
    types = {
        title: ExpenseTypeFactory(title=title) for title in ("Rent", "Food", "Fuel")
    }
    with quiet_build(user):
        for day, title, cents, exception in spent:
            ExpenseFactory(
                date=day,
                expense_type=types[title],
                expense_name=ExpenseNameFactory(title=title, parent=types[title]),
                price=cents,
                exception=exception,
            )
        for day, cents in saved:
            buy(SavingTypeFactory(), cents, when=day)


def _plan_of_aprils(user, today, records):
    this_spent, this_saved, last_spent, last_saved = records
    _seed_aprils(user, [*this_spent, *last_spent], [*this_saved, *last_saved])
    return load_plan(user, 1999, 4, today)


# the Plan chart's rows, each year's cents over the span: today's month to today's day,
# last year's whole month its mark; a past month whole; a coming one, last year alone
@pytest.mark.django_db
@pytest.mark.parametrize(
    "today, records, chart",
    [
        pytest.param(
            APRIL_19,
            BOTH_APRILS,
            {
                "categories": ROWS,
                "thisYear": THIS_APRIL_TO_19,
                "lastYear": [48000, 9000, 400, 2500],
                "lastYearWhole": LAST_APRIL_WHOLE,
                "state": "today",
                "day": 19,
                **APRIL_YEARS,
                **TO_APRIL_19,
            },
            id="todays_month",
        ),
        pytest.param(
            MAY_3,
            BOTH_APRILS,
            {**WHOLE_LAST_APRIL, "thisYear": [50000, 7000, 4000, 0], "state": "past"},
            id="past_month",
        ),
        pytest.param(
            date(1999, 3, 31),
            BOTH_APRILS,
            {**WHOLE_LAST_APRIL, "thisYear": [], "state": "coming"},
            id="coming_month",
        ),
        # the Plan chart has no Taupymas row in a month with no Savings
        pytest.param(
            MAY_3,
            (THIS_APRIL, [], LAST_APRIL, LAST_APRIL_SAVED),
            {
                "categories": ["Rent", "Food", "Fuel"],
                "thisYear": [50000, 4000, 0],
                "lastYear": [48000, 1000, 2600],
                "lastYearWhole": [],
                "state": "past",
                **APRIL_YEARS,
                **WHOLE_APRILS,
            },
            id="no_savings_this_month",
        ),
        pytest.param(
            APRIL_19,
            (THIS_APRIL, THIS_APRIL_SAVED, [], []),
            {
                "categories": ROWS,
                "thisYear": THIS_APRIL_TO_19,
                "lastYear": [0, 0, 0, 0],
                "lastYearWhole": [0, 0, 0, 0],
                "state": "today",
                "day": 19,
                **APRIL_YEARS,
                **TO_APRIL_19,
            },
            id="nothing_last_year",
        ),
    ],
)
def test_planas_hands_the_last_year_chart_each_row_its_two_years(
    main_user, today, records, chart
):
    actual = _plan_of_aprils(main_user, today, records)

    assert actual.get("last_year_chart", {}) == chart


@pytest.mark.django_db
def test_planas_reads_a_leap_february_to_its_29th_as_todays_month(main_user):
    actual = load_plan(main_user, 2024, 2, date(2024, 2, 29))

    free_money, last_year = actual["free_money_chart"], actual["last_year_chart"]
    assert (free_money["state"], last_year["state"]) == ("today", "today")
    assert free_money["plan"] == free_money["fact"] == [0] * 29
    assert free_money["projection"] == []
    assert last_year["day"] == 29


@pytest.mark.django_db
def test_the_last_year_charts_bars_count_what_the_plan_charts_fact_counts(main_user):
    actual = _plan_of_aprils(main_user, MAY_3, BOTH_APRILS)

    assert actual.get("last_year_chart", {}).get("thisYear") == [
        fact["y"] for fact in actual["plan_chart"]["fact"]
    ]


# the plan line falls by the Day plan a day, from the free money less one Day plan to
# the Residual (APRIL_PLAN, the Free money test's rows); flat with no Day plan, at 0
# with no plans
@pytest.mark.parametrize(
    "plans_data, line",
    [
        pytest.param(
            replace(
                _april_dto().plans_data,
                per_day=[{"month": m, "amount": 0} for m in PLAN_MONTHS],
            ),
            [2700] * 30,
            id="no_day_plan_draws_it_flat",
        ),
        pytest.param(NO_PLANS, [0] * 30, id="no_plans_at_all_at_0"),
    ],
)
def test_the_free_money_charts_plan_line_by_its_plans(month_dto, plans_data, line):
    dto = replace(month_dto, plans_data=plans_data)

    assert _free_money(dto, date(2026, 5, 3))["plan"] == line


# each drawn day's fact less its plan is the Day table's Likutis for that day
@given(
    today=st.integers(1, 30),
    spent=st.lists(st.integers(0, 5000), min_size=30, max_size=30),
)
@example(today=1, spent=[0] * 30)
@example(today=30, spent=[5000] * 30)
@settings(max_examples=20)
def test_the_free_money_charts_gap_is_each_days_likutis(today, spent):
    expenses = [_food(day, cents) for day, cents in enumerate(spent, start=1)]
    presenter = PlanasPresenter(
        2026, 4, replace(_april_dto(), expenses=expenses), date(2026, 4, today)
    )
    chart = presenter.free_money_chart
    likutis = [row["full"] for row in presenter.spending.spending]

    assert [
        fact - plan for fact, plan in zip(chart["fact"], chart["plan"], strict=False)
    ] == likutis[:today]
