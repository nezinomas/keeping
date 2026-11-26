import re

import pytest
from django.template.loader import render_to_string

from ...lib.stat_card import DeltaStatCard, EmptyStatCard, StatCard
from ..utils import delta_stat_cards, hook, stat_cards

FIGURE = re.compile(
    rf'<span {hook("trend-card__figure")} title="([^"]*)">([^<]*)</span>'
)


def _render(card) -> str:
    return render_to_string("cotton/stat_cards.html", {"cards": [card]})


def test_a_figure_carries_its_full_value_for_when_it_is_cut_short():
    content = _render(StatCard(title="Largest type", value="Atlyginimas"))

    assert FIGURE.findall(content) == [("Atlyginimas", "Atlyginimas")]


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


@pytest.mark.parametrize(
    "delta, sign", [("+198", "gain"), ("0", "")], ids=["signed", "zero"]
)
def test_a_delta_card_reads_as_a_card_too(delta, sign):
    content = _render(DeltaStatCard("Išlaidos", "2.227", "planas 2.425", delta, sign))

    assert stat_cards(content) == [("Išlaidos", "2.227", "planas 2.425")]
