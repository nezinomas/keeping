import re

import pytest

from ...lib.stat_card import (
    ComparisonStatCard,
    DeltaStatCard,
    EmptyStatCard,
    LevelStatCard,
    StatCard,
)


def _delta(**kw):
    return DeltaStatCard("Išlaidos", "2.227", "planas 2.425", "+198", "gain", **kw)


def _empty(**kw):
    return EmptyStatCard("Days dry", "No data", **kw)


NO_DELTA = [
    pytest.param(_empty(), id="empty"),
    pytest.param(
        ComparisonStatCard("Heavy days", improving=True, value="1"), id="comparison"
    ),
    pytest.param(LevelStatCard("This week", state="high", value="3.0"), id="level"),
    pytest.param(StatCard("Pure alcohol", value="2.5"), id="plain"),
]
EVERY_CARD = [*NO_DELTA, pytest.param(_delta(), id="delta")]


@pytest.mark.parametrize(
    "card, state",
    [
        (_empty(), "empty"),
        # a direction is the state of a reading against a baseline
        (ComparisonStatCard("Heavy days", improving=True, value="1"), "improving"),
        (ComparisonStatCard("Heavy days", improving=False, value="1"), "worsening"),
        (StatCard("Pure alcohol", value="2.5"), "neutral"),
        # its colour sits on its delta, never on its figure
        (_delta(), "neutral"),
    ],
    ids=["empty", "improving", "worsening", "plain", "delta"],
)
def test_a_card_states_what_it_is(card, state):
    assert card.state == state


@pytest.mark.parametrize("state", ["low", "medium", "high", "neutral"])
def test_a_level_keeps_the_state_it_is_given(state):
    assert LevelStatCard("This week", state=state, value="3.0").state == state


@pytest.mark.parametrize(
    "card, show_icon",
    [
        (_empty(), False),
        # a direction is the one thing worth pointing an arrow at
        (ComparisonStatCard("Heavy days", improving=True, value="1"), True),
        # a threshold on its own has no direction to point at
        (LevelStatCard("This week", state="high", value="30.0"), False),
        (StatCard("Pure alcohol", value="2.5"), False),
        (_delta(), False),
    ],
    ids=["empty", "comparison", "level", "plain", "delta"],
)
def test_only_a_card_with_a_direction_shows_an_arrow(card, show_icon):
    assert card.show_icon is show_icon


@pytest.mark.parametrize("card", EVERY_CARD)
def test_a_card_reads_a_figure_until_it_is_told_a_word(card):
    assert card.is_word is False


def test_a_level_can_point_at_a_direction_it_is_not_coloured_by():
    """A threshold owns the colour; a baseline owns the arrow, and one card can
    read against both."""
    card = LevelStatCard(
        "Avg per day", state="high", value="3.0", improving=True, show_icon=True
    )

    assert (card.state, card.show_icon, card.improving) == ("high", True, True)


@pytest.mark.parametrize(
    "card, improving",
    [
        (ComparisonStatCard("Heavy days", improving=True), True),
        (ComparisonStatCard("Heavy days", improving=False), False),
        (StatCard("Pure alcohol", value="2.5"), False),
    ],
    ids=["improving", "worsening", "plain"],
)
def test_a_card_carries_whether_it_is_improving(card, improving):
    assert card.improving is improving


@pytest.mark.parametrize(
    "field, expected",
    [
        ("note", "No limit set"),
        ("value", ""),
        # the absent figure is the one most worth offering to set
        ("edit_url", "/new/"),
        ("edit_label", "Set"),
    ],
)
def test_an_empty_card_carries_its_note_no_figure_and_the_pencil_to_fill_it(
    field, expected
):
    card = EmptyStatCard("Limit", "No limit set", edit_url="/new/", edit_label="Set")

    assert getattr(card, field) == expected


@pytest.mark.parametrize(
    "card, explanation",
    [
        (ComparisonStatCard("Heavy days", explanation=("why",)), ("why",)),
        (LevelStatCard("This week", explanation=("why",)), ("why",)),
        # each sentence apart
        (
            StatCard("Drinking days", explanation=("a share", "a definition.")),
            ("a share", "a definition."),
        ),
        (StatCard("Pure alcohol", value="2.5"), ()),
    ],
    ids=["comparison", "level", "plain", "none"],
)
def test_a_card_carries_its_explanation(card, explanation):
    assert card.explanation == explanation


@pytest.mark.parametrize(
    "card, figure",
    [
        (StatCard("Pure alcohol", value="2.5", unit="L"), ("2.5", "L")),
        (ComparisonStatCard("Trend", value="20.0", unit="%"), ("20.0", "%")),
        (LevelStatCard("Avg per day", value="300", unit="ml"), ("300", "ml")),
    ],
    ids=["plain", "comparison", "level"],
)
def test_a_card_carries_its_unit_apart_from_its_figure(card, figure):
    assert (card.value, card.unit) == figure


@pytest.mark.parametrize("card", EVERY_CARD)
def test_a_card_given_no_unit_carries_an_empty_one(card):
    assert card.unit == ""


@pytest.mark.parametrize(
    "field, expected",
    [
        ("value", "2.227"),
        ("note", "planas 2.425"),
        ("delta", "+198"),
        ("sign", "gain"),
    ],
)
def test_a_delta_card_carries_its_figure_its_plan_and_its_signed_delta(field, expected):
    assert getattr(_delta(), field) == expected


@pytest.mark.parametrize("card", NO_DELTA)
def test_a_card_with_no_delta_carries_an_empty_one_and_no_sign(card):
    assert (card.delta, card.sign) == ("", "")


@pytest.mark.parametrize(
    "build",
    [
        _empty,
        # its direction is the state, so a second one could contradict it
        lambda **kw: ComparisonStatCard("Heavy days", improving=True, **kw),
        # a threshold behind it is a LevelStatCard, nothing to show an EmptyStatCard
        lambda **kw: StatCard("Pure alcohol", value="2.5", **kw),
        _delta,
    ],
    ids=["empty", "comparison", "plain", "delta"],
)
def test_a_card_cannot_be_given_a_state(build):
    with pytest.raises(TypeError, match="unexpected keyword argument 'state'"):
        build(state="high")


@pytest.mark.parametrize("field", ["value", "unit", "show_icon", "improving"])
def test_an_empty_card_cannot_be_given_something_to_show(field):
    with pytest.raises(TypeError, match=f"unexpected keyword argument '{field}'"):
        _empty(**{field: "1"})


@pytest.mark.parametrize(
    "field", ["show_icon", "improving", "explanation", "edit_url", "unit"]
)
def test_a_delta_card_cannot_be_given_an_arrow_a_pencil_a_why_or_a_unit(field):
    with pytest.raises(TypeError, match=f"unexpected keyword argument '{field}'"):
        _delta(**{field: "1"})


@pytest.mark.parametrize("sign", ["Gain", "harm", "+"])
def test_a_delta_card_refuses_a_sign_it_cannot_colour(sign):
    with pytest.raises(ValueError, match=f"sign '{re.escape(sign)}'"):
        DeltaStatCard("Išlaidos", "2.227", "planas 2.425", "+198", sign)


@pytest.mark.parametrize("card", EVERY_CARD)
def test_every_card_answers_what_the_template_reads(card):
    """The template asks one set of questions and never asks which class it got."""
    unanswered = [
        name
        for name in (
            "title",
            "value",
            "unit",
            "is_word",
            "note",
            "state",
            "show_icon",
            "improving",
            "explanation",
            "edit_url",
            "edit_label",
            "delta",
            "sign",
        )
        if not hasattr(card, name)
    ]

    assert unanswered == []
