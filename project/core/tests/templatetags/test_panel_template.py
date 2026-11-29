import re

import pytest

from ..utils import element, render_cotton

TITLE = element("h2", "panel__title")


@pytest.mark.parametrize(
    "source, markup",
    [
        pytest.param(
            '<c-panel title="Suvartota" id="chart-x-container">slot</c-panel>',
            element("section", "panel") + r'[^>]* id="chart-x-container">',
            id="id",
        ),
        pytest.param(
            '<c-panel title="Būtinos" hint="Kodėl būtinos">slot</c-panel>',
            rf"{TITLE}[^>]*>Būtinos "
            + element("span", "panel__hint", "hint", "tip", "bottom")
            + r'[^>]* tabindex="0" data-tip="Kodėl būtinos" aria-label="Kodėl būtinos">'
            + element("i", "bi-question-circle")
            + r"[^>]*></i></span></h2>",
            id="hint",
        ),
        pytest.param(
            '<c-panel table title="Suvartota" subtitle="Antraštė" id="breakdown">'
            "slot</c-panel>",
            element("section", "panel", "panel--table")
            + r'[^>]* id="breakdown">\s*'
            + rf"{TITLE}[^>]*>Suvartota</h2>\s*"
            + element("p", "panel__subtitle")
            + r"[^>]*>Antraštė</p>",
            id="table-keeps-the-rest",
        ),
        # a Switch after the title: the slot carries it, the Panel its state
        pytest.param(
            '<c-panel x-data="{ open:false }" title="Balansas">'
            '<c-slot name="title_control"><span class="panel__control">'
            '<c-switch model="open">Rodyti</c-switch></span></c-slot>slot</c-panel>',
            element("section", "panel")
            + r'[^>]* x-data="\{ open:false \}">\s*'
            + rf"{TITLE}[^>]*>Balansas"
            + element("span", "panel__control")
            + r'[^>]*>\s*<button type="button" role="switch"',
            id="title-control",
        ),
    ],
)
def test_a_panel_draws_what_it_is_given(source, markup):
    assert re.search(markup, render_cotton(source))


def test_the_slot_renders_after_the_title():
    content = render_cotton('<c-panel title="Suvartota"><p>Body</p></c-panel>')

    assert re.search(rf"{TITLE}[^>]*>Suvartota</h2>\s*<p>Body</p>", content)


@pytest.mark.parametrize(
    "markup",
    [
        pytest.param(rf"{TITLE}[^>]*>Puslapio", id="title"),
        # the name anywhere, not only as a class: an absence reads strictest bare
        pytest.param("panel__subtitle", id="subtitle"),
        pytest.param("panel__hint", id="hint"),
        pytest.param("panel--table", id="table"),
        # a page's own `title_control` is not the slot
        pytest.param(rf"{TITLE}[^>]*>Tituliniai", id="title-control"),
    ],
)
def test_a_panel_draws_nothing_it_is_not_given(markup):
    content = render_cotton(
        "<c-panel>slot</c-panel>",
        title="Puslapio",
        subtitle="Puslapio",
        hint="Puslapio",
        table="Puslapio",
        title_control="Tituliniai",
    )

    assert not re.search(markup, content)
