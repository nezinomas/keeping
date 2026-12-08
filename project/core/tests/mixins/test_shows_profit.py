import pytest

from ....pensions.models import PensionBalance
from ....pensions.tests.factories import PensionBalanceFactory, PensionTypeFactory
from ....savings.models import SavingBalance
from ....savings.tests.factories import SavingBalanceFactory, SavingTypeFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("quiet_syncs")]

# (market_value, sold_since_check, sold, closed, shown in 1999):
# every road to a shown row or not
SHAPES = [
    (100, 0, 0, None, True),
    (100, 40, 0, None, False),
    (0, 0, 0, None, False),
    (0, 40, 0, None, False),
    (0, 40, 5, None, False),
    (0, 0, 5, 1999, True),
    (0, 0, 0, 1999, False),
    (0, 0, 5, 1998, False),
    (100, 40, 5, 1999, True),
    (100, 40, 5, 2000, False),
]


@pytest.mark.parametrize(
    "owner_factory, balance_factory, owner_field, model",
    [
        pytest.param(
            SavingTypeFactory,
            SavingBalanceFactory,
            "saving_type",
            SavingBalance,
            id="savings",
        ),
        pytest.param(
            PensionTypeFactory,
            PensionBalanceFactory,
            "pension_type",
            PensionBalance,
            id="pensions",
        ),
    ],
)
def test_shows_profit_follows_each_shape(
    owner_factory, balance_factory, owner_field, model
):
    for i, (market_value, sold_since_check, sold, closed, _is_shown) in enumerate(
        SHAPES
    ):
        balance_factory(
            **{owner_field: owner_factory(title=f"F{i}", closed=closed)},
            year=1999,
            market_value=market_value,
            sold_since_check=sold_since_check,
            sold=sold,
        )
    shown = {f"F{i}" for i, (*_, is_shown) in enumerate(SHAPES) if is_shown}
    hidden = {f"F{i}" for i in range(len(SHAPES))} - shown
    rows = model.objects.all()

    assert {row.owner.title: row.shows_profit for row in rows} == {
        f"F{i}": is_shown for i, (*_, is_shown) in enumerate(SHAPES)
    }
    assert {row.owner.title for row in rows.filter(model.shows_profit_q())} == shown
    assert {row.owner.title for row in rows.exclude(model.shows_profit_q())} == hidden
