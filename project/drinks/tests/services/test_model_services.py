from datetime import date

import pytest

from ...lib.drink_quantity import DrinkQuantity
from ...services.model_services import (
    DrinkModelService,
    DrinkTargetDTO,
    DrinkTargetModelService,
    NoDrinkTarget,
)
from ..factories import DrinkFactory, DrinkTargetFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "dates, expected",
    [
        pytest.param(
            [date(2005, 3, 1), date(1999, 1, 1), date(1999, 6, 1)],
            [1999, 2005],
            id="drinks",
        ),
        # empty, not None
        pytest.param([], [], id="no_drinks"),
    ],
)
def test_years_are_the_years_holding_a_drink_oldest_first(dates, expected, main_user):
    for day in dates:
        DrinkFactory(date=day)

    assert DrinkModelService(user=main_user).years() == expected


@pytest.mark.parametrize(
    "field, values, factory, service",
    [
        pytest.param(
            "date",
            [date(1998, 12, 31), date(1999, 1, 1), date(2000, 1, 1)],
            DrinkFactory,
            DrinkModelService,
            id="drink",
        ),
        pytest.param(
            "year",
            [1998, 1999, 2000],
            DrinkTargetFactory,
            DrinkTargetModelService,
            id="target",
        ),
    ],
)
def test_year_reads_that_year_only(field, values, factory, service, main_user):
    _before, inside, _after = [
        factory(user=main_user, **{field: value}) for value in values
    ]

    actual = service(user=main_user).year(1999)

    assert list(actual) == [inside]


@pytest.mark.parametrize(
    "theirs",
    [
        pytest.param([], id="none_set"),
        pytest.param([1999], id="only_another_users"),
    ],
)
def test_get_target_without_one_of_the_users_own_is_no_target(
    theirs, main_user, second_user
):
    for year in theirs:
        DrinkTargetFactory(user=second_user, year=year, quantity=500)

    actual = DrinkTargetModelService(user=main_user).get_target(1999)

    assert (actual, actual.has_data, actual.qty) == (NoDrinkTarget(), False, 0.0)


def test_get_target_is_the_years_target_as_a_drink_quantity(main_user):
    main_user.drink_type = "beer"
    target = DrinkTargetFactory(
        user=main_user, year=1999, quantity=500, drink_type="beer"
    )

    actual = DrinkTargetModelService(user=main_user).get_target(1999)

    assert (actual, actual.has_data, actual.amount.display) == (
        DrinkTargetDTO(
            target_id=target.id,
            amount=DrinkQuantity(stdav=2.5, drink_type="beer", is_volume=True),
        ),
        True,
        "500 ml",
    )


@pytest.mark.parametrize(
    "viewing, target_type, ml, expect_qty",
    [
        # a 500 ml beer target is 2.5 std av; every row below is that same
        # amount, read in a different drink type
        ("beer", "beer", 500, 500.0),
        ("wine", "beer", 500, 234.375),
        ("vodka", "beer", 500, 62.5),
        # 750 ml of wine is 8 std av
        ("beer", "wine", 750, 1600.0),
        ("wine", "wine", 750, 750.0),
        # Std Av is canonical: read as itself, not multiplied out to a volume
        ("stdav", "beer", 500, 2.5),
    ],
)
def test_target_is_read_in_the_users_drink_type(
    viewing, target_type, ml, expect_qty, main_user
):
    main_user.drink_type = viewing
    main_user.save()

    DrinkTargetFactory(user=main_user, year=1999, drink_type=target_type, quantity=ml)

    actual = DrinkTargetModelService(user=main_user).get_target(1999)

    assert round(actual.qty, 4) == expect_qty
