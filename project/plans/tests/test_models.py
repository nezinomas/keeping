import pytest
from django.db import IntegrityError, transaction
from django.db.models.signals import post_save
from factory.django import mute_signals

from ...expenses.tests.factories import ExpenseTypeFactory
from ...incomes.tests.factories import IncomeTypeFactory
from ...savings.tests.factories import SavingTypeFactory
from ..services.model_services import (
    DayPlanModelService,
    ExpensePlanModelService,
    IncomePlanModelService,
    MonthTargets,
    NecessaryPlanModelService,
    SavingPlanModelService,
)
from .factories import (
    PLAN_KINDS,
    DayPlanFactory,
    ExpensePlanFactory,
    IncomePlanFactory,
    NecessaryPlanFactory,
    SavingPlanFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def mute_my_signals():
    with mute_signals(post_save):
        yield


KINDS = [
    pytest.param(IncomePlanModelService, IncomePlanFactory, id="income"),
    pytest.param(ExpensePlanModelService, ExpensePlanFactory, id="expense"),
    pytest.param(SavingPlanModelService, SavingPlanFactory, id="saving"),
    pytest.param(DayPlanModelService, DayPlanFactory, id="day"),
    pytest.param(NecessaryPlanModelService, NecessaryPlanFactory, id="necessary"),
]


TYPED_KINDS = [
    pytest.param(
        IncomePlanModelService,
        IncomePlanFactory,
        IncomeTypeFactory,
        "income_type",
        ("Salary", "Bonus"),
        id="income",
    ),
    pytest.param(
        ExpensePlanModelService,
        ExpensePlanFactory,
        ExpenseTypeFactory,
        "expense_type",
        ("ZZZ", "AAA"),
        id="expense",
    ),
    pytest.param(
        SavingPlanModelService,
        SavingPlanFactory,
        SavingTypeFactory,
        "saving_type",
        ("ZZZ", "AAA"),
        id="saving",
    ),
]

SERVICES = [
    pytest.param(IncomePlanModelService, id="income"),
    pytest.param(ExpensePlanModelService, id="expense"),
    pytest.param(SavingPlanModelService, id="saving"),
    pytest.param(DayPlanModelService, id="day"),
    pytest.param(NecessaryPlanModelService, id="necessary"),
]


def month_targets(user, type_titles):
    return MonthTargets.for_month(
        type_titles=type_titles,
        expense_plans=ExpensePlanModelService(user).year(1999),
        necessary_plans=NecessaryPlanModelService(user).year(1999),
        saving_plans=SavingPlanModelService(user).year(1999),
        month=2,
    )


@pytest.mark.parametrize(
    "type_titles, with_savings, expect",
    [
        pytest.param(
            ["T1", "T2", "T3"],
            True,
            {"T1": 180, "T2": 200, "T3": 0, "savings": 340},
            id="with_savings",
        ),
        pytest.param(
            ["T1", "T2", "T3"],
            False,
            {"T1": 180, "T2": 200, "T3": 0, "savings": 0},
            id="no_savings",
        ),
        pytest.param([], True, {"savings": 340}, id="types_not_asked_for"),
    ],
)
def test_month_targets(main_user, type_titles, with_savings, expect):
    t1 = ExpenseTypeFactory(title="T1")
    t2 = ExpenseTypeFactory(title="T2")
    t3 = ExpenseTypeFactory(title="T3")

    ExpensePlanFactory(year=1999, month=2, expense_type=t1, price=100)
    NecessaryPlanFactory(year=1999, month=2, expense_type=t1, title="A", price=50)
    NecessaryPlanFactory(year=1999, month=2, expense_type=t1, title="B", price=30)
    NecessaryPlanFactory(year=1999, month=2, expense_type=t2, price=200)
    ExpensePlanFactory(year=1999, month=1, expense_type=t3, price=999)
    ExpensePlanFactory(year=1999, month=3, expense_type=t3, price=999)
    if with_savings:
        SavingPlanFactory(year=1999, month=1, price=999)
        SavingPlanFactory(year=1999, month=2, saving_type__title="AAA", price=300)
        SavingPlanFactory(year=1999, month=2, saving_type__title="ZZZ", price=40)
        SavingPlanFactory(year=1999, month=3, price=999)

    actual = month_targets(main_user, type_titles)

    assert actual == expect


@pytest.mark.parametrize("service, factory", KINDS)
def test_plan_year(main_user, second_user, service, factory):
    factory(year=1999, month=1, price=1)
    factory(year=1999, month=2, price=2)
    factory(year=1974, month=3, price=3)
    factory(year=1999, month=4, price=4, journal=second_user.journal)

    actual = service(main_user).year(1999)

    assert list(actual.values_list("year", "month", "price", "journal")) == [
        (1999, 1, 1, main_user.journal.pk),
        (1999, 2, 2, main_user.journal.pk),
    ]


# per kind: a category, February's Plans (each over that category), their sum
SUMMED = {
    IncomePlanFactory: (
        {"income_type__title": "AAA"},
        [{"price": 2}, {"price": 2, "income_type__title": "ZZZ"}],
        4,
    ),
    ExpensePlanFactory: (
        {"expense_type__title": "AAA"},
        [
            {"price": 2},
            {
                "price": 4,
                "expense_type__title": "ZZZ",
                "expense_type__necessary": True,
            },
        ],
        6,
    ),
    SavingPlanFactory: (
        {"saving_type__title": "AAA"},
        [{"price": 2}, {"price": 2, "saving_type__title": "ZZZ"}],
        4,
    ),
    DayPlanFactory: ({}, [{"price": 2}], 2),
    NecessaryPlanFactory: (
        {"expense_type__title": "AAA", "title": "A"},
        [{"price": 2}, {"price": 2, "expense_type__title": "ZZZ"}],
        4,
    ),
}


@pytest.mark.parametrize("service, factory", KINDS)
def test_summed_by_month(main_user, second_user, service, factory):
    category, february, expect = SUMMED[factory]
    for plan in february:
        factory(year=1999, month=2, **(category | plan))
    factory(year=1999, month=1, price=1, **category)
    factory(year=1974, month=1, price=100, **category)
    factory(year=1999, month=1, price=1000, journal=second_user.journal, **category)

    actual = list(service(main_user).summed_by_month(1999))

    assert actual == [{"month": 1, "amount": 1}, {"month": 2, "amount": expect}]


@pytest.mark.parametrize(
    "service, factory, field, first, last",
    [
        (IncomePlanModelService, IncomePlanFactory, "income_type__title", "A", "Z"),
        (ExpensePlanModelService, ExpensePlanFactory, "expense_type__title", "A", "Z"),
        (SavingPlanModelService, SavingPlanFactory, "saving_type__title", "A", "Z"),
        (DayPlanModelService, DayPlanFactory, "year", 1974, 1999),
        (NecessaryPlanModelService, NecessaryPlanFactory, "year", 1974, 1999),
    ],
    ids=["income", "expense", "saving", "day", "necessary"],
)
def test_plan_items(main_user, second_user, service, factory, field, first, last):
    listed_last = factory(**{field: last})
    listed_first = factory(**{field: first})
    factory(journal=second_user.journal, **{field: first})

    actual = service(main_user).items()

    assert list(actual) == [listed_first, listed_last]


@pytest.mark.parametrize("service, factory, type_factory, field, titles", TYPED_KINDS)
def test_typed_plan_pivot_table(
    main_user, service, factory, type_factory, field, titles
):
    first = type_factory(title=titles[0])
    second = type_factory(title=titles[1])

    factory(year=1999, month=1, price=1, **{field: first})
    factory(year=1999, month=2, price=2, **{field: first})
    factory(year=1999, month=12, price=5, **{field: second})
    factory(year=2027, month=1, price=9, **{field: first})

    actual = service(main_user).pivot_table(year=1999)

    assert actual == {second: {12: 5}, first: {1: 1, 2: 2}}


@pytest.mark.parametrize(
    "factory, columns",
    [
        (IncomePlanFactory, ["year", "month", "income_type_id", "journal_id"]),
        (ExpensePlanFactory, ["year", "month", "expense_type_id", "journal_id"]),
        (SavingPlanFactory, ["year", "month", "saving_type_id", "journal_id"]),
        (DayPlanFactory, ["year", "month", "journal_id"]),
        (
            NecessaryPlanFactory,
            ["year", "month", "title", "expense_type_id", "journal_id"],
        ),
    ],
    ids=["IncomePlan", "ExpensePlan", "SavingPlan", "DayPlan", "NecessaryPlan"],
)
def test_plan_row_cannot_be_stored_twice(factory, columns):
    plan = factory()
    names = ", ".join(f"{plan._meta.db_table}.{column}" for column in columns)
    plan.pk = None  # save() then inserts a second row

    with (
        pytest.raises(IntegrityError, match=f"^UNIQUE constraint failed: {names}$"),
        transaction.atomic(),
    ):
        plan.save()


@pytest.mark.parametrize(
    "read, expect",
    [
        pytest.param(
            lambda service: service.everyday_by_month(1999),
            [{"month": 1, "amount": 1}, {"month": 2, "amount": 4}],
            id="everyday",
        ),
        pytest.param(
            lambda service: service.necessary_by_month(1999),
            [{"month": 1, "amount": 8}, {"month": 2, "amount": 32}],
            id="necessary",
        ),
    ],
)
def test_expense_sums_are_split_by_necessity(main_user, second_user, read, expect):
    everyday = [ExpenseTypeFactory(title=title) for title in ("AAA", "ZZZ")]
    necessary = [
        ExpenseTypeFactory(title=title, necessary=True) for title in ("BBB", "XXX")
    ]
    for first, second, january_price, february_price in (
        (*everyday, 1, 2),
        (*necessary, 8, 16),
    ):
        ExpensePlanFactory(year=1999, month=1, price=january_price, expense_type=first)
        ExpensePlanFactory(year=1999, month=2, price=february_price, expense_type=first)
        ExpensePlanFactory(
            year=1999, month=2, price=february_price, expense_type=second
        )
        ExpensePlanFactory(year=1974, month=1, price=100, expense_type=first)
        ExpensePlanFactory(
            year=1999,
            month=1,
            price=1000,
            expense_type=first,
            journal=second_user.journal,
        )

    actual = list(read(ExpensePlanModelService(main_user)))

    assert actual == expect


@pytest.mark.parametrize(
    "read",
    [
        pytest.param(lambda service: service.year(1999), id="year"),
        pytest.param(lambda service: service.items(), id="items"),
    ],
)
def test_expense_read_query_count(main_user, django_assert_num_queries, read):
    ExpensePlanFactory(year=1999, expense_type=ExpenseTypeFactory(title="AAA"))
    ExpensePlanFactory(year=1999, expense_type=ExpenseTypeFactory(title="ZZZ"))

    with django_assert_num_queries(1):
        plans = read(ExpensePlanModelService(main_user))
        titles = [plan.expense_type.title for plan in plans]

    assert titles == ["AAA", "ZZZ"]


def test_day_pivot_table(main_user):
    DayPlanFactory(year=1999, month=2, price=22)
    DayPlanFactory(year=1999, month=12, price=222)

    actual = DayPlanModelService(main_user).pivot_table(1999)

    assert actual == {"Dienai": {2: 22, 12: 222}}


@pytest.mark.parametrize("service", SERVICES)
def test_summed_by_month_joins_no_table(main_user, service):
    sql = str(service(main_user).summed_by_month(1999).query)

    assert "JOIN" not in sql


@pytest.mark.parametrize("service", SERVICES)
def test_plans_do_not_join_the_journal(main_user, service):
    sql = str(service(main_user).items().query)

    assert "journals_journal" not in sql


@pytest.mark.parametrize("kind", PLAN_KINDS, ids=lambda k: k.model.__name__)
@pytest.mark.parametrize("column", ["price", "month"])
def test_plan_row_cannot_store_null(kind, column):
    name = f"{kind.model._meta.db_table}.{column}"

    with (
        pytest.raises(IntegrityError, match=f"^NOT NULL constraint failed: {name}$"),
        transaction.atomic(),
    ):
        kind.factory(**{column: None})
