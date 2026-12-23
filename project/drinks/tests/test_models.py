from datetime import date
from operator import attrgetter, methodcaller

import pytest
from django.core.validators import ValidationError
from django.db import IntegrityError, transaction

from ...core.tests.utils import at_least, at_most
from ...users.tests.factories import UserFactory
from ..models import DrinkTarget
from ..services.model_services import DrinkModelService, DrinkTargetModelService
from .factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "factory, service, read, mine, theirs",
    [
        pytest.param(
            DrinkFactory,
            DrinkModelService,
            attrgetter("objects"),
            {},
            {},
            id="drink_objects",
        ),
        pytest.param(
            DrinkFactory,
            DrinkModelService,
            methodcaller("items"),
            {},
            {},
            id="drink_items",
        ),
        pytest.param(
            DrinkFactory,
            DrinkModelService,
            methodcaller("year", 1999),
            {"date": date(1999, 3, 1)},
            {"date": date(1999, 3, 1)},
            id="drink_year",
        ),
        pytest.param(
            DrinkTargetFactory,
            DrinkTargetModelService,
            attrgetter("objects"),
            {},
            {},
            id="target_objects",
        ),
        pytest.param(
            DrinkTargetFactory,
            DrinkTargetModelService,
            methodcaller("items"),
            {"year": 1999},
            {"year": 2000},
            id="target_items",
        ),
        pytest.param(
            DrinkTargetFactory,
            DrinkTargetModelService,
            methodcaller("year", 1999),
            {"year": 1999},
            {"year": 1999},
            id="target_year",
        ),
    ],
)
def test_service_reads_only_own_rows(
    factory, service, read, mine, theirs, main_user, second_user
):
    own = factory(user=main_user, **mine)
    factory(user=second_user, **theirs)

    actual = read(service(main_user))

    assert list(actual) == [own]


@pytest.mark.parametrize("service", [DrinkModelService, DrinkTargetModelService])
def test_services_join_nothing(service, main_user):
    sql = str(service(main_user).items().query)

    assert "JOIN" not in sql


@pytest.mark.parametrize(
    "drink_type, stdav, expect",
    [
        ("beer", 2.5, "500ml"),
        ("wine", 8, "750ml"),
        ("vodka", 40, "1000ml"),
        ("stdav", 1.0, "1.0"),
    ],
)
def test_drink_str(drink_type, stdav, expect):
    p = DrinkFactory(date=date(1999, 1, 1), stdav=stdav, option=drink_type)

    p.full_clean()

    assert str(p) == f"1999-01-01, {drink_type}, {expect}"


def test_drink_order(main_user):
    DrinkFactory(date=date(1999, 1, 1))
    DrinkFactory(date=date(1999, 12, 1))

    actual = DrinkModelService(main_user).year(1999)

    assert [row.date for row in actual] == [date(1999, 12, 1), date(1999, 1, 1)]


SUMS = [
    pytest.param(
        methodcaller("sum_by_year", date(2000, 12, 31)),
        [{"year": 1999}, {"year": 2000}],
        [6.5, 2.5],
        # no servings: no reader of a year's sum counts pieces
        {"beer": [{}, {}], "wine": [{}, {}], "vodka": [{}, {}], "stdav": [{}, {}]},
        id="year",
    ),
    # January's two drinking days sum into one month
    pytest.param(
        methodcaller("sum_by_month", 1999),
        [{"date": date(1999, 1, 1)}, {"date": date(1999, 2, 1)}],
        [3.5, 3.0],
        {
            "beer": [{"qty": 1.4}, {"qty": 1.2}],
            "wine": [{"qty": 0.4375}, {"qty": 0.375}],
            "vodka": [{"qty": 0.0875}, {"qty": 0.075}],
            "stdav": [{"qty": 3.5}, {"qty": 3.0}],
        },
        id="month",
    ),
    # only another user drank in 1998
    pytest.param(
        methodcaller("sum_by_month", 1998),
        [],
        [],
        {"beer": [], "wine": [], "vodka": [], "stdav": []},
        id="month-none-mine",
    ),
    pytest.param(
        methodcaller("sum_by_day", 1999),
        [
            {"date": date(1999, 1, 1)},
            {"date": date(1999, 1, 15)},
            {"date": date(1999, 2, 1)},
        ],
        [2.5, 1.0, 3.0],
        {
            "beer": [{"qty": 1.0}, {"qty": 0.4}, {"qty": 1.2}],
            "wine": [{"qty": 0.3125}, {"qty": 0.125}, {"qty": 0.375}],
            "vodka": [{"qty": 0.0625}, {"qty": 0.025}, {"qty": 0.075}],
            "stdav": [{"qty": 2.5}, {"qty": 1.0}, {"qty": 3.0}],
        },
        id="day",
    ),
]
DRINK_TYPES = ["beer", "wine", "vodka", "stdav"]


@pytest.fixture(name="drink_sums", scope="module")
def fixture_drink_sums(django_db_setup, draw_once):
    with draw_once(date(1999, 1, 1)) as (user, _):
        DrinkFactory(user=user, date=date(1999, 1, 1), stdav=1.0, option="beer")
        DrinkFactory(user=user, date=date(1999, 1, 1), stdav=1.5, option="beer")
        DrinkFactory(user=user, date=date(1999, 1, 15), stdav=1.0, option="beer")
        DrinkFactory(user=user, date=date(2000, 1, 1), stdav=1.5, option="beer")
        DrinkFactory(user=user, date=date(1999, 2, 1), stdav=2.0, option="beer")
        DrinkFactory(user=user, date=date(1999, 2, 1), stdav=1.0, option="beer")
        DrinkFactory(user=user, date=date(2000, 2, 1), stdav=1.0, option="beer")
        other = UserFactory(username="X", email="x@x.xx")
        DrinkFactory(user=other, date=date(1998, 1, 1), stdav=1.5, option="beer")

        sums = {}
        for drink_type in DRINK_TYPES:
            user.drink_type = drink_type
            user.save()
            for row in SUMS:
                read = row.values[0]
                sums[read, drink_type] = list(read(DrinkModelService(user)))

        return sums


@pytest.mark.parametrize("drink_type", DRINK_TYPES)
@pytest.mark.parametrize("read, periods, stdav, servings", SUMS)
@pytest.mark.no_main_user
def test_drink_sums(drink_sums, read, periods, stdav, servings, drink_type):
    actual = drink_sums[read, drink_type]

    assert actual == [
        {**period, "stdav": total, **{k: pytest.approx(v) for k, v in qty.items()}}
        for period, total, qty in zip(periods, stdav, servings[drink_type], strict=True)
    ]


def test_drink_target_str():
    actual = DrinkTargetFactory(year=1999, quantity=100, drink_type="beer")

    assert str(actual) == "1999: 100.0"


BELOW_THE_FLOOR = at_least(1974)


@pytest.mark.parametrize(
    "year, message",
    [
        pytest.param(
            -2000,
            BELOW_THE_FLOOR,
            id="negative",
        ),
        pytest.param(1973, BELOW_THE_FLOOR, id="1973"),
        pytest.param(2051, at_most(2050), id="2051"),
    ],
)
def test_drink_target_year_is_refused_outside_its_range(year, message, main_user):
    # a saved user: an unsaved one makes full_clean report `user` too, masking `year`
    actual = DrinkTargetFactory.build(year=year, user=main_user)

    with pytest.raises(ValidationError) as error:
        actual.full_clean()

    assert error.value.message_dict == {"year": [message]}


def test_drink_target_year_unique(main_user):
    # one target per year per user; SQLite names the columns, and `unique_together`
    # gives the constraint no name to match
    DrinkTargetFactory(year=1999, user=main_user)

    with (
        pytest.raises(
            IntegrityError,
            match=r"^UNIQUE constraint failed: drinks_drinktarget\.year, "
            r"drinks_drinktarget\.user_id$",
        ),
        transaction.atomic(),
    ):
        DrinkTargetFactory(year=1999, user=main_user)


@pytest.mark.parametrize(
    "drink_type, quantity, stdav",
    [
        ("beer", 500, 2.5),
        ("wine", 750, 8),
        ("vodka", 1000, 40),
        ("stdav", 10, 10),
    ],
)
def test_drink_target_save_convert_quantity(drink_type, quantity, stdav):
    obj = DrinkTargetFactory(quantity=quantity, drink_type=drink_type)

    actual = DrinkTarget.objects.get(pk=obj.pk)

    assert actual.quantity == stdav
