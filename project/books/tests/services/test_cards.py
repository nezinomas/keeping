from datetime import date

import pytest

from ....core.lib import stat_card
from ...services.cards import Cards
from ..factories import BookFactory, BookTargetFactory

pytestmark = pytest.mark.django_db


def test_no_card_is_judged(main_user):
    """The three figures are facts about the Reading year, not verdicts on it."""
    BookFactory(started=date(1999, 1, 1))
    BookFactory(started=date(1999, 1, 1), ended=date(1999, 2, 1))
    BookTargetFactory(year=1999)

    actual = Cards.build(main_user, 1999)

    assert [x.state for x in actual] == [stat_card.NEUTRAL] * 3
    assert [x.show_icon for x in actual] == [False] * 3
    assert [x.unit for x in actual] == ["", "", ""]


@pytest.mark.parametrize(
    ("year", "expected"),
    [(1998, (stat_card.EMPTY, "")), (1999, (stat_card.NEUTRAL, "1"))],
)
def test_finished_counts_the_year_a_book_ended_in(main_user, year, expected):
    """A book carried across New Year belongs to the year it was finished."""
    BookFactory(started=date(1998, 6, 1), ended=date(1999, 2, 1))

    actual = Cards.build(main_user, year)[0]

    assert (actual.state, actual.value) == expected


@pytest.mark.parametrize(("year", "expected"), [(1998, "12"), (1999, "34")])
def test_goal_card_reads_the_selected_year(main_user, year, expected):
    BookTargetFactory(year=1998, quantity=12)
    BookTargetFactory(year=1999, quantity=34)

    assert Cards.build(main_user, year)[2].value == expected
