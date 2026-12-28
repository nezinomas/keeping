import re

import pytest
from django.template.loader import render_to_string

from ...lib.stat_card import DeltaStatCard, EmptyStatCard, StatCard
from ..utils import delta_stat_cards, hook

FIGURE = re.compile(
    rf'<span {hook("trend-card__figure")} title="([^"]*)">([^<]*)</span>'
)


def _render(card) -> str:
    return render_to_string("cotton/stat_cards.html", {"cards": [card]})


def test_a_figure_carries_its_full_value_for_when_it_is_cut_short():
    content = _render(StatCard(title="Largest type", value="Atlyginimas"))

    assert FIGURE.findall(content) == [("Atlyginimas", "Atlyginimas")]


@pytest.mark.parametrize(
    ("card", "words"),
    [
        (StatCard(title="Largest type", value="Atlyginimas", is_word=True), 1),
        (StatCard(title="This year", value="45.195"), 0),
    ],
    ids=["word", "figure"],
)
def test_a_word_wears_its_own_look_and_a_figure_none(card, words):
    content = _render(card)

    assert (
        len(re.findall(rf"<div {hook('trend-card__value--word')}>", content)) == words
    )


def test_an_empty_card_has_no_figure_to_cut():
    content = _render(EmptyStatCard("Largest type"))

    assert re.findall(rf"<span {hook('trend-card__figure')}", content) == []


@pytest.mark.parametrize(
    "delta, sign",
    [("+198", "gain"), ("-2.112", "loss"), ("0", "")],
    ids=["gain", "loss", "zero"],
)
def test_a_delta_card_draws_its_delta_after_its_note_wearing_its_sign(delta, sign):
    content = _render(DeltaStatCard("Išlaidos", "2.227", "planas 2.425", delta, sign))

    assert delta_stat_cards(content) == [
        ("Išlaidos", "2.227", "planas 2.425", sign, delta)
    ]
