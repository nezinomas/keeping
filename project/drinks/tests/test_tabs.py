import pytest

from ..lib.drink_type_control import (
    DrinkTypeSelector,
    FixedDrinkTypeSelector,
    NoDrinkTypeSelector,
)
from ..tabs import TABS


@pytest.mark.parametrize("name", ["index", "trends", "history"])
def test_a_tab_reading_the_selected_type_offers_the_choice(name):
    control = TABS[name].control("wine")

    assert isinstance(control, DrinkTypeSelector)
    assert control.state == "choice"
    assert control.selected == "wine"


@pytest.mark.parametrize("name", ["habits", "risk"])
def test_a_tab_reading_a_harm_metric_names_std_av(name):
    control = TABS[name].control("wine")

    assert isinstance(control, FixedDrinkTypeSelector)
    assert control.state == "fixed"


def test_a_tab_reading_no_single_amount_draws_no_switcher():
    """The Data tab lists what was typed, each row in its own drink type."""
    control = TABS["data"].control("wine")

    assert isinstance(control, NoDrinkTypeSelector)
    assert control.state == "absent"
