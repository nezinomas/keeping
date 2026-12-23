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

    assert DrinkModelService(user=main_user).years(date(2005, 3, 1)) == expected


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


def test_get_target_is_the_years_target_in_the_users_drink_type(main_user):
    # 500 ml of beer is 2.5 Std Av, which is 234.375 ml of wine
    main_user.drink_type = "wine"
    target = DrinkTargetFactory(
        user=main_user, year=1999, quantity=500, drink_type="beer"
    )

    actual = DrinkTargetModelService(user=main_user).get_target(1999)

    assert (actual, actual.has_data, actual.qty, actual.amount.display) == (
        DrinkTargetDTO(
            target_id=target.id,
            amount=DrinkQuantity(stdav=2.5, drink_type="wine", is_volume=True),
        ),
        True,
        234.375,
        "234 ml",
    )
