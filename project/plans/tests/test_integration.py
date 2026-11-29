import pytest
from django.urls import reverse
from parameterized import parameterized

from ...core.tests.test_integration_browser import (
    FIND_TIP,
    NO_ANCHORING,
    TIP_BOX,
    Browser,
)

pytestmark = pytest.mark.django_db

HINT = "#necessary-expense-plans .panel__hint"
# where the hint's bubble lies: 8px under its `?`, inside the window, and whether
# it spans its Panel's title
HINT_PLACED = (
    TIP_BOX
    + """
    const title = tip.closest('.panel__title').getBoundingClientRect();
    return {
        position: bubble.position,
        gap_is_8px: !!at && Math.abs(at.top - own.bottom - 8) < 2,
        in_the_window: !!at && at.left >= 0 && at.right <= innerWidth,
        spans_its_title: !!at && Math.abs(at.left - title.left) < 2
            && Math.abs(at.right - title.right) < 2,
    };
"""
)

SHORT_HINT = FIND_TIP + " tip.dataset.tip = 'Trumpa';"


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
            self.browser.execute_script(script, HINT)

        assert self._open_hint() == {
            "position": position,
            "gap_is_8px": True,
            "in_the_window": True,
            "spans_its_title": spans,
        }

    def test_the_hint_reads_muted_under_a_help_cursor(self):
        self.open_at(reverse("plans:tab_expenses"), 1500)

        look = self.browser.execute_script(
            FIND_TIP + " const s = getComputedStyle(tip); return [s.color, s.cursor];",
            HINT,
        )

        assert look == [self.skin("ink-muted"), "help"]

    def _open_hint(self):
        self.browser.execute_script(
            FIND_TIP + " tip.scrollIntoView({block: 'center'});"
            " tip.focus({preventScroll: true});",
            HINT,
        )
        return self.browser.execute_script(HINT_PLACED, HINT)
