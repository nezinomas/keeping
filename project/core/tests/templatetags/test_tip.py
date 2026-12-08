import re

from ..utils import render_cotton, split_class

# a page's own values under a tip's names, none of which the tip is given
PAGE = {
    "side": "page",
    "text": "page",
    "class": "page",
    "wide": True,
    "label": "page",
    "description": "page",
    "focusable": False,
}


def test_a_tip_draws_nothing_it_is_not_given():
    content = render_cotton("<c-tip>slot</c-tip>", **PAGE)

    # the whole render is the one span, its classes the tip's alone
    attrs, text = re.fullmatch(r"<span\b([^>]*)>([^<]*)</span>", content).groups()
    classes = re.search(r'\sclass="([^"]*)"', attrs)[1]
    assert (set(classes.split()), split_class(attrs)[1], text) == (
        {"tip"},
        ' tabindex="0" data-tip=""',
        "slot",
    )


def test_a_tip_draws_each_attribute_it_is_given():
    content = render_cotton(
        '<c-tip class="hint" side="right" wide text="Why" label="Help"'
        ' description="More" :focusable="False">slot</c-tip>'
    )

    actual = [
        (*split_class(attrs, "hint", "tip", "right", "w100"), text)
        for attrs, text in re.findall(r"<span\b([^>]*)>([^<]*)</span>", content)
    ]
    assert actual == [
        (
            ("hint", "right", "tip", "w100"),
            ' data-tip="Why" aria-label="Help" aria-description="More"',
            "slot",
        )
    ]
