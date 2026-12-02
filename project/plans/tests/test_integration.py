import pytest
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.browser import FIND_TIP, NO_ANCHORING, TIP_BOX, Browser

pytestmark = pytest.mark.django_db

HINT = "#necessary-expense-plans .panel__hint"
# where the hint's bubble lies: 8px under its `?`, inside the window, and whether
# it spans its Panel's title
HINT_PLACED = (
    "(selector) => {"
    + TIP_BOX
    + """
    const title = tip.closest('.panel__title').getBoundingClientRect();
    return {
        position: bubble.position,
        gap_is_8px: !!at && Math.abs(at.top - own.bottom - 8) < 2,
        in_the_window: !!at && at.left >= 0 && at.right <= innerWidth,
        spans_its_title: !!at && Math.abs(at.left - title.left) < 2
            && Math.abs(at.right - title.right) < 2,
    };
}"""
)

SHORT_HINT = "(selector) => {" + FIND_TIP + " tip.dataset.tip = 'Trumpa'; }"


@pytest.mark.webtest
class Plans(Browser):
    # under its `?`, slid inside the window; with no anchor positioning, the title's
    # own width under the title, however short its text
    @parameterized.expand(
        [
            ("anchored", [], "fixed", False),
            ("not_anchored", [NO_ANCHORING], "absolute", True),
            ("not_anchored_short", [NO_ANCHORING, SHORT_HINT], "absolute", True),
        ]
    )
    def test_a_phone_opens_the_hint_under_it(self, _, scripts, position, spans):
        self.open_at(reverse("plans:tab_expenses"), 360)
        for script in scripts:
            self.page.evaluate(script, HINT)

        assert self._open_hint() == {
            "position": position,
            "gap_is_8px": True,
            "in_the_window": True,
            "spans_its_title": spans,
        }

    @parameterized.expand(
        [
            ("colour", "color", lambda test: test.skin("ink-muted")),
            ("cursor", "cursor", lambda test: "help"),
        ]
    )
    def test_the_hint_reads_muted_under_a_help_cursor(self, _, prop, expected):
        self.open_at(reverse("plans:tab_expenses"), 1500)

        assert self.style_of(HINT, prop) == expected(self)

    def _open_hint(self):
        self.focus_tip(HINT)
        return self.page.evaluate(HINT_PLACED, HINT)
