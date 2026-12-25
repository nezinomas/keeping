import pytest

from ...lib.drink_type_control import (
    DrinkTypeSelector,
    FixedDrinkTypeSelector,
    NoDrinkTypeSelector,
)


@pytest.mark.parametrize(
    "drink_type, expected",
    [
        pytest.param("beer", "Alus", id="label_is_translated"),
        pytest.param("stdav", "Std Av", id="std_av_label_is_not_translated"),
        pytest.param("wine", "Vynas", id="needs_only_a_drink_type"),
    ],
)
def test_label_names_the_drink_type(drink_type, expected):
    assert DrinkTypeSelector.for_type(drink_type).label == expected


def test_options_hold_every_drink_type():
    assert DrinkTypeSelector("beer").options == [
        ("Alus", "beer"),
        ("Vynas", "wine"),
        ("Degtinė", "vodka"),
        ("Std Av", "stdav"),
    ]


# fixed


def test_a_fixed_switcher_names_std_av():
    fixed = FixedDrinkTypeSelector()

    assert fixed.selected == "stdav"
    assert fixed.label == "Std Av"


def test_a_fixed_switcher_offers_nothing():
    assert FixedDrinkTypeSelector().options == ()


def test_a_fixed_switcher_cannot_be_given_a_drink_type():
    """A harm metric is defined in Std Av, so a choice could only misname it."""
    with pytest.raises(TypeError):
        FixedDrinkTypeSelector("wine")


# absent


def test_an_absent_switcher_reads_no_amount():
    absent = NoDrinkTypeSelector()

    assert absent.selected == ""
    assert absent.label == ""
    assert absent.options == ()


# one contract


@pytest.mark.parametrize(
    "control",
    [
        DrinkTypeSelector("beer"),
        FixedDrinkTypeSelector(),
        NoDrinkTypeSelector(),
    ],
)
def test_every_control_answers_what_the_template_reads(control):
    """The template asks one set of questions and never asks which class it got."""
    for name in ("selected", "label", "options", "state"):
        assert hasattr(control, name), name
