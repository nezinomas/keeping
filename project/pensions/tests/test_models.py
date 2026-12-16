from datetime import date

import pytest
import time_machine
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext

from ...bookkeeping.tests.factories import PensionWorthFactory
from ..models import Pension, PensionBalance, PensionType
from ..services.model_services import (
    PensionBalanceModelService,
    PensionModelService,
    PensionTypeModelService,
)
from .factories import PensionBalanceFactory, PensionFactory, PensionTypeFactory

pytestmark = pytest.mark.django_db


def test_pension_str_names_its_date_and_fund():
    pension = PensionFactory.build(
        date=date(1999, 2, 3), pension_type=PensionTypeFactory.build(title="Fund")
    )

    assert str(pension) == "1999-02-03: Fund"


@pytest.mark.parametrize(
    "read",
    [
        pytest.param(
            lambda user: list(PensionTypeModelService(user).items()),
            id="pension_type",
        ),
        pytest.param(
            lambda user: [p.pension_type for p in PensionModelService(user).objects],
            id="pension",
        ),
        pytest.param(
            lambda user: [
                b.pension_type for b in PensionBalanceModelService(user).year(1999)
            ],
            id="pension_balance",
        ),
    ],
)
def test_pensions_services_read_only_their_journal(main_user, second_user, read):
    for user, title in ((main_user, "T1"), (second_user, "T2")):
        PensionFactory(
            pension_type=PensionTypeFactory(title=title, journal=user.journal)
        )

    actual = [[t.title for t in read(user)] for user in (main_user, second_user)]

    assert actual == [["T1"], ["T2"]]


@pytest.mark.parametrize(
    "first, second",
    [
        pytest.param("T1", "T1", id="title"),
        pytest.param("Būstas", "Bustas", id="slug"),
    ],
)
def test_pension_type_unique_for_journal(main_user, first, second):
    PensionType.objects.create(title=first, journal=main_user.journal)

    with pytest.raises(
        IntegrityError,
        match=r"UNIQUE constraint failed: "
        r"pensions_pensiontype\.journal_id, pensions_pensiontype\.slug",
    ):
        PensionType.objects.create(title=second, journal=main_user.journal)


def test_pension_type_unique_for_journals(main_user, second_user):
    PensionType.objects.create(title="T1", journal=main_user.journal)
    PensionType.objects.create(title="T1", journal=second_user.journal)

    actual = PensionType.objects.filter(title="T1").order_by("pk")

    assert [t.journal for t in actual] == [main_user.journal, second_user.journal]


def test_pension_price_and_fee_default_to_zero():
    t = PensionTypeFactory()

    p = Pension.objects.create(date=date(1999, 1, 1), pension_type=t)

    actual = Pension.objects.get(pk=p.pk)

    assert actual.price == 0
    assert actual.fee == 0


PENSION_ROWS = [(1974, 125, 0), (1974, 225, 25), (1999, 225, 0), (1999, 225, 5)]


@pytest.mark.parametrize(
    "read, expect",
    [
        pytest.param(lambda s: s.items(), PENSION_ROWS, id="items"),
        pytest.param(lambda s: s.year(1999), PENSION_ROWS[2:], id="year"),
    ],
)
def test_pension_reads(main_user, read, expect):
    fund = PensionTypeFactory(title="Fund")
    for year, price, fee in PENSION_ROWS:
        PensionFactory(date=date(year, 1, 1), price=price, fee=fee, pension_type=fund)

    actual = read(PensionModelService(main_user))

    assert sorted((p.date.year, p.price, p.fee) for p in actual) == expect


def _funds_with_a_pension(start, stop):
    for i in range(start, stop):
        PensionFactory(pension_type=PensionTypeFactory(title=f"T{i}"))


@pytest.mark.parametrize(
    "read, rows_per_fund",
    [
        pytest.param(lambda user: PensionModelService(user).items(), 1, id="items"),
        pytest.param(lambda user: PensionModelService(user).year(1999), 1, id="year"),
        pytest.param(
            lambda user: PensionBalanceModelService(user).items(),
            2,
            id="balance_items",
        ),
    ],
)
def test_pension_reads_cost_one_query_for_two_funds_as_for_six(
    main_user, read, rows_per_fund
):
    reads = []
    for start, stop in ((0, 2), (2, 6)):
        _funds_with_a_pension(start, stop)
        with CaptureQueriesContext(connection) as ctx:
            titles = [row.pension_type.title for row in read(main_user)]
        reads.append((len(titles), len(ctx)))

    assert reads == [(2 * rows_per_fund, 1), (6 * rows_per_fund, 1)]


def _create(funds):
    PensionFactory(pension_type=funds["P"], price=100, fee=1)


def _update_price(funds):
    pension = PensionFactory(pension_type=funds["P"], price=100, fee=1)

    pension = Pension.objects.get(pk=pension.pk)
    pension.price = 101
    pension.save()


def _save_unchanged(funds):
    pension = PensionFactory(pension_type=funds["P"], price=10, fee=2)

    Pension.objects.get(pk=pension.pk).save()


def _move_to_another_fund(funds):
    pension = PensionFactory(pension_type=funds["P"], price=10, fee=2)

    pension = Pension.objects.get(pk=pension.pk)
    pension.pension_type = funds["P_New"]
    pension.save()


def _create_after_balances_are_gone(funds):
    PensionFactory(pension_type=funds["P"], price=100, fee=1)
    PensionBalance.objects.all().delete()

    PensionFactory(pension_type=funds["P"], price=100, fee=1)


def _delete_one_of_two(funds):
    PensionFactory(pension_type=funds["P"], price=100, fee=1)
    pension = PensionFactory(pension_type=funds["P"], price=15, fee=1)

    Pension.objects.get(pk=pension.pk).delete()


def _delete_the_only(funds):
    pension = PensionFactory(pension_type=funds["P"], price=15, fee=1)

    Pension.objects.get(pk=pension.pk).delete()


@pytest.mark.parametrize(
    "act, expect",
    [
        pytest.param(_create, [("P", 0, 0, 100, 1)], id="new"),
        pytest.param(_update_price, [("P", 0, 0, 101, 1)], id="update"),
        pytest.param(_save_unchanged, [("P", 0, 0, 10, 2)], id="nothing_changed"),
        pytest.param(
            _move_to_another_fund, [("P_New", 0, 0, 10, 2)], id="changed_pension_type"
        ),
        pytest.param(
            _create_after_balances_are_gone, [("P", 0, 0, 200, 2)], id="first_record"
        ),
        pytest.param(_delete_one_of_two, [("P", 0, 0, 100, 1)], id="delete_one"),
        pytest.param(_delete_the_only, [], id="delete_the_only"),
    ],
)
def test_a_pension_change_rewrites_its_year_balance(main_user, act, expect):
    act({title: PensionTypeFactory(title=title) for title in ("P", "P_New")})

    actual = PensionBalanceModelService(main_user).year(1999)

    assert [
        (b.pension_type.title, b.past_amount, b.past_fee, b.incomes, b.fee)
        for b in actual
    ] == expect


def test_pension_post_save_different_types():
    t1 = PensionTypeFactory(title="1")
    t2 = PensionTypeFactory(title="2")

    PensionFactory(pension_type=t1, price=150, fee=15, date=date(1999, 1, 1))
    PensionFactory(pension_type=t2, price=250, fee=25, date=date(1999, 1, 1))

    actual = Pension.objects.order_by("pension_type__title")
    assert [(p.pension_type.title, p.price) for p in actual] == [("1", 150), ("2", 250)]

    actual = PensionBalance.objects.order_by("year", "pension_type__title")
    assert [(a.year, a.pension_type.title, a.incomes, a.fee) for a in actual] == [
        (1999, "1", 150, 15),
        (1999, "2", 250, 25),
        (2000, "1", 150, 15),
        (2000, "2", 250, 25),
    ]


def test_pension_update_post_save_count_queries(django_assert_max_num_queries):
    PensionFactory()

    obj = Pension.objects.first()
    with django_assert_max_num_queries(12):
        obj.price = 2
        obj.save()

    actual = PensionBalance.objects.last()
    assert actual.incomes == 2


def test_pension_balance_year(main_user):
    PensionBalanceFactory(year=1998)
    balance = PensionBalanceFactory(year=1999)
    PensionBalanceFactory(year=2000)

    actual = PensionBalanceModelService(main_user).year(1999)

    assert list(actual) == [balance]


def one_fund_carried_a_year():
    PensionFactory(price=1, fee=0)
    PensionFactory(price=2, fee=0)
    PensionWorthFactory(pension_type=PensionType.objects.get(), price=5)


def two_funds_of_a_year():
    # every fund before any balance row: a fund's save re-syncs the table
    funds = {title: PensionTypeFactory(title=title) for title in ("A", "B")}
    for title, figure in (("A", 1), ("B", 10)):
        PensionBalanceFactory(
            pension_type=funds[title],
            incomes=figure,
            profit_sum=2 * figure,
            market_value=3 * figure,
            fee=4 * figure,
        )


@time_machine.travel("1999-1-1")
@pytest.mark.parametrize(
    "seed, expect",
    [
        pytest.param(
            one_fund_carried_a_year,
            [
                {"year": 1999, "incomes": 3, "profit": 2, "total": 5, "fee": 0},
                {"year": 2000, "incomes": 3, "profit": 2, "total": 5, "fee": 0},
            ],
            id="one_fund_carried",
        ),
        pytest.param(
            two_funds_of_a_year,
            [{"year": 1999, "incomes": 11, "profit": 22, "total": 33, "fee": 44}],
            id="two_funds_summed",
        ),
    ],
)
def test_sum_by_year(main_user, seed, expect):
    seed()

    actual = list(PensionBalanceModelService(main_user).sum_by_year())

    assert actual == expect


def test_pension_balance_sorting(main_user):
    p1 = PensionTypeFactory(title="1")
    p2 = PensionTypeFactory(title="2")

    PensionBalanceFactory(year=2000, pension_type=p2)
    PensionBalanceFactory(year=1999, pension_type=p2)
    PensionBalanceFactory(year=2000, pension_type=p1)
    PensionBalanceFactory(year=1999, pension_type=p1)

    actual = PensionBalanceModelService(main_user).objects

    assert [(row.year, row.pension_type) for row in actual] == [
        (1999, p1),
        (1999, p2),
        (2000, p1),
        (2000, p2),
    ]


def test_pension_journal_is_its_types(second_user):
    journal = second_user.journal

    obj = PensionFactory.build(pension_type=PensionTypeFactory(journal=journal))

    assert obj.journal == journal
